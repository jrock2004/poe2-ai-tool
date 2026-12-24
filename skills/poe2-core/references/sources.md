# Sources

Where to look things up, per topic. This file is the **only** place source rules live — skills and
`CONTRIBUTING.md` point here instead of restating them.

General web results for PoE2 are mostly stale or SEO filler: guide sites lag a patch or more, and
PoE1 pages mix in under the same names. So:

- **Tools before the web.** If an MCP tool or `get_knowledge` covers it, use that.
- **Search only the listed domains.** When you do search, pass the topic's domains below as
  `allowed_domains`. If they don't have it, say "not researched" — don't widen the search to fill
  the gap.
- **Fetch only what's listed, or what the player gave you.** A guide link the player pasted is fine
  (through `fetch_guide`); a page a search surfaced from an unlisted site is not.
- **Name the source** in the answer, so the player can check it.
- **Look it up; don't hand it over.** If a source below answers a game fact (what a gem costs or
  reserves, what a mod does), look it up before you advise. Never ask the player to check it in game,
  and never build advice on a mechanic you haven't checked.
- **Silence isn't a "no."** Patch notes are a changelog, not a rulebook, and the knowledge files are
  built from them — a rule that never changed isn't in either. Never answer "can I…" or "does X work"
  from what they leave out, or from a rule they state only for something else (a Trial of Chaos rule
  says nothing about the Sekhemas). Look the rule up ("Game rules and mechanics" below — the latest
  notes are one patch of many); if no source here has it, say "not researched".

## By topic

| Topic | Primary | Fallback | Notes |
|---|---|---|---|
| Patch / hotfix notes | `patch_notes` — GGG's posts, line by line and verbatim, from two places merged: pathofexile2.com's community Patch Notes (1.0 on; threadId `post/<n>`) and pathofexile.com forum 2212, "Early Access Patch Notes" (every patch before 1.0). If it gives `error`, the pages themselves in the browser (`pathofexile2.com/community/patch-notes`, `pathofexile.com/forum/view-forum/2212`); if it gives `unavailable`, say which source was missing — from 1.0 on, the forum has only a pointer to the new site | poe2db.tw patch-notes page | Quote its lines exactly; don't use a fetch that summarises the page (it cuts long threads and rewords). Not `pathofexile.com/forum/view-forum/patch-notes`: that one is PoE1's (3.x). Take the launch patch, not a later hotfix, as the league's patch. GGG edits a launch post to add later changes, under an "Updated Patch Notes" heading; those lines are part of that patch. |
| Prices — currency, uniques | `get_currency_prices` (poe2scout + GGG's Currency Exchange), `price_unique`, `value_currency` (poe2scout) | — | Never from the web. For currency, the exchange's range leads (`confidence.md`). |
| Prices — rares | `find_stat_filters` → `build_trade_filter` → `search_trade` (trade2) | — | poe2scout has no rares. Never from the web. |
| Market direction | `market_movers` (poe2scout) | — | Judge in divine (`changePctVsDivine`). |
| Passive tree | `parse_pob_code` / `summarize_tree` | github.com — PathOfBuildingCommunity/PathOfBuilding-PoE2 (`dev`) | Snapshot is generated; see `CONTRIBUTING.md`. |
| Mods, tiers, item bases — gear, waystones, tablets | `mod_tiers` — the item snapshot, generated from github.com — repoe-fork/poe2 at a pinned commit (`CONTRIBUTING.md` step 9) | poe2db.tw — the item class page | Game data first; its `patch` says how current it is. poe2db's tier data is embedded in the page HTML. The data is GGG's. |
| Currency effects (currency, omens, essences, runes) | `item_text` — the item snapshot's game text for what PoE2's Currency Exchange trades, generated from github.com — repoe-fork/poe2 and repoe-fork/dat-export at pinned commits (`CONTRIBUTING.md` step 9) | poe2db.tw — `Stackable_Currency` | Quote, don't paraphrase. No odds or "1 in N". `adds` gives what an essence, alloy, rune, soul core or idol adds on each kind of item; a rune's `bonded` effect is Shaman-only (Wisdom of the Maji). The game files still carry PoE1 currency, so if `item_text` doesn't have an item, check poe2db before naming it — it may not be in PoE2, or be newer than the snapshot's `patch`. The data is GGG's. |
| Skill and support gems (what a skill does, its cost or Spirit reservation, duration, limit, tags) | poe2db.tw — the gem's page (`/us/<Gem_Name>`, e.g. `/us/Raise_Zombie`) | github.com — repoe-fork/poe2, `data/skill_gems.json` | Spirit is reserved only by persistent skills (their gem says "Reservation"); a gem with a mana cost and a duration, such as Raise Zombie, reserves none. The page's version history says what changed and when. The data is GGG's. |
| Item rules (affix limits, corruption) | `get_knowledge('crafting')` | github.com — repoe-fork/dat-export (`develop`), `current/poe2/heuristics/csv`: `Rarity`, `ClientStrings` | Game data, not guides. Name the commit you read. Which currencies take corrupted items: search `item_text` for "corrupted" — each one's text or `use` says so. |
| Trial of Chaos modifiers | `trial_pool('chaos')` — the item snapshot, generated from github.com — repoe-fork/dat-export at a pinned commit (`CONTRIBUTING.md` step 9) | poe2db.tw — `Ultimatum` (Modifiers list) | Quote the texts. The snapshot follows the game's files, so changes the patch notes leave out come with it. How to choose: `get_knowledge('trials')`. |
| Trial of the Sekhemas (afflictions, boons, pledges) | `trial_pool('sekhemas')` — the item snapshot, as above | poe2db.tw | Quote the texts; one with `{0}` gets its number in game, so don't state one. How to choose: `get_knowledge('trials')`. |
| Campaign permanent rewards (resistances, spirit, weapon-set points) | `campaign_rewards` — the campaign snapshot, generated from github.com — repoe-fork/dat-export (`develop`), `PassiveSkillQuestStaticRewards` and `QuestStaticRewards` at a pinned commit, with stat text from the tree snapshot (`CONTRIBUTING.md` step 10) | github.com — PathOfBuildingCommunity/PathOfBuilding-PoE2 (`dev`), the reward nodes in `src/TreeData/<version>/tree.lua` | Quote the texts. A reward with `options` is a pick-one: the player got only one of them. Weapon-set points are named only by internal quest flag: never present one as a place. Its `patch` is the game patch the data is from. |
| Farming — what a mechanic drops | `get_knowledge('farming')` | poe2scout categories (via the tools) | No yields, drop rates, or "X per hour" from anywhere. |
| Stash-tab layouts (which item is in which slot) | `get_stash_layout` | github.com — repoe-fork/dat-export (`develop`), `current/poe2/heuristics/csv` | Snapshot is generated; see `CONTRIBUTING.md`. Column names there are guesses — trust `_COLUMNS` in `stashlayout.py`, not the headers. No license; the data is GGG's. |
| Game rules and mechanics not covered above ("can I…", "does X work with Y", how something behaves) | The knowledge file for its topic (`get_knowledge`), then the whole patch-note history: `patch_notes(since="0.1.0", kinds=["content", "lettered"], search=[<every word the notes might use>])` — every content and lettered patch since Early Access launched. Notes often name the effect, not the item ("The Corruption outcome…" never says "Vaal Orb"), so search the item's name *and* its effect, by word stem — search matches inside words, so "corrupt" also finds "Corruption" and "Corrupted" | poe2db.tw — the mechanic's page | The newest line on a rule is the one in force; quote it with its patch, and the older ones only to show how it changed. A rule set at launch and never changed has no line anywhere — that's silence, not a "no". A cold history search takes a minute or so; say you're checking the patch history. |
| Game / PoB UI steps | `references/how-to.md` | *not set* | |
| Build guides | the player's link or PoB code, via `fetch_guide` | — | Follow its `route`. See "Build creators" for whose guides to trust. To help pick one (`poe2-build-picker`): a matching creator's build list. |
| Build popularity (what people play) | the player, on `poe.ninja/poe2/builds` — give them the link | — | Never read it ourselves; see "Avoid". |

Domains for `allowed_domains`: `pathofexile.com`, `pathofexile2.com`, `poe2db.tw`, `github.com`, `poe-vault.com`.

## Avoid

| Site | Why | Enforced by |
|---|---|---|
| maxroll.gg | License prohibits automated/AI use. Ask the player to paste the PoB code or text. | `guides.PROHIBITED_HOSTS` |
| solvedexile.com | Its robots.txt refuses AI agents by name, Claude's included (checked 2026-12-23). Never open, fetch, or search it: the player opens the build and pastes its code (`how-to.md` → "Copy a build from Solved Exile"). | `guides.PROHIBITED_HOSTS` |
| poe2wiki.net | Bot challenge. Don't solve it. | `fetch_guide` block detection only |
| game8.co | Blocks AI crawlers. | robots check only |
| Currency-seller "guide" sites | SEO content, not references. | nothing — judgment |
| mobalytics.gg, for game facts | Editorial guides lag patches: a corruption rule taken from one was contradicted by game data. A guide link the player pastes is fine, through `fetch_guide`; if Mobalytics blocks the fetch, follow its `route`. | nothing — judgment |
| PoE1 references (poewiki.net, poedb.tw) | Different game; same item and skill names. Not poe2db.tw. | nothing — judgment |
| poe.ninja builds and character pages | Its API docs (poe.ninja/docs/api, checked 2026-10-07) say the builds, character and Path of Building data are internal and "not available for third-party use". Give the player the link; for a character they like, they copy its PoB code. Its economy endpoints are separate and public. | nothing — judgment |

## Build creators

Creators whose guides we trust, chosen by the maintainer and shipped with the plugin. To use it:

- **Match the guide to a creator**, strongest first. The guide's own URL doesn't name the creator
  (Mobalytics guides are `/poe-2/builds/<slug>`), so never match on it.
  1. **Author link** — the guide page links its author's profile, and that link is a listed
     "Build list" URL (Mobalytics: "By <name>" → `/poe-2/profile/<name>/builds`). Confirmed; nothing
     else to open.
  2. **Build list** — no author link, but the author shown on the page is a listed creator: confirm
     the guide's URL is on their build list.
  3. **Author name** — only if the build list can't be read (e.g. poe-vault, where the byline is plain
     text and there's no per-author list). On poe-vault a creator counts whether they're the author or
     listed under "Co-Authored" — GhazzyTV is co-author on every guide below.

  No match → the creator is unknown, not untrusted: judge the guide only by what it contains and how
  current its patch is.
- **Trust covers "Good for" only.** A minion creator's bow guide is an unknown.
- **Check the stamp.** If the live patch is newer than "Last verified", say the creator's track record
  is from an older patch.
- Never call a creator untrusted unless they're listed as such here.

| Creator | Good for | Build list | Last verified (league / patch) | Notes |
|---|---|---|---|---|
| GhazzyTV | Minion builds, for every class that has them | poe-vault.com, no per-author page: see "GhazzyTV and Lollash guides" below; YouTube @GhazzyTV | Conquerors of Wraeclast / 1.0 | Updates guides every patch. Endgame variants are separate guides. |
| Lollash | Minion builds, for every class that has them | The same list: "GhazzyTV and Lollash guides" below | Conquerors of Wraeclast / 1.0 | Writes GhazzyTV's guides (Ghazzy co-authors them). Endgame variants are separate guides. |
| Fubgun | Bow builds | mobalytics.gg/poe-2/profile/fubgun/builds; YouTube @Fubgun | Runes of Aldur / 0.5.5 | Updates guides every patch. Endgame variants are separate guides. |
| deadrabb1t | Plant builds; Energy Drain + Contagion builds | mobalytics.gg/poe-2/profile/deadrabb1t/builds; YouTube @DEADR4BB1T | Runes of Aldur / 0.5.5 | Updates guides every patch. Endgame variant is usually in the same guide. Some guides are twink builds. |
| misoxshiru | Monk builds | mobalytics.gg/poe-2/profile/misoxshiru/builds; YouTube @MisoxShiru | Runes of Aldur / 0.5.5 | |

### GhazzyTV and Lollash guides

On poe-vault.com, which has no per-author page; checked 2026-12-24 (patch 1.0.1; the Duelist and Shadow pages have no
minion guide yet). The patch is the one each
guide's class page shows. Refresh each patch: `CONTRIBUTING.md` → "Creator guide lists".

| Class | Guide | Patch | poe-vault.com path |
|---|---|---|---|
| Witch | Minion Witch Leveling Build | 1.0 | `/poe2/witch/infernalist/minion-leveling-build` |
| Witch | Spectre Infernalist Endgame Build | 1.0 | `/poe2/witch/infernalist/spectre-build-guide` |
| Druid | Spectre Shaman Leveling Build | 1.0 | `/poe2/druid/shaman/spectre-leveling-build` |
| Druid | Raging Spectre Shaman Endgame Build | 0.5 | `/poe2/druid/shaman/raging-spectre-build-guide` |
| Huntress | Spiritwalker Companion Leveling Build | 1.0 | `/poe2/huntress/spirit-walker/companion-leveling-build` |
| Huntress | Tame Boss Beast Companion Spiritwalker Endgame Build | 0.5 | `/poe2/huntress/spirit-walker/tamed-boss-beast-build-guide` |
| Monk | Minion Acolyte of Chayula Leveling Build (not linked from the class page; the guide shows the patch) | 1.0 | `/poe2/monk/acolyte-of-chayula/chaos-minion-leveling-build` |
| Monk | Infernal Legion Tamed Beast Acolyte of Chayula Endgame Build | 0.5 | `/poe2/monk/acolyte-of-chayula/infernal-legion-tamed-beast-build-guide` |
| Monk | Raging Reavers Acolyte of Chayula Endgame Build | 1.0 | `/poe2/monk/acolyte-of-chayula/breach-minions-build-guide` |
| Mercenary | Gemling Legionnaire Unearth Endgame Build | 1.0 | `/poe2/mercenary/gemling-legionnaire/unearth-minions-build-guide` |
