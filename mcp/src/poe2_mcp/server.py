"""poe2-mcp -- thin MCP server exposing live Path of Exile 2 market data to the assistant skills.

Phase 1 surface: poe2scout for currency + unique pricing (get_leagues, get_currency_prices,
price_unique) and a read-only GGG /trade2 adapter for rare-item search + filter generation
(find_stat_filters, build_trade_filter, search_trade). OAuth character reading is deferred -- GGG
is not issuing new API clients (see mcp/README.md).

Run: `python -m poe2_mcp.server` (what the plugin runs) or the `poe2-mcp` script -- stdio transport;
register in your MCP client. On Windows the script is an unsigned .exe that Smart App Control can block.
"""
from __future__ import annotations

import asyncio
import math
from datetime import date
from pathlib import Path
from typing import Any

import httpx
from mcp.server.fastmcp import FastMCP

from . import campaign, knowledge, pobfolder, stashlayout, state, store
from ._cache import Fetched, freshness
from .buildplanner import compare_plans, plan_build, plan_changes
from .exchange import DIVINE, ExchangeClient, exalted_rates, exchange_moves, value_on_exchange
from .gamedata import (
    item_text as _item_text, load_items, mod_tiers as _mod_tiers, top_rolls, trial_pool as _trial_pool,
)
from .gamelog import read_log
from .guides import GuideFetcher
from .logfile import accept_log, default_candidates, find_log, read_tail
from .patchnotes import PatchNotesClient, outline, search_lines, section_lines
from .plannerfolder import (
    GAME_FOLDER, accept_folder, documents_folders, find_planner_folder, read_plans, remove_plans, write_plans,
)
from .pob import PobError, PobSelectionError, decode_pob_code, parse_loadouts, parse_pob_xml
from .pob import parse_pob_code as _parse_pob
from .pob import summarize_tree as _summarize_tree
from .treedata import load_snapshot as _tree_snapshot
from .poe2scout import (
    Poe2ScoutClient,
    change_vs_divine,
    exalted_to_divine,
    price_trend,
    rank_movers,
    rates_from_items,
    value_holdings,
)
from .trade2 import (
    StatFilter,
    Trade2Client,
    build_query,
    human_search_url,
    listing_price_stats,
    summarize_listing,
)
from . import vendor_regex

mcp = FastMCP("poe2-mcp")
_scout = Poe2ScoutClient()
_exchange = ExchangeClient(cache_dir=lambda: store.data_dir() / "exchange")  # published hours, kept on disk
_trade = Trade2Client()
_guides = GuideFetcher()
_patch_notes = PatchNotesClient()


def _round(n: float, places: int) -> float | None:
    if n is None or not math.isfinite(n):
        return None
    return round(n, places)


async def _divine_change(league_value: str) -> tuple[Fetched[Any], float | None]:
    """Divine's own ~7-day change in exalted (for divine-relative moves), and the fetch it came from.

    Fetched on its own (cached) since divine may not be on the page a caller asked for.
    """
    fetched = await _scout.get_currencies_by_category(league_value, "currency", search="divine", per_page=5)
    divine = next((c for c in fetched.body.get("Items", []) if c.get("ApiId") == "divine"), None)
    trend = price_trend(divine.get("PriceLogs")) if divine else None
    return fetched, trend["changePct"] if trend else None


async def _whole_category(league_value: str, category: str) -> tuple[list[dict[str, Any]], list[Fetched[Any]]]:
    """Every item in a currency category -- all of poe2scout's pages, not just the first -- and the
    fetches it took (for freshness)."""
    items: list[dict[str, Any]] = []
    fetches: list[Fetched[Any]] = []
    page, pages = 1, 1
    while page <= pages:
        page_f = await _scout.get_currencies_by_category(league_value, category, page=page, per_page=250)
        fetches.append(page_f)
        items.extend(page_f.body.get("Items", []))
        pages = page_f.body.get("Pages") or 0
        page += 1
    return items, fetches


async def _exchange_hour(league_value: str) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    """The Currency Exchange's last published hour for a league: its rates by base item id, and its own
    freshness -- or no rates and the error. Kept apart from poe2scout's freshness: the hour is history by
    design, so folding it in would age every answer by an hour. A failure never sinks the answer."""
    try:
        hour = await _exchange.latest_hour()
    except (RuntimeError, httpx.HTTPError, ValueError) as e:
        return {}, {"error": str(e)}
    return exalted_rates(hour.body.get("markets") or [], league_value), freshness(hour)


def _exchange_fields(rate: dict[str, Any] | None) -> dict[str, Any] | None:
    if rate is None:
        return None
    return {"lowExalted": _round(rate["lowExalted"], 2), "highExalted": _round(rate["highExalted"], 2),
            "averageExalted": _round(rate["exaltedPerUnit"], 2), "volume": rate["volume"], "via": rate["via"]}


@mcp.tool()
async def get_leagues() -> list[dict[str, Any]]:
    """List Path of Exile 2 leagues from poe2scout.

    Includes which league is current and the current divine price (in exalted). Use this to
    discover the league name the other tools accept.
    """
    leagues = (await _scout.get_leagues()).body
    return [
        {
            "league": lg.get("Value"),
            "shortName": lg.get("ShortName"),
            "current": lg.get("IsCurrent"),
            "divinePriceInExalted": lg.get("DivinePrice"),
        }
        for lg in leagues
    ]


@mcp.tool()
async def set_league(league: str) -> dict[str, Any]:
    """Save the player's league as the default for every tool, until changed again.

    league: league name or short name, as listed by get_leagues. It's checked against poe2scout first;
    an unknown name raises and nothing is saved, and so does poe2scout being unreachable. Takes effect
    on the next call -- no restart needed.
    """
    resolved = (await _scout.resolve_league(league, strict=True)).body
    root = store.data_dir()
    config = store.read_config(root)
    config["league"] = resolved["Value"]
    store.write_config(root, config)
    return {
        "league": resolved["Value"],
        "shortName": resolved.get("ShortName"),
        "savedTo": str(root / store.CONFIG_FILE),
    }


def _knowledge_fields(k: knowledge.Knowledge) -> dict[str, Any]:
    return {
        "topic": k.topic,
        "source": k.source,
        "patch": k.stamp.patch,
        "refreshed": k.stamp.refreshed.isoformat(),
    }


@mcp.tool()
async def get_knowledge(topic: str) -> dict[str, Any]:
    """Get the assistant's per-patch game knowledge for a topic: 'trials', 'farming', or 'crafting'.

    Returns the newer of the copy shipped with the assistant and the player's local refresh (see
    save_knowledge): `source` says which, `patch`/`refreshed` say how current it is (a confidence
    input), and `text` is the Markdown itself.
    """
    k = knowledge.load(topic, store.data_dir())
    return {**_knowledge_fields(k), "text": k.text}


@mcp.tool()
async def save_knowledge(topic: str, text: str) -> dict[str, Any]:
    """Save a refreshed copy of a knowledge topic ('trials', 'farming', 'crafting') for this player.

    text: the full Markdown, starting with the header ---, patch: <e.g. 0.6.0>, refreshed: <YYYY-MM-DD>,
    ---. Refused (nothing written) if the header is missing or the copy isn't newer than the one
    shipped with the assistant. The copy lives outside the install, so it survives updates; an update
    that ships newer knowledge takes over from it automatically.
    """
    return _knowledge_fields(knowledge.save(topic, text, store.data_dir()))


@mcp.tool()
async def get_state() -> dict[str, Any]:
    """Get the player's saved state: `player` (profile), `characters` (roster, keyed by name),
    `currency` (inventory as currency[league][trade_mode]), and `leagues` (per-league records such as
    the patch). Shared by every Claude client on this machine; the poe2-core skill defines the shapes.
    """
    return state.load(store.data_dir())


@mcp.tool()
async def update_state(patch: dict[str, Any]) -> dict[str, Any]:
    """Change the player's saved state with a JSON Merge Patch (RFC 7396) and return the new state.

    Send only what changes: objects merge, `null` deletes a key, arrays and plain values replace.
    e.g. {"characters": {"Mandy__Chaos": {"goal": "mapping"}}} changes one field;
    {"characters": {"Old": null}} removes a character. Top-level keys must be player, characters,
    currency, or leagues. Setting `active: true` on a character clears it on all others.
    A rejected patch raises and changes nothing.
    """
    return state.update(store.data_dir(), patch)


@mcp.tool()
async def get_currency_prices(
    category: str,
    search: str | None = None,
    league: str | None = None,
    per_page: int = 25,
) -> dict[str, Any]:
    """Get current Path of Exile 2 currency prices for a category.

    category: poe2scout currency category apiId, e.g. 'currency', 'essences', 'runes', 'fragments'
      (catalysts are under 'breach'; market_movers' description lists every category).
    search: optional; part of an item's name or apiId, any case (e.g. 'divine', 'haste'). It's matched
      across the whole category: `total` counts every match, and up to per_page come back.
    league: league value; defaults to the saved league (set_league).
    Prices are returned in both exalted and divine. Each item also carries `trend` -- its daily price
    history (usually ~7 days): min/max in exalted, the oldest -> newest change in percent, and
    `changePctVsDivine`, the same change measured in divine. Prices are quoted in exalted, so when
    exalted itself weakens everything looks like it rose; the divine-relative number is the item's
    real move and the one to judge volatility by. (Both windows are the endpoint's ~7 days, compared
    first-to-last point; a gap in one series can shift its window by a day.) Currency/uniques only.
    If nothing comes back and poe2scout has no such category, `unknownCategory` is true and
    `validCategories` lists the ones it has.

    Each item also carries `exchange`: GGG's Currency Exchange over its last published hour (history
    only: an hour that ended up to ~1 h ago) -- `lowExalted`/`highExalted`, the range its market ratio
    moved in (the game's buy price sits near the high end), `averageExalted` (volume-weighted across
    buyers and sellers, low on cheap bulk items), `volume` (units traded) and `via` ("divine" when
    priced through divine). None when it didn't trade that hour. The top-level `exchange` dates that hour on its own
    (`fetchedAt`/`ageSeconds`, kept out of poe2scout's), or holds `error` if the exchange is down.

    `source` is "poe2scout", or "exchange" when poe2scout is down (`poe2scoutError` says why): then the
    exchange answers alone, named from the item snapshot -- every poe2scout field is None, there's no
    top-level `ageSeconds`, and `search` is needed, covering everything the exchange trades whatever the
    category. With both down, `valid` is false.
    """
    resolved_f = await _scout.resolve_league(league)
    resolved = resolved_f.body
    divine_price = resolved.get("DivinePrice") or 0
    sources: list[Fetched[Any]] = [resolved_f]
    try:
        if search:
            # poe2scout's own search takes only an exact, case-sensitive name or apiId ("Divine" finds
            # nothing), so match part of either, in any case, over the whole category instead.
            everything, fetches = await _whole_category(resolved["Value"], category)
            sources.extend(fetches)
            needle = search.lower()
            found = [c for c in everything
                     if needle in (c.get("Text") or "").lower() or needle in (c.get("ApiId") or "").lower()]
            listed, total, page, pages = found[:per_page], len(found), 1, (1 if found else 0)
        else:
            resp_f = await _scout.get_currencies_by_category(resolved["Value"], category, per_page=per_page)
            sources.append(resp_f)
            resp = resp_f.body
            listed, total = resp.get("Items", []), resp.get("Total")
            page, pages = resp.get("CurrentPage"), resp.get("Pages")
        divine_f, divine_change = await _divine_change(resolved["Value"])
    except (RuntimeError, httpx.HTTPError, ValueError) as e:
        return await _exchange_only(resolved["Value"], search, per_page, str(e))
    sources.append(divine_f)
    exchange_rates, exchange = await _exchange_hour(resolved["Value"])
    items = []
    for c in listed:
        price_ex = c.get("CurrentPrice")
        trend = price_trend(c.get("PriceLogs"))
        items.append(
            {
                "name": c.get("Text"),
                "apiId": c.get("ApiId"),
                "priceExalted": price_ex,
                "priceDivine": None
                if price_ex is None
                else _round(exalted_to_divine(price_ex, divine_price), 4),
                "quantityListed": c.get("CurrentQuantity"),
                "trend": None if trend is None else {
                    "days": trend["days"],
                    "minExalted": _round(trend["minExalted"], 2),
                    "maxExalted": _round(trend["maxExalted"], 2),
                    "changePct": _round(trend["changePct"], 1),
                    "changePctVsDivine": _round(change_vs_divine(trend["changePct"], divine_change), 1),
                },
                "exchange": _exchange_fields(exchange_rates.get(c.get("BaseItemTypeId") or "")),
            }
        )

    unknown: dict[str, Any] = {}
    note = "poe2scout reference prices (cached ~5 min). Currency/uniques only; no rare-affix search here."
    if not items:  # a real category with no match, or a name poe2scout doesn't have
        try:
            categories_f = await _scout.get_categories(resolved["Value"])
        except (RuntimeError, httpx.HTTPError, ValueError):
            categories_f = None  # the check is a nicety: answer as before
        if categories_f is not None:
            valid = [c.get("ApiId") for c in categories_f.body.get("CurrencyCategories") or []]
            if valid and category not in valid:
                sources.append(categories_f)
                unknown = {"unknownCategory": True, "validCategories": valid}
                note = f'poe2scout has no currency category "{category}" -- use one of validCategories.'

    return {
        "league": resolved["Value"],
        "divinePriceInExalted": divine_price,
        "total": total,
        "page": page,
        "pages": pages,
        **freshness(*sources),
        "source": "poe2scout",
        "exchange": exchange,
        **unknown,
        "items": items,
        "note": note,
    }


async def _exchange_only(league_value: str, search: str | None, per_page: int, scout_error: str) -> dict[str, Any]:
    """get_currency_prices with poe2scout down: the Currency Exchange's last hour alone, named from the item
    snapshot. The exchange has no categories, so a search covers everything it trades; with no search
    there's nothing to list. No poe2scout price, depth or trend, and no poe2scout freshness to report."""
    rates, exchange = await _exchange_hour(league_value)
    if "error" in exchange:
        return {"valid": False, "error": f"poe2scout: {scout_error}; {exchange['error']}",
                "note": "Both price sources are down: try again later."}
    snapshot = load_items()
    names = (snapshot or {}).get("exchange") or {}
    needle = (search or "").lower()
    found = sorted((name, base_id) for base_id, name in names.items() if needle and needle in name.lower())
    items = [{"name": name, "apiId": None, "priceExalted": None, "priceDivine": None, "quantityListed": None,
              "trend": None, "exchange": _exchange_fields(rates.get(base_id))} for name, base_id in found[:per_page]]
    divine = rates.get(DIVINE)
    if not names:
        note = "poe2scout is down, and there's no item snapshot to name the Currency Exchange's items."
    elif not search:
        note = "poe2scout is down and the Currency Exchange has no categories: search by name to price from it."
    else:
        note = ("poe2scout is down: these are the Currency Exchange's last hour alone -- no poe2scout price, "
                "depth or trend. The search covers everything the exchange trades, whatever the category.")
    return {
        "league": league_value,
        "divinePriceInExalted": _round(divine["exaltedPerUnit"], 2) if divine else None,
        "total": len(found),
        "page": 1,
        "pages": 1 if found else 0,
        "source": "exchange",
        "poe2scoutError": scout_error,
        "exchange": exchange,
        "items": items,
        "note": note,
    }


# The farming-relevant categories market_movers scans by default (poe2scout has 17 in all).
DEFAULT_MOVER_CATEGORIES = ["fragments", "essences", "breach", "delirium", "ritual", "expedition", "abyss", "runes"]


@mcp.tool()
async def market_movers(
    categories: list[str] | None = None,
    league: str | None = None,
    top: int = 5,
) -> dict[str, Any]:
    """The biggest 7-day risers and fallers per Path of Exile 2 currency category, measured in divine.

    categories: poe2scout currency category apiIds; defaults to the farming set (fragments, essences,
    breach, delirium, ritual, expedition, abyss, runes). Others include 'currency', 'ultimatum',
    'vaultkeys', 'uncutgems', 'lineagesupportgems', 'idol', 'incursion', 'verisium', 'vaal'.
    Moves are changePctVsDivine -- the item's own move with exalted's drift removed. Items listed
    fewer than 50 times are skipped as too thin to trust (`thin` counts them). Read-only; cached.

    Each mover also carries `exchange`, GGG's Currency Exchange beside poe2scout: its last hour (as in
    get_currency_prices: low/high/average exalted, volume) and its own 7-day move, `changePctVsDivine`,
    from the last 12 hours against the same 12 hours a week earlier (one hour alone is too noisy: hours
    differ by a median ~10%), for items with 100+ units traded in each -- or None. The two sources often
    disagree: poe2scout's figures aren't the exchange's trades. The top-level `exchange` dates the last hour
    on its own and gives `windowHours`, the exchange's `divineChangePct` and `thin` (or `error` /
    `movesError`). The first call fetches ~24 hours (~25 s); published hours are kept on disk after that.
    `source` is "poe2scout", or "exchange" when poe2scout is down (`poe2scoutError` says why): then
    `exchangeMovers` ranks the exchange's moves over everything it trades (no categories), named from the
    item snapshot. With both down, `valid` is false.
    """
    resolved_f = await _scout.resolve_league(league)
    league_value = resolved_f.body["Value"]
    top = max(1, min(top, 20))
    exchange_rates, exchange = await _exchange_hour(league_value)
    exchange_moved, week = await _exchange_week(league_value)
    if "error" not in exchange:
        exchange = {**exchange, **week}
    try:
        divine_f, divine_change = await _divine_change(league_value)
        sources: list[Fetched[Any]] = [resolved_f, divine_f]
        results = await _movers_by_category(league_value, categories, divine_change, top, sources,
                                            exchange_rates, exchange_moved)
    except (RuntimeError, httpx.HTTPError, ValueError) as e:
        return _exchange_movers_only(league_value, top, exchange_rates, exchange, exchange_moved, str(e))

    return {
        "league": league_value,
        "divineChangePct": _round(divine_change, 1),
        **freshness(*sources),
        "source": "poe2scout",
        "exchange": exchange,
        "categories": results,
        "note": (
            "Moves are ~7-day, in divine terms. A mover is a price signal, not a profit rate -- no "
            "drop rates or run times are known."
            if divine_change is not None else
            "Divine's own price history is unavailable, so no inflation-free moves could be ranked."
        ),
    }


EXCHANGE_WINDOW_HOURS = 12  # each end of the exchange's 7-day move: same hours of the day, a week apart
EXCHANGE_MOVE_MIN_VOLUME = 100  # units traded in each window, or the item's move is too thin to show


async def _exchange_week(league_value: str) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    """The exchange's 7-day moves: the last EXCHANGE_WINDOW_HOURS against the same hours a week before.
    Returns the moves by base id and what to report about them, or no moves and `movesError`."""
    try:
        now = await _exchange.recent_hours(EXCHANGE_WINDOW_HOURS)
        then = await _exchange.recent_hours(EXCHANGE_WINDOW_HOURS, offset_s=7 * 86400)
    except (RuntimeError, httpx.HTTPError, ValueError) as e:
        return {}, {"movesError": str(e)}

    def window(hours: list[Fetched[Any]]) -> dict[str, dict[str, Any]]:
        return exalted_rates([m for hour in hours for m in hour.body.get("markets") or []], league_value)

    moved = exchange_moves(window(now), window(then), min_volume=EXCHANGE_MOVE_MIN_VOLUME)
    return moved["moves"], {"windowHours": EXCHANGE_WINDOW_HOURS,
                            "divineChangePct": _round(moved["divineChangePct"], 1), "thin": moved["thin"]}


def _mover_exchange(rate: dict[str, Any] | None, move: dict[str, Any] | None) -> dict[str, Any] | None:
    """A mover's exchange block: its last hour and its own 7-day move, or None if it has neither."""
    if rate is None and move is None:
        return None
    fields = _exchange_fields(rate) or {"lowExalted": None, "highExalted": None, "averageExalted": None,
                                        "volume": None, "via": None}
    return {**fields, "changePctVsDivine": _round(move["changePctVsDivine"], 1) if move else None}


async def _movers_by_category(
    league_value: str, categories: list[str] | None, divine_change: float | None, top: int,
    sources: list[Fetched[Any]], exchange_rates: dict[str, dict[str, Any]], exchange_moved: dict[str, Any],
) -> dict[str, Any]:
    """poe2scout's movers per category, each with the exchange's block beside it."""
    results: dict[str, Any] = {}
    for category in categories or DEFAULT_MOVER_CATEGORIES:
        items, fetches = await _whole_category(league_value, category)  # a mover list must see it all
        sources.extend(fetches)
        if not items:
            results[category] = {"unknownCategory": True,
                                 "note": "poe2scout returned no items -- check the category apiId."}
            continue
        movers = rank_movers(items, divine_change, top=top)
        base_ids = {it.get("ApiId"): it.get("BaseItemTypeId") for it in items if it.get("ApiId")}

        def shape(m: dict[str, Any]) -> dict[str, Any]:
            return {
                "name": m["name"], "apiId": m["apiId"],
                "priceExalted": _round(m["priceExalted"], 2) if m["priceExalted"] is not None else None,
                "quantityListed": m["quantityListed"],
                "changePct": _round(m["changePct"], 1),
                "changePctVsDivine": _round(m["changePctVsDivine"], 1),
                "exchange": _mover_exchange(exchange_rates.get(base_ids.get(m["apiId"]) or ""),
                                            exchange_moved.get(base_ids.get(m["apiId"]) or "")),
            }

        results[category] = {
            "risers": [shape(m) for m in movers["risers"]],
            "fallers": [shape(m) for m in movers["fallers"]],
            "thin": movers["thin"],
            "noTrend": movers["noTrend"],
        }
    return results


def _exchange_movers_only(
    league_value: str, top: int, exchange_rates: dict[str, dict[str, Any]], exchange: dict[str, Any],
    exchange_moved: dict[str, dict[str, Any]], scout_error: str,
) -> dict[str, Any]:
    """market_movers with poe2scout down: the exchange's own moves, ranked over everything it trades."""
    if "error" in exchange:
        return {"valid": False, "error": f"poe2scout: {scout_error}; {exchange['error']}",
                "note": "Both price sources are down: try again later."}
    names = (load_items() or {}).get("exchange") or {}
    ranked = [{"name": names[base_id], "changePctVsDivine": _round(move["changePctVsDivine"], 1),
               "exchange": _mover_exchange(exchange_rates.get(base_id), move)}
              for base_id, move in exchange_moved.items() if base_id in names]
    risers = sorted((m for m in ranked if m["changePctVsDivine"] > 0),
                    key=lambda m: (-m["changePctVsDivine"], m["name"]))
    fallers = sorted((m for m in ranked if m["changePctVsDivine"] < 0),
                     key=lambda m: (m["changePctVsDivine"], m["name"]))
    return {
        "league": league_value,
        "divineChangePct": exchange.get("divineChangePct"),
        "source": "exchange",
        "poe2scoutError": scout_error,
        "exchange": exchange,
        "categories": {},
        "exchangeMovers": {"risers": risers[:top], "fallers": fallers[:top], "thin": exchange.get("thin")},
        "note": ("poe2scout is down: these are the Currency Exchange's own 7-day moves, in divine terms, over "
                 "everything it trades -- no categories. A mover is a price signal, not a profit rate."),
    }


@mcp.tool()
async def price_unique(name: str, league: str | None = None) -> dict[str, Any]:
    """Look up the current price of a Path of Exile 2 unique item (or currency) by name.

    Matches against poe2scout's priced item list. Returns price in exalted and divine, plus
    close-name suggestions when there's no exact match.
    """
    resolved_f = await _scout.resolve_league(league)
    resolved = resolved_f.body
    divine_price = resolved.get("DivinePrice") or 0
    items_f = await _scout.get_items(resolved["Value"])
    items = items_f.body
    fresh = freshness(resolved_f, items_f)
    needle = name.strip().lower()

    def label(i: dict[str, Any]) -> str:
        return (i.get("Name") or i.get("Text") or "").lower()

    for i in items:
        if label(i) == needle:
            return {
                "league": resolved["Value"],
                "match": i.get("Name") or i.get("Text"),
                "type": i.get("Type"),
                "category": i.get("CategoryApiId"),
                "priceExalted": i.get("CurrentPrice"),
                "priceDivine": _round(exalted_to_divine(i.get("CurrentPrice", 0), divine_price), 4),
                **fresh,
                "confidenceHint": "Exact name match against poe2scout reference price.",
            }

    near = [
        {"name": i.get("Name") or i.get("Text"), "priceExalted": i.get("CurrentPrice")}
        for i in items
        if needle in label(i) or (label(i) and label(i) in needle)
    ][:8]
    return {
        "league": resolved["Value"],
        "match": None,
        "suggestions": near,
        **fresh,
        "note": (
            "No exact match; closest names above. poe2scout covers currencies + uniques, not rare gear."
            if near
            else "No match. poe2scout only prices currencies and uniques; rare items need the /trade2 adapter."
        ),
    }


@mcp.tool()
async def value_currency(
    holdings: list[dict[str, Any]],
    league: str | None = None,
) -> dict[str, Any]:
    """Value a Path of Exile 2 currency/item inventory at current poe2scout prices.

    holdings: list of {name, count} -- e.g. [{"name": "Divine Orb", "count": 11}, ...]. Names should
    be canonical (normalize shorthand via poe2-core's currency glossary first). Returns per-line and
    total worth in exalted (the base unit) and divine, plus any names that didn't match a priced item.
    Use it for net worth and "can I afford this?" -- deterministic arithmetic, not estimated.

    `exchange` values the same holdings at GGG's Currency Exchange's last hour (named from the item
    snapshot): `lowExalted` (toward what selling fast fetches), `highExalted` (the game's market ratio
    sits at the high end), `averageExalted`, per-line the same, `untraded` (traded on the exchange but
    not that hour) and `unknown` (not an exchange item), plus its own `fetchedAt`/`ageSeconds` -- or
    `error`. `source` is "poe2scout", or "exchange" when poe2scout is down (`poe2scoutError` says why):
    then only `exchange` is filled in. With both down, `valid` is false.
    """
    resolved_f = await _scout.resolve_league(league)
    resolved = resolved_f.body
    divine_price = resolved.get("DivinePrice") or 0
    rates, exchange = await _exchange_hour(resolved["Value"])
    if "error" not in exchange:
        exchange = {**_exchange_valuation(rates, holdings), **exchange}
    try:
        items_f = await _scout.get_items(resolved["Value"])
    except (RuntimeError, httpx.HTTPError, ValueError) as e:
        if "error" in exchange:
            return {"valid": False, "error": f"poe2scout: {e}; {exchange['error']}",
                    "note": "Both price sources are down: try again later."}
        divine = rates.get(DIVINE)
        return {"league": resolved["Value"],
                "divinePriceInExalted": _round(divine["exaltedPerUnit"], 2) if divine else None,
                "lines": [], "totalExalted": None, "totalDivine": None, "unmatched": [],
                "source": "exchange", "poe2scoutError": str(e), "exchange": exchange,
                "note": "poe2scout is down: valued from the Currency Exchange's last hour alone (`exchange`)."}
    valued = value_holdings(items_f.body, holdings, divine_price)
    return {
        "league": resolved["Value"],
        "divinePriceInExalted": divine_price,
        "lines": [
            {
                "name": ln["name"],
                "count": ln["count"],
                "unitExalted": _round(ln["unitExalted"], 3),
                "valueExalted": _round(ln["valueExalted"], 2),
                "valueDivine": _round(ln["valueDivine"], 3),
            }
            for ln in valued["lines"]
        ],
        "totalExalted": _round(valued["totalExalted"], 2),
        "totalDivine": _round(valued["totalDivine"], 3),
        "unmatched": valued["unmatched"],
        **freshness(resolved_f, items_f),
        "source": "poe2scout",
        "exchange": exchange,
        "note": (
            "Valued at current poe2scout prices (cached ~5 min). Unmatched names weren't found as a "
            "priced item -- check spelling or normalize via the currency glossary."
        ),
    }


def _exchange_valuation(rates: dict[str, dict[str, Any]], holdings: list[dict[str, Any]]) -> dict[str, Any]:
    """value_on_exchange over the item snapshot's names, rounded for the answer."""
    valued = value_on_exchange(rates, ((load_items() or {}).get("exchange") or {}), holdings)
    return {
        "lowExalted": _round(valued["lowExalted"], 2),
        "highExalted": _round(valued["highExalted"], 2),
        "averageExalted": _round(valued["averageExalted"], 2),
        "lines": [{**ln, **{k: _round(ln[k], 2) for k in ("lowExalted", "highExalted", "averageExalted")}}
                  for ln in valued["lines"]],
        "untraded": valued["untraded"],
        "unknown": valued["unknown"],
    }


@mcp.tool()
async def find_stat_filters(affix: str, limit: int = 6) -> dict[str, Any]:
    """Resolve a human affix line to Path of Exile 2 trade stat-filter ids.

    Feed it what an item mod reads like -- e.g. '+80 to maximum Life', '30% increased Cold Damage',
    'Movement Speed' -- and it returns candidate filter ids (best match first) to use in
    build_trade_filter / search_trade. Numbers are treated as wildcards, so the value never blocks
    the match. Runs no trade search and returns no listings -- it only reads GGG's stat-filter
    reference, which it fetches once and caches for 6h, so the first call after a cold start is
    a live (rate-limited) request and later ones are free.
    """
    matches = await _trade.find_stats(affix, limit=limit)
    return {
        "affix": affix,
        "matches": matches,
        "note": "Use a match's 'id' as a stat filter id. Empty means no filter matched that wording.",
    }


def _stat_filters_from(stats: list[dict[str, Any]] | None) -> list[StatFilter]:
    out: list[StatFilter] = []
    for s in stats or []:
        sid = s.get("id")
        if not sid:
            continue
        out.append(StatFilter(id=sid, min=s.get("min"), max=s.get("max")))
    return out


@mcp.tool()
async def build_trade_filter(
    category: str | None = None,
    stats: list[dict[str, Any]] | None = None,
    max_price: float | None = None,
    price_currency: str = "divine",
    online_only: bool = True,
    max_level: int | None = None,
) -> dict[str, Any]:
    """Build a Path of Exile 2 /trade2 search body from filters, WITHOUT running a live search.

    Pure construction -- safe, no rate limit, no account contact. Use it to show the player the exact
    filter, or hand the returned 'query' to search_trade to run it.

    category: type option like 'armour.boots', 'weapon.crossbow', 'accessory.ring', 'jewel'.
    stats: list of {id, min?, max?}; get ids from find_stat_filters.
    max_price: optional ceiling in price_currency (e.g. your currency budget).
    max_level: optional; the character's level, so only items it can wear now come back. At least 1.
    """
    query = build_query(
        stats=_stat_filters_from(stats),
        category=category,
        max_price=max_price,
        price_currency=price_currency,
        online_only=online_only,
        max_level=max_level,
    )
    return {
        "query": query,
        "note": (
            "Filter built offline. Pass 'query' to search_trade to fetch live listings, or open the "
            "trade site and set these filters yourself. This tool never buys or whispers."
        ),
    }


@mcp.tool()
async def search_trade(
    query: dict[str, Any],
    league: str | None = None,
    limit: int = 10,
) -> dict[str, Any]:
    """Run a live, read-only Path of Exile 2 /trade2 search and return the top listings.

    Pass a 'query' from build_trade_filter. Returns a clickable trade-site link plus up to `limit`
    cheapest matching listings (name, mods, price, seller, and the whisper text for you to copy).
    `priceStats` gives min/median/max in exalted and the max/min spread over the listings shown --
    the cheap end of the market, since results are price-ascending -- for grounding confidence.
    If poe2scout can't be reached, the listings still come back: only exalted prices are converted,
    and `note` says so. Rate-limited and cached; it never buys, lists, or whispers on your behalf --
    you act.
    """
    league_f = await _scout.resolve_league(league)
    league_id = league_f.body["Value"]
    limit = max(1, min(limit, 20))

    search_f = await _trade.search(league_id, query)
    sources = [league_f, search_f]
    result = search_f.body
    query_id = result.get("id")
    hashes = result.get("result") or []
    # `result` holds at most 100 hashes; `total` is the real match count (trade2 caps it at 10000).
    total = result.get("total", len(hashes))
    listings: list[dict[str, Any]] = []
    if query_id and hashes:
        entries_f = await _trade.fetch(query_id, hashes[:limit])
        sources.append(entries_f)
        listings = [summarize_listing(e) for e in entries_f.body]

    rates: dict[str, float] = {}
    scout_down = False
    if listings:
        try:
            items_f = await _scout.get_items(league_id)
            sources.append(items_f)
            rates = rates_from_items(items_f.body)
        except (RuntimeError, httpx.HTTPError, ValueError):
            # The listings come from trade2 and still stand. Exalted is the base unit, so it converts at 1.
            rates, scout_down = {"exalted": 1.0}, True
    stats = listing_price_stats(listings, rates)

    note = (
        "Read-only trade search (cached). Open 'url' to browse/whisper yourself; the tool never "
        "contacts sellers. 0 matches means the filter is too tight -- widen it and search again."
        if total else
        "No listings matched. Loosen the filters (drop a min, allow offline, raise the price cap)."
    )
    if scout_down:
        note = ("poe2scout was unreachable, so only exalted prices were converted; the other currencies "
                "are in priceStats.unconvertedCurrencies. " + note)

    return {
        "league": league_id,
        "url": human_search_url(league_id, query_id) if query_id else None,
        "matched": total,
        "shown": len(listings),
        **freshness(*sources),
        "priceStats": {
            "basis": f"cheapest {stats['count']} listed",
            "count": stats["count"],
            "converted": stats["converted"],
            "unconvertedCurrencies": stats["unconvertedCurrencies"],
            "minExalted": _round(stats["minExalted"], 2),
            "medianExalted": _round(stats["medianExalted"], 2),
            "maxExalted": _round(stats["maxExalted"], 2),
            "spreadRatio": _round(stats["spreadRatio"], 2),
        },
        "listings": listings,
        "note": note,
    }


@mcp.tool()
async def fetch_guide(url: str) -> dict[str, Any]:
    """Fetch a Path of Exile 2 build guide's text, respecting robots.txt and content licenses.

    Returns the readable page text when fetching is permitted and works. When it isn't, returns a
    `route` telling how to get the guide another way instead of scraping around the block:
      - route "paste": the site forbids automated/AI use (e.g. Maxroll/Ziff Davis) or robots blocks it
        -- ask the player for the guide's PoB code or pasted text.
      - route "browser": the site bot-blocked the server fetch (e.g. Mobalytics/Cloudflare) -- the
        assistant opens it in a browser and reads it there; at a bot check it asks the player to open
        it instead, or to paste the PoB code.
    `partial: true` means some content loads client-side and detail may be missing. Never bypasses a
    block or a stated no-AI policy.
    """
    return await asyncio.to_thread(_guides.fetch, url)


@mcp.tool()
async def patch_notes(
    version: str | None = None,
    search: list[str] | None = None,
    since: str | None = None,
    sections: list[str] | None = None,
    kinds: list[str] | None = None,
) -> dict[str, Any]:
    """Path of Exile 2's official patch notes, verbatim, GGG's posts only: pathofexile2.com's community Patch
    Notes (1.0 on) merged with the pathofexile.com forum (Early Access, before 1.0). A patch in both comes
    from pathofexile2.com -- the forum's 1.0.0 thread only points there. If one source can't be read, the
    other's threads come back and `unavailable` names the one missing ([{source, error}]).

    No `version`: the list of patch-note threads, newest first -- the newest page, or with `since`
    ("0.4.0") every thread back to and including that version. Each: {title, version, kind, url,
    threadId, posted}; threadId is a forum thread id ("4000864") or a pathofexile2.com post ("post/683"); posted is
    the day GGG posted the thread, not the day the patch went live -- a content update's notes go up
    days before it launches; kind is "content" (a content update's notes, 0.5.0 or 0.5.5), "lettered" (0.5.5b),
    "hotfix", or "other" (restarts, maintenance); `kinds` keeps only those kinds. Early Access launched
    without a 0.1.0 notes thread, so since="0.1.0" reaches the oldest notes there are. With `search` or
    `sections` too, every listed thread is
    read and filtered as below, and only the threads with a line kept come back, each with {lines,
    matched, total}, plus any that couldn't be read, with `error`. `threadsRead` counts every thread read,
    kept or not, and the top-level `matched` every line kept. One call covers a whole gap; a cold cache
    reads about a thread a second.

    With `version` -- a version ("0.5.0", "0.5.5b": its Patch Notes thread), an exact thread title
    ("0.5.5 Hotfix 3"), or a threadId: that thread's {title, version, kind, url, threadId, posted,
    outline: [{section, lines}], lines: [{section, text}], matched, total}. Each line is one list item or
    paragraph of GGG's text, whitespace collapsed, under the heading it sits in. `outline` is every
    heading in order with its line count. A bold line on its own is a heading too: under another
    heading it nests ("Ascendancy Changes / Deadeye"), and point releases (0.5.4) mark every section
    that way. The overview, when there is one, is the first section, under the post's title -- an
    x.y.0 update says more under its league's heading ("The Runes of Aldur League"), and 0.5.5 starts
    straight at it.
    `sections` (words, any case) keeps the lines under headings containing any of them; `search` (terms,
    any case) keeps the lines containing any of them; given both, a line must pass both. `matched` counts
    the lines kept, `total` every line. A content update can run to ~900 lines -- too many for one answer
    -- so read its outline and overview, and search it for a build's terms, rather than reading it whole.

    Cached: the thread list for an hour, a forum thread's notes for a week, a pathofexile2.com post's for
    an hour (GGG edits launch posts to add updates, under "Updated Patch Notes"). `ageSeconds` is our copy's age. A
    thread that can't be found or fetched gives `error`.
    """
    def kept(lines: list[dict[str, str]]) -> list[dict[str, str]]:
        lines = section_lines(lines, sections) if sections else lines
        return search_lines(lines, search) if search else lines

    try:
        if version is None:
            listed = await _patch_notes.threads(since)
            entries = [t for t in listed.body["threads"] if not kinds or t["kind"] in kinds]
            missing = {"unavailable": listed.body["unavailable"]} if listed.body["unavailable"] else {}
            if not (search or sections):
                return {"threads": entries, **missing, **freshness(listed)}
            threads, fetches, read_count = [], [listed], 0
            for entry in entries:
                try:
                    read = await _patch_notes.thread(entry["threadId"])
                except (LookupError, RuntimeError, httpx.HTTPError) as e:
                    threads.append({**entry, "error": str(e)})
                    continue
                fetches.append(read)
                read_count += 1
                lines = kept(read.body["lines"])
                if lines:  # over a long gap most threads match nothing; listing them all swamped the reply
                    threads.append({**entry, "lines": lines, "matched": len(lines), "total": len(read.body["lines"])})
            return {"threads": threads, "matched": sum(t.get("matched", 0) for t in threads),
                    "threadsRead": read_count, **missing, **freshness(*fetches)}
        fetched = await _patch_notes.thread(version)
    except (LookupError, ValueError, RuntimeError, httpx.HTTPError) as e:
        return {"error": str(e)}
    thread = fetched.body
    lines = kept(thread["lines"])
    return {**{k: v for k, v in thread.items() if k != "lines"}, "outline": outline(thread["lines"]),
            "lines": lines, "matched": len(lines), "total": len(thread["lines"]), **freshness(fetched)}


_PASTE_POB = "Paste the code from Path of Building: Import/Export -> Generate -> Copy."


@mcp.tool()
async def parse_pob_code(
    code: str,
    tree_spec: int | None = None,
    skill_set: int | None = None,
    item_set: int | None = None,
) -> dict[str, Any]:
    """Decode a Path of Building 2 export code into a structured build summary.

    Accepts a raw PoB code or raw PoB XML -- not a share link (pobb.in links hold an id, not the
    code). Returns the character (level/class/ascendancy), computed stats (resistances, life, energy
    shield, DPS), a skill set's gems, equipped items with implicit and explicit mods, and a passive
    tree: allocated node ids, socketed jewels, named keystones/notables, the ascendancy choices
    taken, and passive/ascendancy point counts (names and counts come from a bundled tree snapshot;
    if the build's tree version has none, `tree.note` says so and only ids are returned) -- so a
    pasted PoB code can feed poe2-gear-upgrade / poe2-build-review without a character screenshot.

    A build can carry several tree specs, skill sets, and item sets -- guides often keep one per
    stage. `sets` lists all three by 1-based position with titles and which is active. By default
    the active ones are parsed; pass `tree_spec` / `skill_set` / `item_set` (a position from `sets`)
    to parse another. Computed stats only exist for the active sets: `statsNote` says so when a
    selector picks a different one, and when the code has none at all (Solved Exile's leave them out:
    missing, not zero). An out-of-range position is an error, never a fallback.

    `campaignRewards` gives the campaign's permanent rewards, which from 1.0 are free passive nodes:
    `taken` (allocated in the parsed tree; a pick-one names its `option`, None when the choice isn't
    saved), `notTaken` (a pick-one lists its `options`), each with its `node`, `name` and `stat`, and
    `unmatched` saved choices the tree snapshot doesn't know. Weapon-set points are left out (the tree
    counts them). Only when `fromCharacter` is true (PoB imported the character) does it say what the
    player took; otherwise it's what the guide's author allocated. A tree from before 1.0, or one with
    no reward node allocated (an import from Solved Exile, or from a PoB that didn't know the nodes,
    loses them all), gives only a `note`: it says nothing about which rewards were taken.
    Offline; no network.
    """
    try:
        return _parse_pob(code, tree_spec, skill_set, item_set)
    except PobSelectionError as e:
        return {"valid": False, "error": str(e), "note": "Pick a position listed in `sets`."}
    except PobError as e:
        return {"valid": False, "error": str(e), "note": _PASTE_POB}


@mcp.tool()
async def list_pob_builds(folder: str | None = None) -> dict[str, Any]:
    """The builds the player saved in Path of Building 2, newest first, to pick one for read_pob_build.

    PoB2 saves to Documents\\Path of Building (PoE2)\\Builds and any subfolders the player made there.
    folder: only after a "no-folder" -- their "Path of Building (PoE2)" folder or the folder their builds
    are saved in, as the player gives it; kept for next time.

    Returns {"status": "ok", "folder", "builds": [{file (its path inside the folder -- pass it to
    read_pob_build), name, modified (local time it was last saved), className, ascendancy (None when not
    ascended), level, treeVersion (e.g. "0_5" for patch 0.5)}]}. A build that couldn't be read (OneDrive
    keeps some online-only, and offline they can't download) has `error` in place of class and level.
    "no-folder" (`checked`, or `error` for a folder refused) when none is found. A saved build is as old as
    `modified`: it's the player's plan or an old import, not necessarily the character now.
    Local files only, no network.
    """
    root = store.data_dir()
    config = store.read_config(root)
    if folder:
        try:
            builds = pobfolder.accept_folder(folder)
        except ValueError as e:
            return {"status": "no-folder", "error": str(e)}
        config["pobBuilds"] = str(builds)
        store.write_config(root, config)
    else:
        saved = config.get("pobBuilds")
        documents = documents_folders()
        builds = pobfolder.find_builds_folder(saved, documents)
        if builds is None:
            checked = ([saved] if saved else []) + [str(d / pobfolder.POB_FOLDER / pobfolder.BUILDS_FOLDER) for d in documents]
            return {"status": "no-folder", "checked": checked}
    return {"status": "ok", "folder": str(builds), "builds": pobfolder.list_builds(builds)}


@mcp.tool()
async def read_pob_build(
    file: str,
    tree_spec: int | None = None,
    skill_set: int | None = None,
    item_set: int | None = None,
) -> dict[str, Any]:
    """Read one build the player saved in Path of Building 2: the same summary parse_pob_code gives for an
    export code (character, stats, gems, items, tree, `sets`, `campaignRewards`), plus `file` and
    `modified` (local time it was last saved).

    file: a `file` list_pob_builds gave -- a path inside the builds folder it found. tree_spec / skill_set
    / item_set: as for parse_pob_code. `valid` false with `error` when the file is refused, can't be read,
    or isn't a PoB2 build. Local files only, no network.
    """
    config = store.read_config(store.data_dir())
    builds = pobfolder.find_builds_folder(config.get("pobBuilds"), documents_folders())
    if builds is None:
        return {"valid": False, "error": "no Path of Building builds folder found", "note": "Call list_pob_builds first."}
    try:
        xml, modified = pobfolder.read_build(builds, file)
    except (OSError, ValueError) as e:
        return {"valid": False, "error": str(e)}
    if pobfolder.build_header(xml) is None:
        return {"valid": False, "error": f"{file} isn't a Path of Building 2 build"}
    try:
        parsed = parse_pob_xml(xml, tree_spec, skill_set, item_set)
    except PobSelectionError as e:
        return {"valid": False, "error": str(e), "note": "Pick a position listed in `sets`."}
    except PobError as e:
        return {"valid": False, "error": str(e)}
    return {**parsed, "file": file, "modified": modified}


@mcp.tool()
async def write_build_plan(
    code: str,
    name: str,
    author: str | None = None,
    link: str | None = None,
    folder: str | None = None,
    overwrite: bool = False,
) -> dict[str, Any]:
    """Write a guide's Path of Building code into the in-game Build Planner: one plan per tree spec (with
    the skill set and item set sharing its title), named "<name> - <stage number> <spec title>" (a single
    spec has no number), carrying the guide's notes on passives, gems and gear. In game: P -> the Build
    Planner icon at the top left -> pick the plan. The dropdown sorts by name and shows about 30
    characters, so keep `name` short.

    code: the guide's PoB code (or raw PoB XML), passed whole -- its notes go to the files, never into the
    reply. name: the build's name; the export doesn't carry it. author: the guide's creator, only when
    known -- never invent one. link: the guide's page. folder: only when the player named one after a
    "no-folder" -- their "Path of Exile 2" folder or the BuildPlanner folder in it; it's kept for next time.

    Writing the same guide again (same `link`) updates its plans without asking: only stages the guide
    changed are rewritten, so an unchanged plan keeps the day it was written.

    `status` says what happened and what comes next:
      - "written" (something was written) or "unchanged" (the plans were already up to date): `plans` lists
        each plan in the guide's order -- name, file, `state` ("new", "changed" or "unchanged"), how many
        passives, skills and gear slots it holds, and `leftOut` ({what, why}: what had no place in the
        planner, as a code to put in plain words). A "changed" plan's `changes` says what the guide changed
        in that stage: notables and keystones by name (other passives counted), skills and supports added
        or removed, how many notes changed, suggested uniques, the ascendancy. `gone` names this build's
        plan files the guide no longer has -- left in place; ask the player, and remove them with
        remove_build_plans. `unpaired` names the PoB's skill and item sets no tree spec took. A `warning`,
        when present, must be passed on.
      - "exists": the files in `existing` are in the way and not provably this guide's (another link, no
        link, or not a plan), and nothing was written. Ask the player, then call again with overwrite=true
        to replace them.
      - "no-folder": the planner folder wasn't found (`checked` lists where it looked), or the one named was
        refused (`error`). Ask the player where their Documents\\My Games\\Path of Exile 2 folder is and
        pass it as `folder`.
      - "invalid": `error` says why -- not a PoB code, no passive tree, no item snapshot. Nothing written.
    Offline; no network. Writes only into the planner folder, and never deletes.
    """
    try:
        parsed = parse_loadouts(decode_pob_code(code))
    except PobError as e:
        return {"status": "invalid", "error": str(e), "note": _PASTE_POB}
    loadouts = parsed["loadouts"]
    if not loadouts:
        return {"status": "invalid", "error": "This PoB has no passive tree to plan."}
    items = load_items()
    if items is None:
        return {"status": "invalid", "error": "no item snapshot is installed"}

    planner, refusal = _planner_folder(folder)
    if planner is None:
        return refusal

    today = date.today().isoformat()
    uniques = set(items["uniques"]) if "uniques" in items else None  # an older snapshot has no list to check
    results = [plan_build(_numbered(loadout, stage, len(loadouts)), name, items["passives"], author=author,
                          link=link, description=_plan_description(stage, len(loadouts), today),
                          unique_names=uniques)
               for stage, loadout in enumerate(loadouts, 1)]
    on_disk = read_plans(planner)
    file_of = {entry["plan"]["name"].casefold(): entry["file"] for entry in on_disk}
    compared = compare_plans([result["build"] for result in results], [entry["plan"] for entry in on_disk],
                             name, link)
    if compared["conflict"] and not overwrite:
        return {"status": "exists", "folder": str(planner),
                "existing": [file_of[plan_name.casefold()] for plan_name in compared["conflict"]]}

    to_write = [result["build"] for result in results if result["build"]["name"] in compared["write"]]
    written: dict[str, str] = {}
    if to_write:
        out = write_plans(planner, to_write)
        if not out["written"]:
            # Overwrite only this build's own plans; anything else in the way is the player's call.
            ours = {file_of[stage["name"].casefold()].casefold()
                    for stage in compared["stages"] if stage["state"] != "new"}
            others = [file for file in out["existing"] if file.casefold() not in ours]
            if others and not overwrite:
                return {"status": "exists", "folder": str(planner), "existing": others}
            out = write_plans(planner, to_write, overwrite=True)
        written = {plan["name"]: plan["file"] for plan in out["plans"]}

    plan_on_disk = {entry["plan"]["name"].casefold(): entry["plan"] for entry in on_disk}
    passive_names: dict[str | None, dict[str, str]] = {}
    plans = []
    for stage, result, loadout in zip(compared["stages"], results, loadouts):
        build = result["build"]
        plan = {"name": build["name"], "file": written.get(build["name"]) or file_of[build["name"].casefold()],
                "state": stage["state"], "passives": len(build.get("passives", [])),
                "skills": len(build.get("skills", [])), "gear": len(build.get("inventory_slots", [])),
                "leftOut": result["leftOut"]}
        if stage["state"] == "changed":
            version = loadout["treeVersion"]
            if version not in passive_names:
                passive_names[version] = _passive_names(items["passives"], version)
            plan["changes"] = plan_changes(plan_on_disk[build["name"].casefold()], build,
                                           passive_names=passive_names[version], gem_names=items.get("gems", {}))
        plans.append(plan)
    reply = {"status": "written" if to_write else "unchanged", "folder": str(planner), "plans": plans,
             "gone": [file_of[plan_name.casefold()] for plan_name in compared["gone"]],
             "unpaired": parsed["unpaired"]}
    warning = _tree_warning(loadouts, items.get("patch"))
    if warning:
        reply["warning"] = warning
    return reply


@mcp.tool()
async def remove_build_plans(files: list[str]) -> dict[str, Any]:
    """Remove plans from the in-game Build Planner, by file name -- the `gone` files write_build_plan
    listed, once the player says yes. Only plain .build file names in the planner folder; a file already
    gone is skipped.

    Returns {"status": "removed", "folder", "removed": [file names]}; "no-folder" (`checked`) when the
    planner folder isn't found; "invalid" (`error`) for a name that isn't a plan file -- nothing removed.
    """
    planner, refusal = _planner_folder(None)
    if planner is None:
        return refusal
    try:
        removed = remove_plans(planner, files)
    except ValueError as e:
        return {"status": "invalid", "error": str(e)}
    return {"status": "removed", "folder": str(planner), "removed": removed}


def _planner_folder(folder: str | None) -> tuple[Path | None, dict[str, Any]]:
    """The planner folder, or None and the "no-folder" reply. A folder the player named wins, and is kept in
    config.json for next time; else the saved one while its game folder is there; else the one found."""
    root = store.data_dir()
    config = store.read_config(root)
    if folder:
        try:
            planner = accept_folder(folder)
        except ValueError as e:
            return None, {"status": "no-folder", "error": str(e)}
        config["buildPlannerFolder"] = str(planner)
        store.write_config(root, config)
        return planner, {}
    saved = config.get("buildPlannerFolder")
    documents = documents_folders()
    found = find_planner_folder(saved, documents)
    if found is None:
        checked = ([Path(saved).parent] if saved else []) + [doc / "My Games" / GAME_FOLDER for doc in documents]
        return None, {"status": "no-folder", "checked": [str(path) for path in checked]}
    return found, {}


def _passive_names(passive_ids: dict[str, str], tree_version: str | None) -> dict[str, str]:
    """The passives worth naming in a change report -- notables and keystones, by the PassiveSkills Id a plan
    names them by -- from the item snapshot's ids and the tree snapshot for the guide's tree version. None
    for a version with no tree snapshot: its passives are counted instead."""
    nodes = (_tree_snapshot(tree_version) or {}).get("nodes", {})
    return {passive_id: nodes[node]["name"] for node, passive_id in passive_ids.items()
            if node in nodes and nodes[node]["kind"] in ("notable", "keystone")}


def _numbered(loadout: dict[str, Any], stage: int, stages: int) -> dict[str, Any]:
    """The loadout with its stage number leading its title, so the plans keep the guide's order in the
    game's dropdown, which sorts by name and cuts it at about 30 characters. Padded so that 10 follows 9;
    a single stage has nothing to order."""
    if stages == 1:
        return loadout
    number = f"{stage:0{len(str(stages))}d}"
    return {**loadout, "title": f"{number} {loadout['title']}" if loadout["title"] else number}


def _plan_description(stage: int, stages: int, today: str) -> str:
    """Shown when the player hovers the plan's name in game; the date tells a plan from a later guide update."""
    written = f"Written {today} from the guide's PoB."
    return f"Stage {stage} of {stages}. {written}" if stages > 1 else written


def _tree_warning(loadouts: list[dict[str, Any]], patch: str | None) -> str | None:
    """When a loadout's tree is another 0.x than the passive ids: nodes changed since may map wrong or not
    at all. Node ids mostly carry over, so the plans are written anyway."""
    if not patch:
        return None
    current = ".".join(patch.split(".")[:2])
    other = sorted({lo["treeVersion"].replace("_", ".") for lo in loadouts if lo["treeVersion"]} - {current})
    if not other:
        return None
    return (f"The guide's tree is {' and '.join(other)} but the passive ids are {patch}'s: passives changed "
            "since then may be wrong or left out.")


@mcp.tool()
async def summarize_tree(
    main: list[int],
    tree_version: str,
    weapon_set_1: list[int] | None = None,
    weapon_set_2: list[int] | None = None,
    ascendancy: list[int] | None = None,
) -> dict[str, Any]:
    """Name and count a Path of Exile 2 passive tree from bare node ids.

    For guides with no PoB code -- e.g. Mobalytics, whose page data lists each variant's tree as
    `node-<id>` slugs (strip the `node-` prefix). Pass the main tree, each weapon set's nodes, and
    the ascendancy nodes; the lists may be disjoint or overlap. `tree_version` is the snapshot to
    name against, e.g. "0_5" for patch 0.5.x. Returns the same block as `parse_pob_code`'s `tree`
    (node ids, named keystones/notables, ascendancy choices, passive/ascendancy point counts),
    without `jewels`; if there's no snapshot for the version, `note` says so and only ids come back.
    Offline; no network.
    """
    return _summarize_tree(main, tree_version, weapon_set_1, weapon_set_2, ascendancy)


@mcp.tool()
async def get_stash_layout(tab: str) -> dict[str, Any]:
    """Which item sits in each slot of a Path of Exile 2 special stash tab, for reading a screenshot.

    The special tabs are fixed layouts: a slot always holds the same item, held or not -- so name an
    item from its slot, and read only the count from the image. `tab` is one of: abyss, breach,
    currency, delirium, essence, expedition, fragment, ritual, socketable.

    Returns `rows` in reading order (by `subTab` page, then top to bottom, each row left to right),
    each slot {key, item} plus w/h when wider or taller than one slot and `label` for a Ritual group
    icon; `item` null is an open slot that can hold anything. `onlyWhenHeld` lists slots that appear
    only while the player has the item. `craftingSlot` says the tab has one (it's left out of rows
    and never read). `overlaps` names slot pairs the data puts on the same spot -- confirm those
    in game. `patch` is the snapshot's patch; if the league's is newer, the layout may be stale.
    Offline; no network.
    """
    return stashlayout.stash_layout(tab)


# What the item-data tools answer when no item snapshot ships.
_NO_ITEM_SNAPSHOT = {"valid": False, "error": "no item snapshot is installed",
                     "note": "Regenerate one with `python -m poe2_mcp.gamedata` (see CONTRIBUTING.md)."}


@mcp.tool()
async def mod_tiers(base: str, search: str | None = None, item_level: int | None = None) -> dict[str, Any]:
    """Which mods a Path of Exile 2 base can roll, from the game's own data: each mod family with its
    side (prefix/suffix) and every tier's name, text and the item level it needs. Gear, waystones and
    tablets.

    base: the item's base type as its item text names it, e.g. 'Rusted Greathelm', 'Waystone (Tier 15)'
    or 'Ritual Tablet' (any case). An unknown name returns `suggestions`; a name with several variants
    returns each, with its requirements. A waystone rolls its tier band's mods (T1-5, T6-10, T11-15,
    T16), not by item level: each of its mods' `itemLevel` is 1, and its `text` is the whole mod -- what
    it does to the map and what it pays ("25% more Waystones found in Area", "10% more Pack size").
    search: optional; part of a tier's text or a family's name, e.g. 'fire resistance' or 'minion'. A
    found base with no matching family means that mod can't roll on it.
    item_level: optional; the item's item level -- each tier then says whether it `canRoll` there.
    `patch` is the game patch the data is from; if the league's is newer, it may be stale. No odds: the
    game data says what can roll, not how likely it is. Offline.
    """
    items = load_items()
    if items is None:
        return {**_NO_ITEM_SNAPSHOT}
    return _mod_tiers(items, base, search, item_level)


@mcp.tool()
async def item_text(search: str) -> dict[str, Any]:
    """What a Path of Exile 2 currency item does, in the game's own words: anything the Currency Exchange
    trades -- orbs, omens, essences, alloys, catalysts, liquid emotions, shards -- and every rune, soul
    core and idol (augments).

    search: an item's name, or words from what it does, in any case. 'Chaos Orb' finds the orb and the
    omens that change it; 'instil' finds what Instils amulets; 'maximum life' finds the essences that add
    it. Each match gives `text` (what it does) and `use` (how it's used, and on what) -- quote them,
    don't paraphrase. An essence, alloy or augment also has `adds`: for each kind of item it fits (`on`),
    what it adds there (`text`). An essence's or alloy's row says whether that's a prefix or suffix
    (`side`). An augment's row may have `bonded`: a Bonded modifier, which the game gives only to a Shaman
    who allocated Wisdom of the Maji (`text` is empty where that's all it has). An augment's `limit` caps
    how many can be socketed ("1 Ancient Augment": one at a time); `level` is its level requirement. An
    exact name comes first. Up to 20 matches; `total` counts them all -- if it's more, narrow the search.
    No match returns `suggestions`. `patch` is the game patch the data is from; if the league's is newer,
    it may be stale. Offline.
    """
    items = load_items()
    if items is None:
        return {**_NO_ITEM_SNAPSHOT}
    return _item_text(items, search)


@mcp.tool()
async def trial_pool(trial: str, search: str | None = None) -> dict[str, Any]:
    """What a Path of Exile 2 Ascendancy trial can throw at you, from the game's own data.

    trial: 'chaos' -- the Trial of Chaos modifiers, each with every version (`name`, `tier` 1-5, `text`) and
    its `kind`: a 'modifier', a room 'hazard', or a 'wager'. Or 'sekhemas' -- the Trial of the Sekhemas
    afflictions, boons and pledges, each with its `category` ('Minor Afflictions', 'Major Boons',
    'Pledges'...) and `text`; a pledge also has a `cost`. search: optional; part of a name, a text, or a
    kind or category ('hazard', 'wager', 'pledges'), any case -- without it, the whole pool. Quote the
    texts, don't paraphrase. A text with {0} gets its number in the game, which the data doesn't show:
    quote it as-is and never state a number from `values`. No match returns `suggestions`. `patch` is the
    game patch the data is from; if the league's is newer, it may be stale. Offline.
    """
    items = load_items()
    if items is None:
        return {**_NO_ITEM_SNAPSHOT}
    return _trial_pool(items, trial, search)


@mcp.tool()
async def campaign_rewards(search: str | None = None) -> dict[str, Any]:
    """The permanent rewards the Path of Exile 2 campaign gives: resistances, spirit, life, a pick-one's
    choices, and weapon-set passive points.

    From 1.0 each reward is a free passive-tree node. Each match has `act` (None when it unlocks outside
    the acts), `unlocked` (the game's text), `node`, `name`, `where` (the game's own hint, e.g. 'Find
    Beira in Clearfell'), then `stat`, or `options` for a pick-one -- [{node, name, where, stat}]; the
    player gets only one, so never add them up. `weaponSetPoints` is {total, byQuestFlag}: the game data
    names where those come from only by internal quest flag (e.g. 'CrowbellSkillBookUsed'), so don't
    present a flag as a place. search: optional; words from a name, hint, unlock text or stat, any case
    ('cold resistance', 'spirit', 'act 2', 'Beira') -- without it, every reward, in campaign order. Quote
    the texts. From the game's own data; `patch` is the patch it was generated for -- if the league's is
    newer, it may be stale. Offline.
    """
    return campaign.campaign_rewards(search)


@mcp.tool()
async def game_log(sessions: int = 1, folder: str | None = None) -> dict[str, Any]:
    """What the player did in game, from the game's own log (Client.txt): the area they're in, the last
    character seen levelling up, and each recent play session's areas, level-ups, deaths and quest rewards.

    sessions: how many recent sessions, newest first (1-20; default 1, the current or last one). A session
    is one game launch, split again after 30 minutes with no log line. folder: only when the log isn't found
    -- the game's install folder, its logs folder, or Client.txt, as the player gives it; kept for next time.

    Returns {"status": "ok", "file", "coveredFrom", "coveredTo", "englishText", "current": {"area":
    {area, areaId, areaLevel, at}, "character": {name, class, level, at}}, "sessionsRead", "sessions":
    [{start, end, startedBy ("launch", "idle", "readStart"), character, class, levelFrom, levelTo,
    deaths: [{at, character, area, areaId}], areas: [{area, areaId, areaLevel, enteredAt, minutes}],
    rewards: [{at, area, text}], maps: [{area, areaId, areaLevel, seed, startedAt, endedAt, entries, minutes,
    deaths: [{at, character}]}]}]}. A map run is one map's entries (1, plus each time back in through a
    portal) until another map opens: say the player "ran" it. Nothing in the log shows a map was finished
    or cleared -- not the last entry, not a long one -- so never say it was. Times are the player's local
    time. "no-log" (`checked`, or `error`
    for a folder with no log) when it isn't found; "unreadable" (`error`) when it can't be read.

    What the log can't say: which character was picked at login (only a level-up or death names one, so
    `current.character` may be from before the latest launch -- compare its `at`), skill use, kills,
    loot, or what killed the player. Deaths, level-ups and rewards are read from English text: with
    `englishText` false they come back empty, not because none happened. League mechanics in a map
    (Ritual, Expedition) aren't logged: ask, don't infer them.
    Only the log's last 32 MB is read (`coveredFrom`). Local file only, no network.
    """
    root = store.data_dir()
    config = store.read_config(root)
    if folder:
        try:
            log = accept_log(folder)
        except ValueError as e:
            return {"status": "no-log", "error": str(e)}
        config["clientLog"] = str(log)
        store.write_config(root, config)
    else:
        saved = config.get("clientLog")
        candidates = default_candidates()
        log = find_log(saved, candidates)
        if log is None:
            return {"status": "no-log", "checked": [str(path) for path in ([Path(saved)] if saved else []) + candidates]}
    try:
        lines, _ = read_tail(log)
    except OSError as e:
        return {"status": "unreadable", "file": str(log), "error": str(e)}
    return {"status": "ok", "file": str(log), **read_log(lines, sessions=min(max(sessions, 1), 20))}


_VENDOR_MODS = ", ".join(k + (" (n)" if "{n}" in v else "") for k, v in vendor_regex.MODS.items())
_VENDOR_REGEX_DOC = f"""Build a Path of Exile 2 vendor search-box regex from what the build wants.

Pure and offline. Paste the returned `regex` into a vendor's search box (Ctrl+F); matching items light
up. It is up to three ANDed groups: hidden classes, wanted mods/classes, and a slot gate.

want: list of {{key, min_value?, any_base?}}, highest priority first. `min_value` is only for mods
  marked (n) below. `any_base: true` lets that mod light up on any base the hide list allows, not just
  the gated slots -- use it for must-haves like movement speed or +minion skill levels.
want_classes: item classes to light up on any roll (e.g. every sceptre for a minion build).
hide_classes: item classes never to light up.
avoid: mod keys that rule an item out whatever else it rolls (e.g. flask_removes_recovery).
item_level: the "Item Level" of the vendor's items (ask the player to hover one). Caps each (n) mod at
  its highest roll there; a want whose min_value can't roll at that level is left out and listed in
  `unreachable`.
slot_classes / slot_defences: the gate -- an item lights only if it is one of these classes or bases,
  or carries an any_base mod. Omit both for no gate.

Over {vendor_regex.LIMIT} characters, the lowest-priority wants are dropped; `dropped` lists them.

Mods: {_VENDOR_MODS}
Classes: {", ".join(vendor_regex.CLASSES)}
Defences: {", ".join(vendor_regex.DEFENCES)}
"""


def _vendor_tiers() -> dict[str, tuple[tuple[int, int], ...]]:
    """Each vendor-regex "{n}" mod's tiers, from the item snapshot; none -- no item-level cap -- without one."""
    items = load_items()
    if items is None:
        return {}
    return {key: top_rolls(items, family) for key, family in vendor_regex.TIER_FAMILIES.items()}


@mcp.tool(description=_VENDOR_REGEX_DOC)
async def build_vendor_regex(
    want: list[dict[str, Any]],
    want_classes: list[str] | None = None,
    hide_classes: list[str] | None = None,
    slot_classes: list[str] | None = None,
    slot_defences: list[str] | None = None,
    avoid: list[str] | None = None,
    item_level: int | None = None,
) -> dict[str, Any]:
    try:
        wants = [
            vendor_regex.Want(key=w["key"], min_value=w.get("min_value"), any_base=bool(w.get("any_base")))
            for w in want
        ]
        out = vendor_regex.build_vendor_regex(
            want=wants,
            want_classes=want_classes or (),
            hide_classes=hide_classes or (),
            slot_classes=slot_classes or (),
            slot_defences=slot_defences or (),
            avoid=avoid or (),
            item_level=item_level,
            tiers=_vendor_tiers(),
        )
    except (KeyError, TypeError) as e:
        return {"valid": False, "error": f"each want needs a 'key': {e!r}"}
    except ValueError as e:
        return {"valid": False, "error": str(e)}
    return {
        "valid": True,
        "regex": out.regex,
        "length": out.length,
        "limit": vendor_regex.LIMIT,
        "dropped": list(out.dropped),
        "unreachable": list(out.unreachable),
    }


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
