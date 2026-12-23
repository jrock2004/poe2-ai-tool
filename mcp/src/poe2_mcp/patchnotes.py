"""PoE2's official patch notes, from two places GGG posts them: pathofexile2.com's community Patch Notes
(from 1.0 on) and the pathofexile.com forum (Early Access Patch Notes, forum 2212; every patch before 1.0,
and 1.0 itself). Both are read and merged; a patch posted in both comes from pathofexile2.com.

Why not a general web fetch: a fetch that summarises the page cuts a long thread (0.5.0's notes are
~900 lines) and can reword what it keeps, so a "quote" from it isn't GGG's text. This reads the thread
itself and hands back every line verbatim, with the section it sits under.

Only GGG's posts are read -- the forum's staff-only view of a thread (`/filter-account-type/staff`), so
player replies never mix in; pathofexile2.com's posts are read from the JSON its page loads
(`/internal-api/community/posts`), staff posts only, without comments. robots.txt allows the forum's
index and thread pages and pathofexile2.com's `/internal-api/` (it disallows `/api/`). Etiquette: a
descriptive User-Agent, one request a second, and caching -- the index gains a thread every few days. A
forum thread is cached for a week; a pathofexile2.com post for an hour, since GGG edits a launch post to
add later updates ("Updates for 8th December").
"""
from __future__ import annotations

import asyncio
import json
import re
import time
from datetime import datetime
from typing import Any

import httpx
from bs4 import BeautifulSoup, NavigableString, Tag

from ._cache import CacheEntry, Fetched

HOST = "https://www.pathofexile.com"
FORUM = "/forum/view-forum/2212"
FORUM_SOURCE = "pathofexile.com forum 2212"
POE2_HOST = "https://pathofexile2.com"
POSTS = "/internal-api/community/posts"
POSTS_TAG = "patch-notes"
POSTS_PER_PAGE = 40
POSTS_SOURCE = "pathofexile2.com community patch notes"
POST_PREFIX = "post/"  # a pathofexile2.com post's threadId: "post/683", its URL's last two parts
USER_AGENT = "poe2-ai-tools (patch notes; https://github.com/jrock2004/poe2-ai-tool)"
INDEX_TTL_S = 3600.0
THREAD_TTL_S = 7 * 86400.0
MAX_PAGES = 25  # 30 threads a page: well past a year of patches
# The forum lists threads in posting order, not version order: an old league's last patch can be posted
# after the next launch (0.4.0l came four days after 0.5.0). So an older version doesn't end a search;
# this many older ones in a row do.
_OLDER_RUN = 3

# A game version, its letter maybe after a dot in older titles ("0.3.1.d Patch Notes" is 0.3.1d). The
# third part may be missing ("1.0 Patch Notes" is 1.0.0). Parts are one or two digits and the version
# can't sit inside a longer dotted number, so a date (12.11.2026) isn't one; "x" is a multiplier (2.5x),
# not a patch letter.
_VERSION_RE = re.compile(r"(?<![\d.])(\d{1,2})\.(\d{1,2})(?:\.(\d{1,2}))?(?:\.?([a-wyz]))?(?!\w|\.\d)")
_HOTFIX = ("hotfix", "hotifx")  # "0.1.0 Hotifx 9" is a real title
_TITLE_SUFFIX = " - Forum - Path of Exile"
_HEADINGS = {"h1", "h2", "h3", "h4", "h5"}
_BLOCKS = {"div", "p", "ul", "ol", "table", "tr", "td", "blockquote"}
_SKIPPED = {"style", "script", "img", "input", "button"}
_CONTENTS = "Table of Contents"
_BOLD = {"strong", "b"}


def version_key(version: str) -> tuple[int, int, int, str]:
    """Sort key for a game version: "0.5.5e" -> (0, 5, 5, "e"). A letter sorts after its base version;
    "1.0" is 1.0.0."""
    m = _VERSION_RE.search(version)
    if not m:
        raise ValueError(f"not a game version: {version!r}")
    return int(m[1]), int(m[2]), int(m[3] or 0), m[4] or ""


def _version(m: re.Match[str]) -> str:
    return f"{m[1]}.{m[2]}.{m[3] or 0}{m[4] or ''}"


def thread_kind(title: str) -> dict[str, Any]:
    """{"version", "kind"} from a thread title. Pure.

    kind: "content" -- a content update's notes (x.y.z Patch Notes, or "Content Update x.y.z — ..."),
    "lettered" -- a lettered patch's notes (0.5.5b), "hotfix", or "other" (restarts, maintenance). version
    is the first x.y.z[letter] in the title ("0.3.1.d" read as "0.3.1d", "1.0a" as "1.0.0a"), or None
    ("Server Maintenance").
    """
    m = _VERSION_RE.search(title)
    version = _version(m) if m else None
    low = title.lower()
    if any(word in low for word in _HOTFIX):
        kind = "hotfix"
    elif version and ("patch notes" in low or "content update" in low):
        kind = "lettered" if m[4] else "content"
    else:
        kind = "other"
    return {"version": version, "kind": kind}


def _posted(text: str) -> str | None:
    """"May 21, 2026, 7:30:00 PM" (the forum's format, maybe after ", ") -> "2026-05-21"; None if it isn't."""
    try:
        return datetime.strptime(text.strip(" ,"), "%b %d, %Y, %I:%M:%S %p").date().isoformat()
    except ValueError:
        return None


def _thread_url(thread_id: str) -> str:
    if thread_id.startswith(POST_PREFIX):
        return f"{POE2_HOST}/community/{thread_id}"
    return f"{HOST}/forum/view-thread/{thread_id}"


def parse_index(html: str) -> dict[str, Any]:
    """One page of the patch-notes forum: {"threads": [...], "next": bool}, threads in the page's order
    (newest first). Pure. Each thread: {"title", "version", "kind", "threadId", "url", "posted"}."""
    soup = BeautifulSoup(html, "html.parser")
    threads = []
    for row in soup.select("table.viewForumTable tr"):
        link = row.select_one(".thread_title .title a")
        if link is None:
            continue
        title = " ".join(link.get_text().split())
        thread_id = link.get("href", "").rstrip("/").rsplit("/", 1)[-1]
        date = row.select_one(".postBy .post_date")
        threads.append({"title": title, **thread_kind(title), "threadId": thread_id,
                        "url": _thread_url(thread_id), "posted": _posted(date.get_text()) if date else None})
    has_next = any(a.get_text(strip=True) == "Next" for a in soup.select(".pagination a"))
    return {"threads": threads, "next": has_next}


def _clean(text: str) -> str:
    return " ".join(text.split())


def _alone(child: Tag) -> bool:
    """Whether nothing but whitespace stands between `child` and a line break or block on its right."""
    sib = child.next_sibling
    while isinstance(sib, NavigableString) and not sib.strip():
        sib = sib.next_sibling
    return sib is None or (isinstance(sib, Tag) and (sib.name == "br" or sib.name in _HEADINGS | _BLOCKS))


def _lines(node: Tag, section: str, out: list[dict[str, str]], post: dict[str, str]) -> str:
    """Walk a post's HTML into lines: a list item, a heading's section, or text between line breaks and
    blocks. Returns the section in force after `node`. The table of contents is the list under its
    heading; after it the section before it resumes.

    A line of bold text alone is a sub-heading. Under the post's title heading, or before any heading,
    it starts a section of its own (point releases mark their sections this way); under any other
    heading it nests: "Ascendancy Changes / Deadeye". `post` holds the post's "title" (its first
    heading) and the "heading" in force, and is updated as the walk goes."""
    buffer: list[str] = []
    before_contents = section

    def flush() -> None:
        text = _clean("".join(buffer))
        buffer.clear()
        if text and section != _CONTENTS:
            out.append({"section": section, "text": text})

    for child in node.children:
        if isinstance(child, NavigableString):
            if type(child) is NavigableString:  # not a comment or doctype
                buffer.append(str(child))
            continue
        if not isinstance(child, Tag) or child.name in _SKIPPED:
            continue
        if child.name == "br":
            flush()
        elif child.name in _HEADINGS:
            flush()
            heading = _clean(child.get_text())
            if heading == _CONTENTS:
                before_contents = section
            else:
                post["heading"] = heading
            section = heading
        elif child.name == "li":
            flush()
            nested = [c.extract() for c in child.find_all(["ul", "ol"], recursive=False)]
            own = _clean(child.get_text())
            if own and section != _CONTENTS:
                out.append({"section": section, "text": own})
            for sub in nested:
                section = _lines(sub, section, out, post)
        elif child.name in ("ul", "ol") and section == _CONTENTS:
            flush()
            section = before_contents
        elif child.name in _BLOCKS:
            flush()
            section = _lines(child, section, out, post)
        elif child.name in _BOLD and not "".join(buffer).strip() and _alone(child):
            sub = _clean(child.get_text()).rstrip(":")
            heading = post["heading"]
            section = sub if heading in ("", post["title"]) else f"{heading} / {sub}"
        else:  # inline: <a>, <strong>, <span> -- part of the line around it
            buffer.append(child.get_text())
    flush()
    return section


def parse_thread(html: str) -> dict[str, Any]:
    """A thread page (the staff-only view): {"title", "posted", "lines": [{"section", "text"}]}. Pure.

    Every post on the page, in order, line by line; a post's text before its first heading has section "".
    A bold line alone is a sub-heading (see `_lines`).
    The table of contents and the post's own <style> are left out. Text is GGG's, with runs of
    whitespace collapsed to one space.
    """
    soup = BeautifulSoup(html, "html.parser")
    raw_title = soup.title.get_text() if soup.title else ""
    # "<forum name> - <thread title> - Forum - Path of Exile". The forum name has been "Early Access Patch
    # Notes" and may change at 1.0, so drop whatever comes before the first " - ".
    title = _clean(raw_title).removesuffix(_TITLE_SUFFIX).split(" - ", 1)[-1]
    posts = [c for c in soup.select("table.forumPostListTable div.content")
             if c.find("div", class_="content") is None]
    lines: list[dict[str, str]] = []
    for post in posts:
        first = post.find(list(_HEADINGS))
        _lines(post, "", lines, {"title": _clean(first.get_text()) if first else "", "heading": ""})
    date = soup.select_one("table.forumPostListTable .post_date")
    return {"title": title, "posted": _posted(date.get_text()) if date else None, "lines": lines}


def _doc_text(node: dict[str, Any]) -> str:
    """All the text under a pathofexile2.com document node, in order; a hard break is a space."""
    if node.get("type") == "text":
        return node.get("text", "")
    if node.get("type") == "hardBreak":
        return " "
    return "".join(_doc_text(child) for child in node.get("content", []))


def _bold(run: dict[str, Any]) -> bool:
    return any(mark.get("type") == "bold" for mark in run.get("marks", []))


def _doc_lines(nodes: list[dict[str, Any]], section: str, out: list[dict[str, str]],
               post: dict[str, str]) -> str:
    """`_lines` for a pathofexile2.com post: its document (headings, paragraphs, lists, spoilers) into
    the same lines the forum's HTML gives. Returns the section in force after `nodes`."""
    before_contents = section
    for node in nodes:
        kind = node.get("type")
        if kind == "heading":
            heading = _clean(_doc_text(node))
            if heading == _CONTENTS:
                before_contents = section
            else:
                post["heading"] = heading
            section = heading
        elif kind == "paragraph":
            # A hard break ends a line, as <br> does on the forum.
            runs: list[list[dict[str, Any]]] = [[]]
            for child in node.get("content", []):
                if child.get("type") == "hardBreak":
                    runs.append([])
                elif child.get("type") == "text":
                    runs[-1].append(child)
            for run in runs:
                text = _clean("".join(r.get("text", "") for r in run))
                if not text or section == _CONTENTS:
                    continue
                if all(_bold(r) or not r.get("text", "").strip() for r in run):
                    sub = text.rstrip(":")
                    heading = post["heading"]
                    section = sub if heading in ("", post["title"]) else f"{heading} / {sub}"
                else:
                    out.append({"section": section, "text": text})
        elif kind == "listItem":
            children = node.get("content", [])
            own = _clean(" ".join(_doc_text(c) for c in children if c.get("type") not in _DOC_LISTS))
            if own and section != _CONTENTS:
                out.append({"section": section, "text": own})
            for child in children:
                if child.get("type") in _DOC_LISTS:
                    section = _doc_lines([child], section, out, post)
        elif kind in _DOC_LISTS and section == _CONTENTS:
            section = before_contents
        elif kind != "image":  # lists, spoilers, quotes: what's inside
            section = _doc_lines(node.get("content", []), section, out, post)
    return section


_DOC_LISTS = {"bulletList", "orderedList"}


def _post_date(text: str | None) -> str | None:
    """"2026-12-08T01:14:23+00:00" -> "2026-12-08"; None if it isn't one."""
    try:
        return datetime.fromisoformat(text).date().isoformat() if text else None
    except ValueError:
        return None


def _post_entry(post: dict[str, Any]) -> dict[str, Any]:
    title = _clean(post.get("title") or "")
    thread_id = f"{POST_PREFIX}{post['id']}"
    return {"title": title, **thread_kind(title), "threadId": thread_id, "url": _thread_url(thread_id),
            "posted": _post_date(post.get("createTime"))}


def parse_post(post: dict[str, Any]) -> dict[str, Any]:
    """One pathofexile2.com post (an item of the posts API's `data`): {"title", "posted", "lines"}, the
    same lines `parse_thread` gives for the forum. Pure."""
    entry = _post_entry(post)
    nodes = (post.get("content") or {}).get("content", [])
    first = next((n for n in nodes if n.get("type") == "heading"), None)
    lines: list[dict[str, str]] = []
    _doc_lines(nodes, "", lines, {"title": _clean(_doc_text(first)) if first else "", "heading": ""})
    return {"title": entry["title"], "posted": entry["posted"], "lines": lines}


def parse_posts(data: dict[str, Any]) -> dict[str, Any]:
    """One page of pathofexile2.com's patch-notes posts: {"threads": [...], "next": bool}, newest first,
    each like `parse_index`'s. Pure. Only staff posts count: the tag is GGG's, but a player's post
    would never be patch notes."""
    threads = [_post_entry(p) for p in data.get("data", []) if (p.get("author") or {}).get("staff")]
    pages = (data.get("meta") or {}).get("pagination") or {}
    return {"threads": threads, "next": pages.get("currentPage", 1) < pages.get("totalPages", 1)}


def merge_threads(posts: list[dict[str, Any]], forum: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Both sources' threads in one list, newest posted first. A forum thread with the same title as a
    pathofexile2.com post is left out: the post is the one GGG keeps up to date. Pure."""
    titles = {t["title"].lower() for t in posts}
    forum = [t for t in forum if t["title"].lower() not in titles]
    merged: list[dict[str, Any]] = []
    i = j = 0
    while i < len(posts) and j < len(forum):  # both are newest first; a post wins a tie
        if (posts[i]["posted"] or "") >= (forum[j]["posted"] or ""):
            merged.append(posts[i])
            i += 1
        else:
            merged.append(forum[j])
            j += 1
    return merged + posts[i:] + forum[j:]


def search_lines(lines: list[dict[str, str]], terms: list[str]) -> list[dict[str, str]]:
    """The lines containing any of `terms`, in any case, in their order. Pure."""
    wanted = [t.lower() for t in terms if t.strip()]
    return [line for line in lines if any(t in line["text"].lower() for t in wanted)]


def section_lines(lines: list[dict[str, str]], names: list[str]) -> list[dict[str, str]]:
    """The lines whose section heading contains any of `names`, in any case, in their order. Pure."""
    wanted = [n.lower() for n in names if n.strip()]
    return [line for line in lines if any(n in line["section"].lower() for n in wanted)]


def outline(lines: list[dict[str, str]]) -> list[dict[str, Any]]:
    """Each section in the order it first appears, with how many lines it has: [{"section", "lines"}].
    Pure."""
    counts: dict[str, int] = {}
    for line in lines:
        counts[line["section"]] = counts.get(line["section"], 0) + 1
    return [{"section": name, "lines": n} for name, n in counts.items()]


def _json(body: str, url: str) -> dict[str, Any]:
    try:
        data = json.loads(body)
    except ValueError:
        data = None
    if not isinstance(data, dict):
        raise RuntimeError(f"{httpx.URL(url).host} {httpx.URL(url).path} -> not the JSON expected")
    return data


class PatchNotesClient:
    def __init__(self, min_gap_s: float = 1.0, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._cache: dict[str, CacheEntry] = {}
        self._last_request = 0.0
        self._min_gap_s = min_gap_s
        self._client = httpx.AsyncClient(headers={"User-Agent": USER_AGENT}, timeout=30.0,
                                         transport=transport, follow_redirects=True)

    async def aclose(self) -> None:
        await self._client.aclose()

    async def _get(self, url: str, ttl_s: float) -> Fetched[str]:
        hit = self._cache.get(url)
        if hit and hit.expires > time.monotonic():
            return hit.fetched
        gap = self._last_request + self._min_gap_s - time.monotonic()
        if gap > 0:
            await asyncio.sleep(gap)
        self._last_request = time.monotonic()
        resp = await self._client.get(url)
        if resp.status_code != 200:
            host = httpx.URL(url).host
            raise RuntimeError(f"{host} {httpx.URL(url).raw_path.decode()} -> HTTP {resp.status_code} {resp.reason_phrase}")
        fetched = Fetched(body=resp.text, fetched_at=time.time())
        self._cache[url] = CacheEntry(expires=time.monotonic() + ttl_s, fetched=fetched)
        return fetched

    async def _index(self, page: int) -> tuple[dict[str, Any], Fetched[str]]:
        path = FORUM if page == 1 else f"{FORUM}/page/{page}"
        fetched = await self._get(HOST + path, INDEX_TTL_S)
        return parse_index(fetched.body), fetched

    async def _posts(self, page: int) -> tuple[dict[str, Any], Fetched[str]]:
        # sort=new is newest first, which paging here relies on; a blank sort promises no order.
        offset = (page - 1) * POSTS_PER_PAGE
        url = f"{POE2_HOST}{POSTS}?limit={POSTS_PER_PAGE}&offset={offset}&sort=new&tags[]={POSTS_TAG}"
        fetched = await self._get(url, INDEX_TTL_S)
        return parse_posts(_json(fetched.body, url)), fetched

    async def _source_threads(self, pages: Any, floor: tuple[int, int, int] | None) -> Fetched[list[dict[str, Any]]]:
        """One source's threads, newest posted first: its first page, or -- with `floor` -- every thread
        for that version and later, paging back until `_OLDER_RUN` older threads in a row. Stamped with
        the oldest page's fetch."""
        found: list[dict[str, Any]] = []
        oldest: Fetched[str] | None = None
        older = 0
        for page in range(1, MAX_PAGES + 1):
            index, fetched = await pages(page)
            if not index["threads"]:  # past the last thread the forum serves empty pages that offer "Next"
                break
            oldest = fetched if oldest is None or fetched.fetched_at < oldest.fetched_at else oldest
            for thread in index["threads"]:
                if floor and thread["version"] and version_key(thread["version"])[:3] < floor:
                    older += 1
                    if older == _OLDER_RUN:
                        return Fetched(body=found, fetched_at=oldest.fetched_at)
                    continue
                older = 0 if thread["version"] else older
                found.append(thread)
            if floor is None or not index["next"]:
                break
        return Fetched(body=found, fetched_at=oldest.fetched_at if oldest else time.time())

    async def threads(self, since: str | None = None) -> Fetched[dict[str, Any]]:
        """{"threads", "unavailable"}: both sources' patch-note threads merged newest posted first (see
        `merge_threads`) -- each source's first page, or with `since` every thread for version `since`
        (its lettered patches and hotfixes too) and later. If one source can't be read the other's threads
        come back, and `unavailable` lists [{"source", "error"}]; if neither can, the first error is
        raised. Stamped with the oldest page read."""
        floor = version_key(since)[:3] if since else None
        results: dict[str, Fetched[list[dict[str, Any]]]] = {}
        unavailable: list[dict[str, str]] = []
        errors: list[Exception] = []
        for source, pages in ((POSTS_SOURCE, self._posts), (FORUM_SOURCE, self._index)):
            try:
                results[source] = await self._source_threads(pages, floor)
            except (RuntimeError, ValueError, httpx.HTTPError) as e:
                unavailable.append({"source": source, "error": str(e)})
                errors.append(e)
        if not results:
            raise errors[0]
        empty: list[dict[str, Any]] = []
        posts = results.get(POSTS_SOURCE)
        forum = results.get(FORUM_SOURCE)
        merged = merge_threads(posts.body if posts else empty, forum.body if forum else empty)
        fetched_at = min(r.fetched_at for r in results.values())
        return Fetched(body={"threads": merged, "unavailable": unavailable}, fetched_at=fetched_at)

    async def _find_in(self, pages: Any, ref: str) -> str | None:
        """A thread id for a version or an exact title in one source, or None. Pages back until it's found
        or `_OLDER_RUN` older versions in a row say the index is past it."""
        wanted = _clean(ref).lower()
        exact = _VERSION_RE.fullmatch(wanted)
        is_version = exact is not None
        wanted = _version(exact) if exact else wanted
        floor = version_key(wanted) if is_version else None
        older = 0
        for page in range(1, MAX_PAGES + 1):
            index, _ = await pages(page)
            if not index["threads"]:
                break
            for thread in index["threads"]:
                if is_version:
                    if thread["version"] == wanted and thread["kind"] in ("content", "lettered"):
                        return thread["threadId"]
                elif thread["title"].lower() == wanted:
                    return thread["threadId"]
                if floor and thread["version"]:
                    older = older + 1 if version_key(thread["version"]) < floor else 0
                    if older == _OLDER_RUN:
                        return None
            if not index["next"]:
                break
        return None

    async def _find(self, ref: str) -> str:
        """A thread id for `ref`: a version ("0.5.5b" -> its Patch Notes thread), an exact title ("0.5.5
        Hotfix 3"), a forum thread id, or a pathofexile2.com post id ("post/683"). pathofexile2.com is
        asked first, as its copy wins (see `merge_threads`); if it can't be read the forum still answers.
        LookupError if neither has it."""
        if ref.isdigit() or (ref.startswith(POST_PREFIX) and ref[len(POST_PREFIX):].isdigit()):
            return ref
        error: Exception | None = None
        for pages in (self._posts, self._index):
            try:
                found = await self._find_in(pages, ref)
            except (RuntimeError, ValueError, httpx.HTTPError) as e:
                error = error or e
                continue
            if found:
                return found
        if error:
            raise LookupError(f"no patch notes thread for {ref!r} (and {error})")
        raise LookupError(f"no patch notes thread for {ref!r}")

    async def thread(self, ref: str) -> Fetched[dict[str, Any]]:
        """One thread's notes, GGG's posts only: {"title", "version", "kind", "threadId", "url", "posted",
        "lines"}. `ref` is a version, an exact thread title, or a thread or post id (see `_find`)."""
        thread_id = await self._find(ref)
        if thread_id.startswith(POST_PREFIX):
            url = f"{POE2_HOST}{POSTS}/{thread_id[len(POST_PREFIX):]}"
            fetched = await self._get(url, INDEX_TTL_S)
        else:
            fetched = await self._get(f"{HOST}/forum/view-thread/{thread_id}/filter-account-type/staff", THREAD_TTL_S)
        key = f"parsed:{thread_id}"
        hit = self._cache.get(key)
        if hit and hit.fetched.fetched_at == fetched.fetched_at:
            return hit.fetched
        if thread_id.startswith(POST_PREFIX):
            post = _json(fetched.body, url).get("data") or {}
            if not (post.get("author") or {}).get("staff"):
                raise LookupError(f"no patch notes thread for {ref!r}: post {thread_id} isn't GGG's")
            parsed = parse_post(post)
        else:
            parsed = parse_thread(fetched.body)
        body = {"title": parsed["title"], **thread_kind(parsed["title"]), "threadId": thread_id,
                "url": _thread_url(thread_id), "posted": parsed["posted"], "lines": parsed["lines"]}
        result = Fetched(body=body, fetched_at=fetched.fetched_at)
        self._cache[key] = CacheEntry(expires=float("inf"), fetched=result)
        return result
