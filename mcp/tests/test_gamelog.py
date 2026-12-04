"""Unit tests for reading the game's own log, Client.txt (pure: lines in, facts out).

The fixture under tests/gamelog/ is shaped from a real PoE2 log (0.5, English client), names and addresses
swapped out. What the real log showed, and these tests hold the parser to:
- PoE2 writes no "You have entered" line (PoE1's, which MapWatch keys on). An area is `Generating level N
  area "<id>"`, then `[SCENE] Set Source [<name>]` -- after a `(null)` or two.
- A game launch opens with `***** LOG FILE OPENING *****`, the only line without the bracketed header.
- Level-ups, deaths and quest rewards are system lines, `: ...`. Chat lines start @ # $ % & instead, and
  must never be read as game events, whatever they say.
- Skills and kills write nothing.
"""
from pathlib import Path

import pytest

from poe2_mcp.gamelog import read_log

FIXTURE = Path(__file__).parent / "gamelog" / "Client.txt"


def _lines() -> list[str]:
    return FIXTURE.read_text(encoding="utf-8").splitlines()


def _all() -> dict:
    return read_log(_lines(), sessions=10)


def _line(at: str, body: str) -> str:
    return f"{at} 1 a [INFO Client 1] {body}"


def test_the_log_covers_from_its_first_line_to_its_last():
    out = _all()
    assert (out["coveredFrom"], out["coveredTo"]) == ("2026-11-25T16:20:01", "2026-12-02T17:07:09")


def test_sessions_come_newest_first_split_at_each_launch_and_each_long_quiet_spell():
    # The second launch's opening line is missing from the fixture: six days without a line split it anyway.
    sessions = _all()["sessions"]
    assert [(s["start"], s["end"], s["startedBy"]) for s in sessions] == [
        ("2026-12-02T17:04:12", "2026-12-02T17:07:09", "launch"),
        ("2026-12-01T17:18:26", "2026-12-01T17:20:57", "idle"),
        ("2026-11-25T16:20:01", "2026-11-25T16:50:20", "launch"),
    ]
    assert _all()["sessionsRead"] == 3


def test_only_the_sessions_asked_for_are_returned():
    out = read_log(_lines())
    assert out["sessionsRead"] == 3
    assert [s["start"] for s in out["sessions"]] == ["2026-12-02T17:04:12"]


def test_a_quiet_spell_up_to_the_idle_limit_stays_one_session():
    lines = [_line("2026/11/25 10:00:00", 'Generating level 2 area "G1_2" with seed 1'),
             _line("2026/11/25 10:30:00", "[WINDOW] Lost focus"),
             _line("2026/11/25 11:00:01", "[WINDOW] Gained focus")]
    assert [s["startedBy"] for s in read_log(lines, sessions=5)["sessions"]] == ["idle", "readStart"]
    assert read_log(lines, sessions=5, idle_minutes=31)["sessionsRead"] == 1


def test_a_read_that_begins_mid_session_says_so():
    # The tool reads only the end of a big file, so its first session may have begun before what was read.
    lines = _lines()[2:]
    assert read_log(lines, sessions=10)["sessions"][-1]["startedBy"] == "readStart"


def test_each_area_has_its_id_level_name_and_minutes_less_its_loading_screen():
    oldest = _all()["sessions"][-1]
    assert oldest["areas"] == [
        {"area": "The Riverbank", "areaId": "G1_1", "areaLevel": 1, "enteredAt": "2026-11-25T16:20:20", "minutes": 9.9},
        {"area": "Clearfell Encampment", "areaId": "G1_town", "areaLevel": 15, "enteredAt": "2026-11-25T16:30:20",
         "minutes": 4.9},
        {"area": "Clearfell", "areaId": "G1_2", "areaLevel": 2, "enteredAt": "2026-11-25T16:35:20", "minutes": 14.9},
    ]


def test_the_last_area_of_a_session_runs_to_the_sessions_last_line():
    newest = _all()["sessions"][0]
    assert [(a["areaId"], a["minutes"]) for a in newest["areas"]] == [("G1_town", 0.2), ("G1_2", 2.3)]


def test_an_area_whose_name_never_came_has_none():
    lines = [_line("2026/11/25 10:00:00", 'Generating level 2 area "G1_2" with seed 1'),
             _line("2026/11/25 10:00:00", "[SCENE] Set Source [(null)]"),
             _line("2026/11/25 10:01:00", 'Generating level 15 area "G1_town" with seed 1')]
    areas = read_log(lines)["sessions"][0]["areas"]
    assert [(a["area"], a["areaId"]) for a in areas] == [(None, "G1_2"), (None, "G1_town")]


def test_a_scene_name_with_no_area_generated_before_it_is_not_an_area():
    # The login screen sets "(unknown)"; a scene can change without a new area.
    lines = [_line("2026/11/25 10:00:00", "[SCENE] Set Source [(unknown)]"),
             _line("2026/11/25 10:00:01", "[SCENE] Set Source [Somewhere]")]
    assert read_log(lines)["sessions"][0]["areas"] == []


def test_the_sessions_character_comes_from_its_level_ups():
    oldest = _all()["sessions"][-1]
    assert {k: oldest[k] for k in ("character", "class", "levelFrom", "levelTo")} == {
        "character": "ExampleWitch", "class": "Witch", "levelFrom": 1, "levelTo": 3}


def test_a_session_where_no_character_levelled_or_died_has_none():
    middle = _all()["sessions"][1]
    assert {k: middle[k] for k in ("character", "class", "levelFrom", "levelTo")} == {
        "character": None, "class": None, "levelFrom": None, "levelTo": None}


def test_a_character_seen_only_dying_has_no_class_or_levels():
    lines = [_line("2026/11/25 10:00:00", ": ExampleRanger has been slain.")]
    session = read_log(lines)["sessions"][0]
    assert {k: session[k] for k in ("character", "class", "levelFrom", "levelTo")} == {
        "character": "ExampleRanger", "class": None, "levelFrom": None, "levelTo": None}


def test_deaths_say_who_when_and_where():
    oldest = _all()["sessions"][-1]
    assert oldest["deaths"] == [
        {"at": "2026-11-25T16:44:00", "character": "ExampleWitch", "area": "Clearfell", "areaId": "G1_2"}]


def test_rewards_keep_their_text_with_the_games_link_markup_read_as_shown():
    oldest = _all()["sessions"][-1]
    assert oldest["rewards"] == [
        {"at": "2026-11-25T16:45:02", "area": "Clearfell", "text": "You have received 2 Passive Skill Points."},
        {"at": "2026-11-25T16:45:03", "area": "Clearfell", "text": "ExampleWitch has received +10% to Cold Resistance."},
        {"at": "2026-11-25T16:45:04", "area": "Clearfell", "text": "ExampleWitch has received +30 to Spirit."},
    ]


def test_chat_that_reads_like_a_game_event_is_never_one():
    # The fixture's #, @ and $ lines say "is now level 90", "has been slain" and "99 Passive Skill Points".
    oldest = _all()["sessions"][-1]
    assert oldest["levelTo"] == 3
    assert len(oldest["deaths"]) == 1
    assert all("99" not in r["text"] for r in oldest["rewards"])


def test_current_is_the_latest_area_and_the_latest_levelled_character():
    assert _all()["current"] == {
        "area": {"area": "Clearfell", "areaId": "G1_2", "areaLevel": 2, "at": "2026-12-02T17:04:45"},
        "character": {"name": "ExampleWitch", "class": "Witch", "level": 3, "at": "2026-11-25T16:41:19"},
    }


def test_current_looks_past_the_sessions_returned():
    # Only the newest session is returned, but the character was last seen two sessions back.
    assert read_log(_lines())["current"]["character"]["name"] == "ExampleWitch"


def test_an_english_client_is_recognised_by_its_system_lines():
    assert _all()["englishText"] is True


def test_system_lines_in_another_language_flag_the_english_only_reads():
    # Deaths, level-ups and rewards are matched on English text; on another client they'd come back empty.
    lines = [_line("2026/11/25 10:00:00", ": ExampleWitch (Hexe) ist jetzt Stufe 2"),
             _line("2026/11/25 10:00:01", ": ExampleWitch wurde getötet.")]
    assert read_log(lines)["englishText"] is False


def test_with_no_system_lines_the_language_is_unknown():
    lines = [_line("2026/11/25 10:00:00", 'Generating level 2 area "G1_2" with seed 1')]
    assert read_log(lines)["englishText"] is None


def test_an_empty_read_has_nothing_in_it():
    assert read_log([]) == {"coveredFrom": None, "coveredTo": None, "englishText": None,
                            "current": {"area": None, "character": None}, "sessionsRead": 0, "sessions": []}


@pytest.mark.parametrize("junk", ["", "garbage", "2026/11/25 not a time", "﻿", "2026/13/45 99:99:99 : x"])
def test_lines_that_are_not_log_lines_are_skipped(junk):
    lines = [junk, _line("2026/11/25 10:00:00", ": ExampleWitch (Witch) is now level 2")]
    assert read_log(lines)["current"]["character"]["level"] == 2


# Map runs. The fixture is a real 0.5 map, chat and addresses left out: Flotsam (area level 79) opened from
# the hideout, left twice for the hideout and re-entered through its portals. Every entry generates the
# area again with the map's own seed; a hideout or town always has seed 1. No line says a map is done, and
# the league mechanics run in it (a Ritual, an Expedition) left at most an NPC's voice line.

MAP_FIXTURE = Path(__file__).parent / "gamelog" / "Client-map.txt"


def _map_session() -> dict:
    return read_log(MAP_FIXTURE.read_text(encoding="utf-8").splitlines())["sessions"][0]


def test_a_map_reentered_through_its_portals_is_one_run():
    assert _map_session()["maps"] == [{
        "area": "Flotsam", "areaId": "MapFlotsam", "areaLevel": 79, "seed": 1539052967,
        "startedAt": "2026-12-04T11:19:32", "endedAt": "2026-12-04T11:32:42",
        "entries": 3, "minutes": 12.0, "deaths": [],
    }]


def test_the_map_is_still_listed_with_the_other_areas():
    areas = _map_session()["areas"]
    assert [a["areaId"] for a in areas].count("MapFlotsam") == 3


def _map(at: str, area_id: str, seed: int, level: int = 79) -> str:
    return _line(at, f'Generating level {level} area "{area_id}" with seed {seed}')


def _hideout(at: str) -> str:
    return _line(at, 'Generating level 65 area "HideoutBlankMountain" with seed 1')


def test_a_new_seed_is_a_new_run_even_on_the_same_map():
    lines = [_map("2026/12/04 10:00:00", "MapFlotsam", 11), _hideout("2026/12/04 10:05:00"),
             _map("2026/12/04 10:06:00", "MapFlotsam", 22), _hideout("2026/12/04 10:10:00")]
    maps = read_log(lines)["sessions"][0]["maps"]
    assert [(m["seed"], m["entries"], m["minutes"]) for m in maps] == [(11, 1, 5.0), (22, 1, 4.0)]


def test_a_run_ends_when_another_map_opens():
    lines = [_map("2026/12/04 10:00:00", "MapFlotsam", 11), _hideout("2026/12/04 10:05:00"),
             _map("2026/12/04 10:06:00", "MapCrypt", 33, 80), _hideout("2026/12/04 10:10:00"),
             _map("2026/12/04 10:11:00", "MapFlotsam", 11), _hideout("2026/12/04 10:12:00")]
    maps = read_log(lines)["sessions"][0]["maps"]
    # Back into Flotsam's seed after another map: its portals are gone in game, so it's counted as a new run.
    assert [(m["areaId"], m["entries"]) for m in maps] == [("MapFlotsam", 1), ("MapCrypt", 1), ("MapFlotsam", 1)]


def test_a_map_left_open_at_the_sessions_end_runs_to_its_last_line():
    lines = [_map("2026/12/04 10:00:00", "MapFlotsam", 11), _line("2026/12/04 10:03:00", ": 3 Items identified")]
    [run] = read_log(lines)["sessions"][0]["maps"]
    assert (run["endedAt"], run["minutes"]) == ("2026-12-04T10:03:00", 3.0)


def test_deaths_in_a_map_go_to_its_run_and_deaths_elsewhere_dont():
    lines = [_map("2026/12/04 10:00:00", "MapFlotsam", 11),
             _line("2026/12/04 10:02:00", ": ExampleLich has been slain."),
             _hideout("2026/12/04 10:02:05"),
             _line("2026/12/04 10:03:00", ": ExampleLich has been slain."),
             _map("2026/12/04 10:04:00", "MapFlotsam", 11),
             _line("2026/12/04 10:06:00", ": ExampleLich has been slain."),
             _hideout("2026/12/04 10:07:00")]
    session = read_log(lines)["sessions"][0]
    [run] = session["maps"]
    assert run["entries"] == 2
    assert run["deaths"] == [{"at": "2026-12-04T10:02:00", "character": "ExampleLich"},
                             {"at": "2026-12-04T10:06:00", "character": "ExampleLich"}]
    assert len(session["deaths"]) == 3


def test_campaign_hideout_and_trial_areas_are_not_maps():
    lines = [_line("2026/12/04 10:00:00", 'Generating level 2 area "G1_2" with seed 5'),
             _hideout("2026/12/04 10:01:00"),
             _line("2026/12/04 10:02:00", 'Generating level 65 area "Sanctum_1" with seed 9'),
             _line("2026/12/04 10:03:00", 'Generating level 15 area "G1_town" with seed 1')]
    assert read_log(lines)["sessions"][0]["maps"] == []
