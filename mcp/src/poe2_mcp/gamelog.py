"""Read the game's own log, Client.txt, into what the player did: areas, level-ups, deaths, quest rewards.
Pure -- lines in, facts out; finding and reading the file is the caller's job. No judgment either: what an
area level or a death means for the build is the skills'.

What PoE2 writes (checked against a real 0.5 log, English client):
- Each line is `YYYY/MM/DD HH:MM:SS <ms> <hash> [<LEVEL> Client <pid>] <body>`, local time. A game launch
  opens with `***** LOG FILE OPENING *****`, the one line with no bracketed header.
- An area is `Generating level <area level> area "<id>" with seed <n>`, then `[SCENE] Set Source [<name>]`
  after a `(null)` or two, then `[LOADING SCREEN] (<name>) Duration = <s> seconds`. PoE1's "You have
  entered <name>." (what MapWatch keys on) is never written. The id is the same in every language; the name
  is presumably translated.
- Level-ups, deaths and rewards are system lines, `: <text>`, in the client's language -- matched here in
  English only, so `englishText` says whether that's what the log holds. Chat lines start with @ # $ % &
  and are never read: a player can type anything there.
- Skill use, kills and loot write nothing.

A session is one game launch, split again after `idle_minutes` with no line at all (MapWatch's rule: the
player walked away).

Maps (checked against a real 0.5 map): a map's id starts "Map" (`MapFlotsam`), and every entry -- the first
and each one back through a portal -- generates it again with the map's own seed; a hideout or town always
has seed 1. So a run is a map's entries with one id and seed, until another map opens. No line says a map is
finished, and league mechanics run in it (Ritual, Expedition) write at most an NPC's voice line, so neither
is read.
"""
from __future__ import annotations

import re
from collections.abc import Iterable
from datetime import datetime
from typing import Any

IDLE_MINUTES = 30

_LINE = re.compile(r"(\d{4}/\d\d/\d\d \d\d:\d\d:\d\d) (?:\d+ \S+ \[[^\]]*\] )?(.*)")
_OPENING = "***** LOG FILE OPENING *****"
_AREA = re.compile(r'Generating level (\d+) area "([^"]+)"(?: with seed (\d+))?')
_MAP_PREFIX = "Map"
_SCENE = re.compile(r"\[SCENE\] Set Source \[(.*)\]$")
_LOADING = re.compile(r"\[LOADING SCREEN\] \(.*\) Duration = ([\d.]+) seconds")
_LEVEL = re.compile(r": (\S+) \(([^)]+)\) is now level (\d+)$")
_SLAIN = re.compile(r": (\S+) has been slain\.$")
_REWARD = re.compile(r": ((?:You have|\S+ has) received .+)$")
# English system lines that aren't events, so a log with no event yet can still show it's English.
_OTHER_ENGLISH = re.compile(r": (AFK mode is now (ON|OFF)|You have joined |Trade (accepted|cancelled)\.|\d+ Items? identified)")
_LINK = re.compile(r"\[(?:[^\]|]*\|)?([^\]]*)\]")  # the game's [Link|Shown] markup -> Shown
_NO_SCENE = {"(null)", "(unknown)"}


def read_log(lines: Iterable[str], *, sessions: int = 1, idle_minutes: int = IDLE_MINUTES) -> dict[str, Any]:
    """What the log's lines show, in order. Lines that aren't log lines are skipped.

    Returns {"coveredFrom", "coveredTo" (the first and last line's time), "englishText" (True when its
    system lines are English, False when they're in another language -- deaths, level-ups and rewards then
    come back empty -- None with none to tell by), "current": {"area": {area, areaId, areaLevel, at} or None,
    "character": {name, class, level, at} or None (the last to level up, from the whole read)},
    "sessionsRead", "sessions": the last `sessions`, newest first}.

    A session is {"start", "end", "startedBy" ("launch", "idle" after a quiet spell, or "readStart" when the
    read began inside it), "character" (the last seen levelling or dying), "class", "levelFrom", "levelTo"
    (from that character's level-ups; None without any), "deaths": [{at, character, area, areaId}],
    "areas": [{area, areaId, areaLevel, enteredAt, minutes (to the next area or the session's end, less the
    loading screen)}], "rewards": [{at, area, text}], "maps": [{area, areaId, areaLevel, seed, startedAt,
    endedAt (when its last entry was left), entries (1, plus each time back in through a portal), minutes
    (inside it, less loading screens), deaths: [{at, character}]}]}. Times are local, "YYYY-MM-DDTHH:MM:SS".
    """
    found: list[_Session] = []
    session: _Session | None = None
    last_at: datetime | None = None
    first_at: datetime | None = None
    english: bool | None = None
    current_area: dict[str, Any] | None = None
    current_character: dict[str, Any] | None = None

    for raw in lines:
        parsed = _parse(raw)
        if parsed is None:
            continue
        at, body = parsed
        first_at = first_at or at
        if body == _OPENING:
            session = _Session(at, "launch")
            found.append(session)
        elif session is None or (last_at is not None and (at - last_at).total_seconds() > idle_minutes * 60):
            session = _Session(at, "readStart" if session is None else "idle")
            found.append(session)
        session.end = at
        last_at = at

        if body.startswith(": "):
            event = session.system(at, body)
            if event is not None or _OTHER_ENGLISH.match(body):
                english = True
            elif english is None:
                english = False
            if event is not None and "level" in event:
                current_character = event
            continue
        area = _AREA.match(body)
        if area:
            seed = int(area.group(3)) if area.group(3) else None
            current_area = session.enter(at, int(area.group(1)), area.group(2), seed)
            continue
        scene = _SCENE.match(body)
        if scene and scene.group(1) not in _NO_SCENE:
            session.name(scene.group(1))
            continue
        loading = _LOADING.match(body)
        if loading:
            session.loaded(float(loading.group(1)))

    return {
        "coveredFrom": _iso(first_at), "coveredTo": _iso(last_at), "englishText": english,
        "current": {"area": current_area and {"area": current_area["area"], "areaId": current_area["areaId"],
                                              "areaLevel": current_area["areaLevel"], "at": _iso(current_area["at"])},
                    "character": current_character and {**current_character, "at": _iso(current_character["at"])}},
        "sessionsRead": len(found),
        "sessions": [s.summary() for s in reversed(found[-sessions:])] if sessions > 0 else [],
    }


def _parse(raw: str) -> tuple[datetime, str] | None:
    match = _LINE.fullmatch(raw.lstrip("\ufeff").rstrip("\r\n"))
    if not match:
        return None
    try:
        at = datetime.strptime(match.group(1), "%Y/%m/%d %H:%M:%S")
    except ValueError:
        return None
    return at, match.group(2).rstrip()


def _iso(at: datetime | None) -> str | None:
    return at.isoformat() if at else None


class _Session:
    def __init__(self, start: datetime, started_by: str) -> None:
        self.start = start
        self.end = start
        self.started_by = started_by
        self.areas: list[dict[str, Any]] = []
        self.levels: list[dict[str, Any]] = []
        self.deaths: list[dict[str, Any]] = []
        self.death_areas: list[int] = []  # the index in areas each death happened in, -1 before any
        self.rewards: list[dict[str, Any]] = []
        self.last_seen: str | None = None

    def enter(self, at: datetime, level: int, area_id: str, seed: int | None = None) -> dict[str, Any]:
        area = {"area": None, "areaId": area_id, "areaLevel": level, "seed": seed, "at": at, "loading": 0.0,
                "named": False, "loaded": False}
        self.areas.append(area)
        return area

    def name(self, name: str) -> None:
        if self.areas and not self.areas[-1]["named"]:
            self.areas[-1].update(area=name, named=True)

    def loaded(self, seconds: float) -> None:
        if self.areas and not self.areas[-1]["loaded"]:
            self.areas[-1].update(loading=seconds, loaded=True)

    def system(self, at: datetime, body: str) -> dict[str, Any] | None:
        """Read one system line; the event it was, or None if it's no event read here."""
        where = self.areas[-1] if self.areas else {"area": None, "areaId": None}
        level = _LEVEL.match(body)
        if level:
            event = {"name": level.group(1), "class": level.group(2), "level": int(level.group(3)), "at": at}
            self.levels.append(event)
            self.last_seen = event["name"]
            return event
        slain = _SLAIN.match(body)
        if slain:
            event = {"at": at, "character": slain.group(1), "area": where["area"], "areaId": where["areaId"]}
            self.deaths.append(event)
            self.death_areas.append(len(self.areas) - 1)
            self.last_seen = event["character"]
            return event
        reward = _REWARD.match(body)
        if reward:
            event = {"at": at, "area": where["area"], "text": _LINK.sub(r"\1", reward.group(1))}
            self.rewards.append(event)
            return event
        return None

    def summary(self) -> dict[str, Any]:
        mine = [level for level in self.levels if level["name"] == self.last_seen]
        areas = []
        runs: list[dict[str, Any]] = []
        for i, area in enumerate(self.areas):
            until = self.areas[i + 1]["at"] if i + 1 < len(self.areas) else self.end
            seconds = max(0.0, (until - area["at"]).total_seconds() - area["loading"])
            areas.append({"area": area["area"], "areaId": area["areaId"], "areaLevel": area["areaLevel"],
                          "enteredAt": _iso(area["at"]), "minutes": round(seconds / 60, 1)})
            if area["areaId"].startswith(_MAP_PREFIX):
                run = runs[-1] if runs else None
                if run is None or (run["areaId"], run["seed"]) != (area["areaId"], area["seed"]):
                    run = {"area": area["area"], "areaId": area["areaId"], "areaLevel": area["areaLevel"],
                           "seed": area["seed"], "startedAt": area["at"], "entries": 0, "seconds": 0.0,
                           "indexes": []}
                    runs.append(run)
                run["area"] = run["area"] or area["area"]
                run["entries"] += 1
                run["seconds"] += seconds
                run["endedAt"] = until
                run["indexes"].append(i)
        return {
            "start": _iso(self.start), "end": _iso(self.end), "startedBy": self.started_by,
            "character": self.last_seen, "class": mine[-1]["class"] if mine else None,
            "levelFrom": mine[0]["level"] - 1 if mine else None, "levelTo": mine[-1]["level"] if mine else None,
            "deaths": [{**d, "at": _iso(d["at"])} for d in self.deaths],
            "areas": areas,
            "rewards": [{**r, "at": _iso(r["at"])} for r in self.rewards],
            "maps": [self._run(run) for run in runs],
        }

    def _run(self, run: dict[str, Any]) -> dict[str, Any]:
        deaths = [{"at": _iso(death["at"]), "character": death["character"]}
                  for death, where in zip(self.deaths, self.death_areas) if where in run["indexes"]]
        return {"area": run["area"], "areaId": run["areaId"], "areaLevel": run["areaLevel"], "seed": run["seed"],
                "startedAt": _iso(run["startedAt"]), "endedAt": _iso(run["endedAt"]), "entries": run["entries"],
                "minutes": round(run["seconds"] / 60, 1), "deaths": deaths}
