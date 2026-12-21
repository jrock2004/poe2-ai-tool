"""The campaign's permanent rewards (resistances, spirit, life, a pick-one's choices, weapon-set points), from
a committed snapshot generated from the game's own data -- never hand-edited.

From 1.0 a campaign reward is a free passive node. dat-export's `PassiveSkillQuestStaticRewards` lists each:
its passive (`PassiveSkills`, which gives its tree node id and name), when it unlocks ("Unlocked in Act 1"),
and the game's hint for where to get it ("Find Beira in Clearfell"); a pick-one's options are rows that
point at it. The game data has stat ids, not text, so each reward's text comes from the committed tree
snapshot by node id. Weapon-set points are no passive: `QuestStaticRewards` gives them by quest flag
(`QuestFlags`), whose internal id is all the data says about where they come from.

Regenerate per patch, from a dat-export commit and the tree snapshot for that patch:

    python -m poe2_mcp.campaign <dat-export-commit> <tree-version> <patch> src/poe2_mcp/data/campaign_<patch>.json

The command fetches the tables (build time only); `campaign_rewards`, behind the tool of that name, reads
only the committed JSON.
"""
from __future__ import annotations

import functools
import json
import re
import sys
from collections.abc import Mapping, Sequence
from importlib import resources
from typing import Any

from . import gamedata, treedata

_SNAPSHOT_PREFIX = "campaign_"
_VERSION_RE = re.compile(r"\d+_\d+_\d+")
_ACT_RE = re.compile(r"\bAct (\d+)\b")
TABLE_NAMES = ("PassiveSkillQuestStaticRewards", "PassiveSkills", "QuestStaticRewards", "QuestFlags")
# dat-export's column headers are guesses and can change between runs: a renamed one is fixed here.
_COLUMNS = {"passive": "PassiveSkill1", "unlocked": "string_32", "where": "string_56", "parent": "PassiveSkill2"}


def build_campaign(tables: Mapping[str, Sequence[Mapping[str, str]]],
                   tree_nodes: Mapping[str, Mapping[str, Any]]) -> dict[str, Any]:
    """The snapshot's content from dat-export's tables (as `gamedata.fetch_tables` gives them) and a tree
    snapshot's `nodes`. Pure.

    Returns {"rewards", "weaponSetPoints"}. Each reward, in the table's (campaign) order: {"act" (an int,
    or None when it unlocks outside the acts), "unlocked" (the game's text), "node", "name", "where" (the
    game's hint), then "stat" or "options" (a pick-one: [{node, name, where, stat}])}. A text keeps its line
    breaks. weaponSetPoints: [{"questFlag", "points"}] in table order.

    A reward or option the tree snapshot doesn't have as a campaign-reward node, a missing column, or a
    row reference the table doesn't have, raises ValueError -- the data changed shape or the two are from
    different patches.
    """
    rows = tables["PassiveSkillQuestStaticRewards"]
    if rows:
        missing = sorted(set(_COLUMNS.values()) - set(rows[0]))
        if missing:
            raise ValueError(f"PassiveSkillQuestStaticRewards has no column(s) {', '.join(missing)}")
    passives = {row["rownum"]: row for row in tables["PassiveSkills"]}

    def passive(rownum: str) -> Mapping[str, str]:
        return gamedata._table_ref(passives, "PassiveSkills", rownum, "PassiveSkillQuestStaticRewards")

    options: dict[str, list[Mapping[str, str]]] = {}
    for row in rows:
        if row[_COLUMNS["parent"]]:
            options.setdefault(row[_COLUMNS["parent"]], []).append(row)

    rewards = []
    for row in rows:
        if row[_COLUMNS["parent"]]:
            continue
        skill = passive(row[_COLUMNS["passive"]])
        node = _quest_node(tree_nodes, skill)
        unlocked = gamedata._table_text(row[_COLUMNS["unlocked"]])
        act = _ACT_RE.search(unlocked)
        reward: dict[str, Any] = {
            "act": int(act.group(1)) if act else None, "unlocked": unlocked,
            "node": int(skill["PassiveSkillGraphId"]), "name": skill["Name"],
            "where": gamedata._table_text(row[_COLUMNS["where"]]),
        }
        choices = options.pop(row[_COLUMNS["passive"]], [])
        if choices:
            by_node = {option["node"]: option for option in node.get("options") or []}
            reward["options"] = []
            for choice in choices:
                option_skill = passive(choice[_COLUMNS["passive"]])
                option = by_node.get(int(option_skill["PassiveSkillGraphId"] or 0))
                if option is None:
                    raise ValueError(f"{skill['Name']}'s option {option_skill['Id']} isn't one of its tree "
                                     "node's options")
                reward["options"].append({"node": option["node"], "name": option_skill["Name"],
                                          "where": gamedata._table_text(choice[_COLUMNS["where"]]),
                                          "stat": "\n".join(option["stats"])})
        else:
            reward["stat"] = "\n".join(node["stats"])
        rewards.append(reward)
    if options:
        raise ValueError(f"PassiveSkillQuestStaticRewards options point at no reward: rows {sorted(options)}")

    flags = {row["rownum"]: row for row in tables["QuestFlags"]}
    weapon_sets = [
        {"questFlag": gamedata._table_ref(flags, "QuestFlags", row["QuestFlag"], "QuestStaticRewards")["Id"],
         "points": int(row["WeaponPassives"])}
        for row in tables["QuestStaticRewards"] if row["WeaponPassives"] not in ("", "0")
    ]
    return {"rewards": rewards, "weaponSetPoints": weapon_sets}


def _quest_node(tree_nodes: Mapping[str, Mapping[str, Any]], skill: Mapping[str, str]) -> Mapping[str, Any]:
    node = tree_nodes.get(skill["PassiveSkillGraphId"])
    if node is None or node.get("kind") != "quest":
        raise ValueError(f"{skill['Name']} ({skill['Id']}, node {skill['PassiveSkillGraphId'] or 'none'}) isn't "
                         "a campaign-reward node in the tree snapshot")
    return node


@functools.lru_cache(maxsize=None)
def load_snapshot(version: str) -> dict[str, Any] | None:
    """The committed snapshot for a version like '1_0_0', or None if none (or the version is malformed)."""
    if not version or not _VERSION_RE.fullmatch(version):
        return None
    path = _data_dir().joinpath(f"{_SNAPSHOT_PREFIX}{version}.json")  # one argument: 3.10-safe
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def latest_version() -> str | None:
    """The newest committed snapshot's version, e.g. '1_0_0', or None if there are none."""
    versions = [
        name[len(_SNAPSHOT_PREFIX):-len(".json")]
        for name in (p.name for p in _data_dir().iterdir())
        if name.startswith(_SNAPSHOT_PREFIX) and name.endswith(".json")
    ]
    versions = [v for v in versions if _VERSION_RE.fullmatch(v)]
    return max(versions, key=lambda v: tuple(int(n) for n in v.split("_")), default=None)


def campaign_rewards(search: str | None = None) -> dict[str, Any]:
    """The newest snapshot's rewards: {"patch" ('1.0.0'), "source", "total", "matches", "weaponSetPoints"},
    rewards in campaign order.

    Without `search`, every reward. With it, those whose name, hint, unlock text, stat, or any option's
    name, hint or stat contains it -- in any case, with line breaks read as spaces. A match is the whole
    reward, so a pick-one keeps all its options. weaponSetPoints is {"total", "byQuestFlag"} whatever the
    search: the game data says where they come from only by internal quest flag. No snapshot returns
    {"valid": False, "error", "note"}, like stash_layout.
    """
    version = latest_version()
    snapshot = load_snapshot(version) if version else None
    if snapshot is None:
        return {"valid": False, "error": "no campaign snapshot is installed",
                "note": "Regenerate one with `python -m poe2_mcp.campaign` (see CONTRIBUTING.md)."}
    needle = _flat(search or "")
    matches = [reward for reward in snapshot["rewards"]
               if not needle or any(needle in _flat(text) for text in _searched(reward))]
    weapon_sets = snapshot["weaponSetPoints"]
    return {"patch": version.replace("_", "."), "source": snapshot["source"], "total": len(matches),
            "matches": matches,
            "weaponSetPoints": {"total": sum(w["points"] for w in weapon_sets), "byQuestFlag": weapon_sets}}


def _searched(reward: Mapping[str, Any]) -> list[str]:
    texts = [reward["name"], reward["where"], reward["unlocked"], reward.get("stat", "")]
    for option in reward.get("options", ()):
        texts += [option["name"], option["where"], option["stat"]]
    return texts


def _flat(text: str) -> str:
    """Lowercase, with each run of whitespace -- line breaks included -- as one space. Pure."""
    return " ".join(text.lower().split())


def _data_dir():
    return resources.files("poe2_mcp").joinpath("data")


def render_snapshot(campaign: Mapping[str, Any], version: str, source: str) -> str:
    """The snapshot JSON text: version, source, then the rewards and weapon-set points one per line (so a
    per-patch regeneration reads as a small diff). Pure; ends with a newline.
    """
    def lines(entries: Sequence[Mapping[str, Any]]) -> str:
        return ",\n".join(f"  {json.dumps(entry, ensure_ascii=False)}" for entry in entries)

    return (
        "{\n"
        f'"version": {json.dumps(version)},\n'
        f'"source": {json.dumps(source)},\n'
        '"rewards": [\n' + lines(campaign["rewards"]) + "\n],\n"
        '"weaponSetPoints": [\n' + lines(campaign["weaponSetPoints"]) + "\n]\n}\n"
    )


def main(argv: list[str]) -> None:
    """CLI: campaign <dat-export-commit> <tree-version> <patch> <out.json> -- writes the snapshot file.

    Fetches the tables at that commit (a commit hash, never a branch) and reads the committed tree snapshot
    for <tree-version>. Writes the file itself (UTF-8, no BOM, LF) instead of printing for a shell redirect:
    Windows PowerShell 5.1's `>` would write UTF-16. Prints a summary for the person regenerating to check.
    """
    if len(argv) != 4:
        sys.exit("usage: python -m poe2_mcp.campaign <dat-export-commit> <tree-version> <patch> <out.json>")
    commit, tree_version, patch, out = argv
    tree = treedata.load_snapshot(tree_version)
    if tree is None:
        sys.exit(f"no committed tree snapshot for {tree_version!r}")
    built = build_campaign(gamedata.fetch_tables(commit, TABLE_NAMES), tree["nodes"])
    source = (f"repoe-fork/dat-export@{commit} current/poe2/heuristics/csv ({', '.join(TABLE_NAMES)}) -- "
              f"data is GGG's; stat text from the tree_{tree_version} snapshot")
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        f.write(render_snapshot(built, patch.replace(".", "_"), source))
    rewards = built["rewards"]
    print(f"{len(rewards)} rewards, {sum('options' in r for r in rewards)} pick-ones, "
          f"{sum(w['points'] for w in built['weaponSetPoints'])} weapon-set points")


if __name__ == "__main__":
    main(sys.argv[1:])
