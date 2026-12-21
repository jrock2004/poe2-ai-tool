"""Unit tests for the campaign-rewards snapshot: building it from dat-export's tables and a tree snapshot,
rendering, the CLI, loading the committed snapshot, and searching it (pure, no network).

The rows below are trimmed from repoe-fork/dat-export@11785c741c46 (game 1.0.0.5.3), current/poe2/heuristics/csv:
a fixed reward, a pick-one with its two options, one unlocked outside the acts, and two weapon-set-point
quest flags. The tree nodes are as the 1_0 tree snapshot has them.
"""
import json

import httpx
import pytest

from poe2_mcp import campaign, gamedata
from poe2_mcp.campaign import build_campaign, campaign_rewards, latest_version, load_snapshot, main, render_snapshot


def _reward_row(rownum, passive, unlocked, where, parent=""):
    return {"rownum": str(rownum), "PassiveSkill1": str(passive), "string_32": unlocked, "string_56": where,
            "PassiveSkill2": str(parent)}


def _passive(rownum, passive_id, name, node):
    return {"rownum": str(rownum), "Id": passive_id, "Name": name, "PassiveSkillGraphId": str(node)}


TABLES = {
    "PassiveSkillQuestStaticRewards": [
        _reward_row(0, 10914, "Unlocked in Act 1", "Find Beira in Clearfell"),
        _reward_row(3, 10917, "Unlocked in Act 2",
                    "Find the Kabala Clan Relic in Keth or Sun Clan Relic in the Bone Pits"),
        _reward_row(4, 10918, "Unlocked in Act 2", "Find the Kabala Clan Relic in Keth", parent=10917),
        _reward_row(5, 10919, "Unlocked in Act 2", "Find the Sun Clan Relic in the Bone Pits", parent=10917),
        _reward_row(31, 10945, "Unlocked near the Ruins of Kingsmarch", "Complete Expedition Remnant encounters"),
    ],
    "PassiveSkills": [
        _passive(10914, "QuestFlagRewardPassiveCroneDropUsed", "Head of the Winter Wolf", 34570),
        _passive(10917, "QuestFlagRewardPassiveMedallion", "Clan Relics", 22820),
        _passive(10918, "QuestFlagRewardPassiveMedallionSerpentActive____", "Kabala Clan Relic", 59392),
        _passive(10919, "QuestFlagRewardPassiveMedallionHyenaActive", "Sun Clan Relic", 53229),
        _passive(10945, "QuestFlagRewardPassiveLogbookQuestRune2Used_", "Vorana's Boon", 44745),
    ],
    "QuestStaticRewards": [
        {"rownum": "7", "QuestFlag": "2690", "WeaponPassives": "0"},
        {"rownum": "8", "QuestFlag": "3738", "WeaponPassives": "2"},
        {"rownum": "54", "QuestFlag": "1543", "WeaponPassives": "1"},
    ],
    "QuestFlags": [
        {"rownum": "1543", "Id": "LogbookQuestRune1Used"},
        {"rownum": "2690", "Id": "SomeOtherFlag"},
        {"rownum": "3738", "Id": "CrowbellSkillBookUsed"},
    ],
}

TREE_NODES = {
    "34570": {"name": "Head of the Winter Wolf", "kind": "quest", "ascendancy": None,
              "stats": ["+10% to Cold Resistance"]},
    "22820": {"name": "Clan Relics", "kind": "quest", "ascendancy": None, "stats": [], "options": [
        {"node": 59392, "name": "Kabala Clan Relic", "stats": ["+1 Charm Slot", "30% increased Charm Charges gained"]},
        {"node": 53229, "name": "Sun Clan Relic", "stats": ["30% increased Charm Effect Duration", "+1 Charm Slot"]},
    ]},
    "44745": {"name": "Vorana's Boon", "kind": "quest", "ascendancy": None,
              "stats": ["+5% to all Elemental Resistances"]},
}


def built():
    return build_campaign(TABLES, TREE_NODES)


def test_a_fixed_reward_has_its_act_node_hint_and_stat():
    assert built()["rewards"][0] == {
        "act": 1, "unlocked": "Unlocked in Act 1", "node": 34570, "name": "Head of the Winter Wolf",
        "where": "Find Beira in Clearfell", "stat": "+10% to Cold Resistance"}


def test_a_pick_one_lists_its_options_each_with_its_own_hint_and_stat():
    relics = built()["rewards"][1]
    assert "stat" not in relics and relics["where"].startswith("Find the Kabala Clan Relic in Keth or")
    assert relics["options"] == [
        {"node": 59392, "name": "Kabala Clan Relic", "where": "Find the Kabala Clan Relic in Keth",
         "stat": "+1 Charm Slot\n30% increased Charm Charges gained"},
        {"node": 53229, "name": "Sun Clan Relic", "where": "Find the Sun Clan Relic in the Bone Pits",
         "stat": "30% increased Charm Effect Duration\n+1 Charm Slot"},
    ]


def test_rewards_stay_in_the_tables_order_with_options_only_under_their_reward():
    assert [r["name"] for r in built()["rewards"]] == ["Head of the Winter Wolf", "Clan Relics", "Vorana's Boon"]


def test_a_reward_unlocked_outside_the_acts_has_no_act():
    boon = built()["rewards"][2]
    assert (boon["act"], boon["unlocked"]) == (None, "Unlocked near the Ruins of Kingsmarch")


def test_weapon_set_points_are_named_by_their_quest_flag():
    assert built()["weaponSetPoints"] == [{"questFlag": "CrowbellSkillBookUsed", "points": 2},
                                          {"questFlag": "LogbookQuestRune1Used", "points": 1}]


def test_a_reward_the_tree_snapshot_lacks_raises():
    with pytest.raises(ValueError, match="Vorana's Boon"):
        build_campaign(TABLES, {k: v for k, v in TREE_NODES.items() if k != "44745"})


def test_an_option_the_tree_node_lacks_raises():
    nodes = {**TREE_NODES, "22820": {**TREE_NODES["22820"], "options": TREE_NODES["22820"]["options"][:1]}}
    with pytest.raises(ValueError, match="Sun Clan Relic|MedallionHyena"):
        build_campaign(TABLES, nodes)


def test_a_renamed_column_raises():
    rows = [{("where_text" if k == "string_56" else k): v for k, v in row.items()}
            for row in TABLES["PassiveSkillQuestStaticRewards"]]
    with pytest.raises(ValueError, match="string_56"):
        build_campaign({**TABLES, "PassiveSkillQuestStaticRewards": rows}, TREE_NODES)


def test_render_snapshot_is_valid_json_with_one_entry_per_line():
    text = render_snapshot(built(), "1_0_0", "fixture")
    snapshot = json.loads(text)
    assert (snapshot["version"], snapshot["source"]) == ("1_0_0", "fixture")
    assert {k: snapshot[k] for k in ("rewards", "weaponSetPoints")} == built()
    assert sum(line.startswith("  {") for line in text.splitlines()) == 5
    assert text.endswith("}\n")


def _csv(rows):
    header = list(rows[0])
    lines = [",".join(header)] + [",".join(json.dumps(row[k]) for k in header) for row in rows]
    return "\n".join(lines) + "\n"


def test_main_fetches_the_tables_and_writes_utf8_with_lf(tmp_path, capsys, monkeypatch):
    def handler(request):
        name = request.url.path.rsplit("/", 1)[-1].removesuffix(".csv")
        return httpx.Response(200, text=_csv(TABLES[name]))

    real = gamedata.fetch_tables
    monkeypatch.setattr(gamedata, "fetch_tables",
                        lambda commit, names: real(commit, names, httpx.MockTransport(handler)))
    monkeypatch.setattr(campaign.treedata, "load_snapshot", lambda version: {"nodes": TREE_NODES})
    out = tmp_path / "campaign_1_0_0.json"
    main(["11785c741c46", "1_0", "1.0.0", str(out)])
    raw = out.read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf") and b"\r\n" not in raw
    snapshot = json.loads(raw.decode("utf-8"))
    assert snapshot["version"] == "1_0_0" and "dat-export@11785c741c46" in snapshot["source"]
    assert snapshot["rewards"][0]["where"] == "Find Beira in Clearfell"
    assert "3 rewards, 1 pick-ones, 3 weapon-set points" in capsys.readouterr().out


def test_main_refuses_a_branch_or_a_missing_tree(tmp_path, monkeypatch):
    with pytest.raises(SystemExit):
        main(["11785c741c46", "1_0", "1.0.0"])
    monkeypatch.setattr(campaign.treedata, "load_snapshot", lambda version: None)
    with pytest.raises(SystemExit):
        main(["11785c741c46", "9_9", "1.0.0", str(tmp_path / "out.json")])


def test_latest_version_is_the_committed_snapshot():
    assert latest_version() == "1_0_0"


def test_load_snapshot_is_cached():
    assert load_snapshot("1_0_0") is load_snapshot("1_0_0")


@pytest.mark.parametrize("version", ["9_9_9", "1_0", "", "../1_0_0", "1_0_0x"])
def test_load_snapshot_returns_none_for_unknown_or_malformed_versions(version):
    assert load_snapshot(version) is None


def test_the_committed_snapshot_has_the_campaign_resistances():
    # What the gear-upgrade resistance reminder leans on (dat-export 11785c741c46, game 1.0.0.5.3).
    stats = {(r["name"], r["act"], r.get("stat")) for r in load_snapshot("1_0_0")["rewards"]}
    assert {
        ("Head of the Winter Wolf", 1, "+10% to Cold Resistance"),
        ("Sisters of Garukhan", 2, "+10% to Lightning Resistance"),
        ("The Flame Core", 3, "+10% to Fire Resistance"),
    } <= stats


# campaign_rewards: the lookup behind the campaign_rewards tool, on the committed snapshot.

def names(out: dict) -> list[str]:
    return [r["name"] for r in out["matches"]]


def test_without_a_search_every_reward_in_campaign_order():
    snapshot = load_snapshot(latest_version())
    out = campaign_rewards()
    assert out["matches"] == snapshot["rewards"] and out["total"] == len(snapshot["rewards"])
    assert out["patch"] == "1.0.0" and out["source"] == snapshot["source"]
    assert [r["act"] for r in out["matches"] if r["act"]] == sorted(r["act"] for r in out["matches"] if r["act"])


def test_weapon_set_points_come_whole_whatever_the_search():
    out = campaign_rewards("cold resistance")
    points = out["weaponSetPoints"]
    assert points["total"] == sum(w["points"] for w in points["byQuestFlag"]) > 0


def test_a_search_finds_reward_text_and_returns_a_pick_one_reward_whole():
    # Tattoo of Tasalio is a choice: the cold resistance comes with its alternative, so the player sees both.
    out = campaign_rewards("cold resistance")
    assert names(out) == ["Head of the Winter Wolf", "Tattoo of Tasalio"]
    assert [o["stat"] for o in out["matches"][1]["options"]] == ["+5 to Intelligence", "+5% to Cold Resistance"]


@pytest.mark.parametrize("search,expected", [
    ("BEIRA", ["Head of the Winter Wolf"]),            # the hint, in any case
    ("kabala clan relic", ["Clan Relics"]),            # an option's name
    ("charm charges gained +1", []),                   # options don't run into each other
    ("unlocked in act 5", ["Mysterious Vial", "Gemcrust Skull"]),
])
def test_a_search_matches_names_hints_and_text_in_any_case(search, expected):
    assert names(campaign_rewards(search)) == expected


def test_no_match_is_an_empty_list_not_an_error():
    out = campaign_rewards("mirror of kalandra")
    assert (out["total"], out["matches"]) == (0, [])


def test_no_snapshot_installed(monkeypatch):
    monkeypatch.setattr(campaign, "latest_version", lambda: None)
    out = campaign_rewards("spirit")
    assert out["valid"] is False and out["error"] == "no campaign snapshot is installed"
