"""Unit tests for the game-data snapshot generator (no network: the fetch runs over a mock transport)."""
import csv
import io
import json

import httpx
import pytest

from poe2_mcp import gamedata
from poe2_mcp.gamedata import (
    build_augments,
    build_chaos,
    build_essences,
    build_exchange_names,
    build_items,
    build_gems,
    build_passives,
    build_sekhemas,
    build_texts,
    build_unique_names,
    clean_text,
    exchange_ids,
    fetch_export,
    fetch_tables,
    item_text,
    load_items,
    main,
    mod_tiers,
    newest_snapshot,
    render_items,
    top_rolls,
    trial_pool,
)
from poe2_mcp.treedata import load_snapshot as load_tree_snapshot

HELM = "Metadata/Items/Armours/Helmets/"
BODY = "Metadata/Items/Armours/BodyArmours/"
CURRENCY = "Metadata/Items/Currency/"
BODY_ESSENCE = CURRENCY + "CurrencyGreaterEssenceLife"
ROBUST_RUNE = "Metadata/Items/SoulCores/RuneStrengthLesser"
THESIS = "Metadata/Items/SoulCores/ThesisOfBlood"
CUT_RUNE = "Metadata/Items/SoulCores/RuneOfTheAncients32"
CUT_AXE = "Metadata/Items/Weapons/OneHandWeapons/OneHandAxes/FourOneHandAxe3Endgame"


@pytest.mark.parametrize("raw, clean", [
    ("+(41-45)% to [Resistances|Fire Resistance]", "+(41-45)% to Fire Resistance"),
    ("additional [Rune]-only sockets:", "additional Rune-only sockets:"),
    ("Grants Skill: <underline>{Fire Spell on Hit}", "Grants Skill: Fire Spell on Hit"),
    ("+(10-19) to maximum Life", "+(10-19) to maximum Life"),
])
def test_clean_text_strips_the_games_display_markup(raw, clean):
    assert clean_text(raw) == clean


# Shaped like repoe-fork/poe2's data/mods_by_base.json, mods.json and base_items.json (export 4.5.5.2),
# trimmed: real ids, names, requirements, levels and text. mods_by_base is item class -> base tag group ->
# {bases, mods by kind -> family -> {tier id: item level}}.
MODS_BY_BASE = {
    "Helmets": {
        "str_armour,ezomyte_basetype,helmet,armour,default": {
            "bases": [HELM + "FourHelmetStr1", HELM + "FourHelmetStr2"],
            "mods": {
                "prefix": {"IncreasedLife": {"IncreasedLife2": 6, "IncreasedLife1": 1}},  # out of order
                "suffix": {"FireResistance": {"FireResist1": 1, "FireResist8": 82}},
                "corrupted": {"FireResistance": {"FireResist1": 1}},
                "unique": {"IncreasedLife": {"IncreasedLife1": 1}},
            },
            "conditional_mods": None,
        },
    },
    "Body Armours": {
        "str_dex_armour,body_armour,armour,default": {
            "bases": [BODY + "FourBodyStrDex12a", BODY + "FourBodyStrDex12b"],
            "mods": {"prefix": {"IncreasedLife": {"IncreasedLife1": 1}}, "suffix": {}},
            "conditional_mods": None,
        },
        "dex_int_armour,karui_basetype,body_armour,armour,default": {
            "bases": [BODY + "FourBodyDexInt8"],
            "mods": {"prefix": {"IncreasedLife": {"IncreasedLife1": 1, "IncreasedLife2": 6}}, "suffix": {}},
            "conditional_mods": None,
        },
        "dex_int_armour,body_armour,armour,default": {
            "bases": [BODY + "FourBodyDexInt1Cruel"],
            "mods": {"prefix": {}, "suffix": {"FireResistance": {"FireResist1": 1}}},
            "conditional_mods": None,
        },
    },
    "Two Hand Swords": {
        "sword,two_hand_weapon,default": {
            "bases": ["Metadata/Items/Weapons/TwoHandWeapons/TwoHandSwords/TwoHandSwordDev"],
            "mods": {"prefix": {"IncreasedLife": {"IncreasedLife1": 1}}, "suffix": {}},
            "conditional_mods": None,
        },
    },
    "One Hand Axes": {
        "axe,one_hand_weapon,default": {
            "bases": [CUT_AXE],
            "mods": {"prefix": {"IncreasedLife": {"IncreasedLife1": 1}}, "suffix": {}},
            "conditional_mods": None,
        },
    },
    "Stackable Currency": {
        "currency,default": {"bases": ["Metadata/Items/Currency/CurrencyModValues"], "mods": {}, "conditional_mods": None},
    },
}


def _mod(name, side, level, family, text):
    return {"name": name, "generation_type": side, "required_level": level, "type": family, "text": text,
            "domain": "item", "stats": []}


MODS = {
    "IncreasedLife1": _mod("Hale", "prefix", 1, "IncreasedLife", "+(10-19) to maximum Life"),
    "IncreasedLife2": _mod("Healthy", "prefix", 6, "IncreasedLife", "+(20-29) to maximum Life"),
    "FireResist1": _mod("of the Whelpling", "suffix", 1, "FireResistance", "+(6-10)% to [Resistances|Fire Resistance]"),
    "FireResist8": _mod("of Tzteosh", "suffix", 82, "FireResistance", "+(41-45)% to [Resistances|Fire Resistance]"),
    "Strength1": _mod("of the Brute", "suffix", 1, "Strength", "+(5-8) to [Strength|Strength]"),  # no group uses it
}


def _base(name, item_class, level, strength=0, dexterity=0, intelligence=0, release_state="released"):
    return {"name": name, "item_class": item_class, "release_state": release_state, "domain": "item",
            "requirements": {"level": level, "strength": strength, "dexterity": dexterity,
                             "intelligence": intelligence}}


def _stackable(name, item_class, description, directions):
    # A currency-like record, trimmed to its text. The export leaves missing text as "" or null.
    return {"name": name, "item_class": item_class, "release_state": "released",
            "properties": {"description": description, "directions": directions}}


BASE_ITEMS = {
    HELM + "FourHelmetStr1": _base("Rusted Greathelm", "Helmet", 1),
    HELM + "FourHelmetStr2": _base("Soldier Greathelm", "Helmet", 12, strength=19),
    BODY + "FourBodyStrDex12a": _base("Tournament Mail", "Body Armour", 68, strength=67, dexterity=67),
    BODY + "FourBodyStrDex12b": _base("Tournament Mail", "Body Armour", 68, strength=67, dexterity=67),
    BODY + "FourBodyDexInt8": _base("Ascetic Garb", "Body Armour", 51, dexterity=45, intelligence=45),
    BODY + "FourBodyDexInt1Cruel": _base("Ascetic Garb", "Body Armour", 45, dexterity=41, intelligence=41),
    "Metadata/Items/Weapons/TwoHandWeapons/TwoHandSwords/TwoHandSwordDev":
        _base("Keyblade", "Two Hand Sword", 1, release_state="unreleased"),
    "Metadata/Items/Currency/CurrencyModValues": _base("Divine Orb", "StackableCurrency", 1),
    # GGG marks a cut item "[DNT]" (do not translate) in its name but can leave it "released".
    CUT_AXE: _base("[DNT] Aged Axe", "One Hand Axe", 77, strength=89, dexterity=36),
    # For the text: real descriptions and directions, markup and line endings as the export has them.
    CURRENCY + "CurrencyRerollRare": _stackable(
        "Chaos Orb", "StackableCurrency",
        "Removes a random modifier and augments a [ItemRarity|Rare] item with a new random modifier",
        "Right click this item then left click a rare item to apply it."),
    CURRENCY + "OmenOnChaosPrefix": _stackable(
        "Omen of Sinistral Erasure", "Omen",
        "While this item is active in your inventory your next\nChaos Orb will remove only prefix modifiers",
        "Right click this item in your inventory to set it to be active. This item is consumed when triggered."),
    CURRENCY + "CurrencyJewelleryQualityLife": _stackable(
        "Flesh Catalyst", "StackableCurrency",
        "Adds [Quality|quality] that enhances Life modifiers on a ring or amulet\r\nReplaces other quality types",
        "Right click this item then left click a ring or amulet to apply it."),
    "Metadata/Items/SoulCores/RuneWarpingCreateJewelSocket": _stackable(
        "Cadigan's Epiphany", "SoulCore",
        "Place into an empty [Augment] Socket in a pair of Gloves to apply its effect to that item. Once socketed "
        "it cannot be retrieved or replaced. ", ""),
    CURRENCY + "CurrencyUpgradeToMagicShard": _stackable(
        "Transmutation Shard", "StackableCurrency", "",
        "A stack of 10 shards becomes an [OrbOfTransmutation|Orb of Transmutation]"),
    "Metadata/Items/MapFragments/VaultKeyWorldDrop": _stackable("Twilight Reliquary Key", "VaultKey", None, None),
    CURRENCY + "CurrencyConvertToNormal": _stackable(
        "Orb of Scouring", "StackableCurrency", "Removes all modifiers from an item",
        "Right click this item then left click on a magic or rare item to apply it."),
    BODY_ESSENCE: _stackable(
        "Greater Essence of the Body", "StackableCurrency",
        "Upgrades a [ItemRarity|Magic] item to a [ItemRarity|Rare] item, adding a guaranteed modifier",
        "Right click this item then left click a Magic item to apply it."),
    ROBUST_RUNE: _stackable(
        "Lesser Robust Rune", "SoulCore",
        "Place into an empty [Augment] Socket in any Equipment to apply its effect to that item. Once socketed "
        "it cannot be retrieved but can be replaced by other [Augment] items.", ""),
    THESIS: _stackable("Guatelitzi's Thesis", "SoulCore", None, None),  # the export has no text for it
    CUT_RUNE: _stackable(
        "[DNT-Unused] Rune of Chance", "SoulCore",
        "Place into an empty [Augment] Socket in a One Hand Mace or Quarterstaff to apply its effect to that item.",
        ""),
}
# What PoE2's Currency Exchange trades, of those: all but Orb of Scouring.
TRADED = {
    CURRENCY + "CurrencyRerollRare", CURRENCY + "OmenOnChaosPrefix", CURRENCY + "CurrencyJewelleryQualityLife",
    "Metadata/Items/SoulCores/RuneWarpingCreateJewelSocket", CURRENCY + "CurrencyUpgradeToMagicShard",
    "Metadata/Items/MapFragments/VaultKeyWorldDrop",
}


def _items():
    return build_items(MODS_BY_BASE, MODS, BASE_ITEMS)


def _pool(items, base, variant=0):
    return items["groups"][items["bases"][base][variant]["group"]]


def test_build_items_gives_a_base_its_pools_tiers_in_item_level_order():
    items = _items()
    assert items["bases"]["Rusted Greathelm"] == [
        {"class": "Helmets", "group": items["bases"]["Rusted Greathelm"][0]["group"],
         "requirements": {"level": 1, "str": 0, "dex": 0, "int": 0}}]
    assert _pool(items, "Rusted Greathelm") == {
        "prefix": {"IncreasedLife": ["IncreasedLife1", "IncreasedLife2"]},
        "suffix": {"FireResistance": ["FireResist1", "FireResist8"]},
    }
    assert _pool(items, "Soldier Greathelm") == _pool(items, "Rusted Greathelm")  # one tag group, one pool


def test_build_items_describes_each_tier_with_its_text_cleaned():
    assert _items()["mods"]["FireResist8"] == {
        "name": "of Tzteosh", "side": "suffix", "level": 82, "family": "FireResistance",
        "text": "+(41-45)% to Fire Resistance"}


def test_build_items_keeps_prefixes_and_suffixes_only():
    # Corruption and unique mods aren't rolled by crafting currency; a later slice can add corruption.
    assert all(set(group) == {"prefix", "suffix"} for group in _items()["groups"])


def test_build_items_lists_only_the_tiers_a_pool_uses():
    assert set(_items()["mods"]) == {"IncreasedLife1", "IncreasedLife2", "FireResist1", "FireResist8"}


def test_build_items_leaves_out_unreleased_bases_and_non_equipment_classes():
    bases = _items()["bases"]
    assert "Keyblade" not in bases and "Divine Orb" not in bases


def test_build_items_takes_each_shield_class_1_0_split_shields_into():
    # Before 1.0 every shield was "Shields"; 1.0's export has Crest Shields, Targes and Tower Shields.
    shields = "Metadata/Items/Armours/Shields/"
    classes = {"Crest Shields": "FourShieldInt1", "Targes": "FourShieldStrDex1", "Tower Shields": "FourShieldStr1"}
    mods_by_base = {cls: {"default": {"bases": [shields + base], "mods": {"prefix": {"IncreasedLife": {
        "IncreasedLife1": 1}}}, "conditional_mods": None}} for cls, base in classes.items()}
    base_items = {shields + base: {"name": cls, "item_class": cls, "release_state": "released"}
                  for cls, base in classes.items()}
    bases = build_items(mods_by_base, MODS, base_items)["bases"]
    assert {name: variants[0]["class"] for name, variants in bases.items()} == {cls: cls for cls in classes}


def test_build_items_leaves_out_bases_the_game_marks_cut():
    # "[DNT] Aged Axe" is "released" in the export but isn't in the game.
    assert "[DNT] Aged Axe" not in _items()["bases"]


def test_build_items_merges_same_named_bases_with_the_same_pool():
    assert len(_items()["bases"]["Tournament Mail"]) == 1


def test_build_items_keeps_same_named_variants_that_roll_different_pools():
    # Two "Ascetic Garb" bases (one a Cruel campaign variant) roll different mods: keep both, the
    # lower-level one first, so a lookup can tell them apart by their requirements.
    garb = _items()["bases"]["Ascetic Garb"]
    assert [v["requirements"]["level"] for v in garb] == [45, 51]
    assert garb[0]["group"] != garb[1]["group"]


# Waystones and tablets, from the same export: a waystone's pool is set by its tier band (T11-15 here), not by
# item level -- every map mod's required level is 1 -- and the export has no requirements for either.
WAYSTONE = "Metadata/Items/Maps/MapKeyTier"
RITUAL_TABLET = "Metadata/Items/TowerAugment/RitualAugment"
MAP_MODS_BY_BASE = {
    "Waystones": {
        "high_level_map,map_key_high,map,default": {
            "bases": [WAYSTONE + "14", WAYSTONE + "15"],
            "mods": {
                "prefix": {"MapMonsterDamageAsFire": {"MapMonsterDamageAsFire3": 1}},
                "suffix": {"MapPlayerMaximumResists": {"MapPlayerMaximumResists3": 1}},
                "unique": {"MapTwoBossesMapWorlds": {"MapTwoBossesMapWorlds": 1}},
                "expedition_logbook": {"MapExpeditionChestCount": {"MapExpeditionChestCount____": 1}},
            },
            "conditional_mods": None,
        },
    },
    "Tablet": {
        "tower_augment_ritual,tower_augment,tower_augment,default": {
            "bases": [RITUAL_TABLET],
            "mods": {
                "unique": {"MapDroppedItemQuantityIncrease": {"TowerDroppedItemQuantityIncrease1": 1}},
                "prefix": {"MapPackSizeIncrease": {"TowerPackSizeIncrease1": 1}},
                "suffix": {"MapAdditionalShrine": {"TowerAdditionalShrine1": 1}},
            },
            "conditional_mods": None,
        },
    },
}
MAP_MODS = {
    "MapMonsterDamageAsFire3": _mod(
        "Infernal", "prefix", 1, "MapMonsterDamageAsFire",
        "Monsters deal (15-19)% of Damage as Extra Fire\n15% more [Waystone|Waystones] found in Area\n"
        "Monsters have 16% more [MonsterEffectiveness|Effectiveness]"),
    "MapPlayerMaximumResists3": _mod(
        "of Exposure", "suffix", 1, "MapPlayerMaximumResists",
        "-(8-6)% maximum Player Resistances\n25% more [Waystone|Waystones] found in Area\n10% more Pack size"),
    "TowerPackSizeIncrease1": _mod("Breeding", "prefix", 1, "MapPackSizeIncrease", "(5-7)% increased Pack Size in Map"),
    "TowerAdditionalShrine1": _mod("of the Devoted", "suffix", 1, "MapAdditionalShrine",
                                   "Map contains an additional [Shrine]"),
}
MAP_BASE_ITEMS = {
    WAYSTONE + "14": {**_base("Waystone (Tier 14)", "Map", 1), "requirements": None},
    WAYSTONE + "15": {**_base("Waystone (Tier 15)", "Map", 1), "requirements": None},
    RITUAL_TABLET: {**_base("Ritual Tablet", "TowerAugmentation", 1), "requirements": None},
}


def _map_items():
    return build_items({**MODS_BY_BASE, **MAP_MODS_BY_BASE}, {**MODS, **MAP_MODS}, {**BASE_ITEMS, **MAP_BASE_ITEMS})


def test_build_items_takes_waystones_by_their_tier_bands_pool():
    items = _map_items()
    assert items["bases"]["Waystone (Tier 15)"] == [
        {"class": "Waystones", "group": items["bases"]["Waystone (Tier 15)"][0]["group"],
         "requirements": {"level": 0, "str": 0, "dex": 0, "int": 0}}]
    assert _pool(items, "Waystone (Tier 15)") == {
        "prefix": {"MapMonsterDamageAsFire": ["MapMonsterDamageAsFire3"]},
        "suffix": {"MapPlayerMaximumResists": ["MapPlayerMaximumResists3"]},
    }
    assert _pool(items, "Waystone (Tier 14)") == _pool(items, "Waystone (Tier 15)")  # one band, one pool


def test_build_items_keeps_a_waystone_mods_whole_text_cost_and_reward():
    assert _map_items()["mods"]["MapPlayerMaximumResists3"]["text"] == (
        "-(8-6)% maximum Player Resistances\n25% more Waystones found in Area\n10% more Pack size")


def test_build_items_takes_a_tablets_prefixes_and_suffixes():
    items = _map_items()
    assert items["bases"]["Ritual Tablet"][0]["class"] == "Tablet"
    assert _pool(items, "Ritual Tablet") == {
        "prefix": {"MapPackSizeIncrease": ["TowerPackSizeIncrease1"]},
        "suffix": {"MapAdditionalShrine": ["TowerAdditionalShrine1"]},
    }


def test_build_items_leaves_out_unique_and_logbook_map_mods():
    mods = _map_items()["mods"]
    assert "MapTwoBossesMapWorlds" not in mods and "MapExpeditionChestCount____" not in mods
    assert "TowerDroppedItemQuantityIncrease1" not in mods


def test_mod_tiers_lists_a_waystones_mods():
    result = mod_tiers({**_map_items(), "patch": "0.5.5"}, "waystone (tier 15)", search="resistances")
    assert result["base"] == "Waystone (Tier 15)"
    assert [f["family"] for f in result["variants"][0]["families"]] == ["MapPlayerMaximumResists"]


@pytest.mark.parametrize("drop", ["mods", "base_items"])
def test_build_items_refuses_a_reference_it_cant_resolve(drop):
    # A tier or base the other file doesn't have means the export changed shape: fail, don't guess.
    mods = {k: v for k, v in MODS.items() if k != "FireResist8"} if drop == "mods" else MODS
    base_items = ({k: v for k, v in BASE_ITEMS.items() if not k.endswith("FourHelmetStr2")}
                  if drop == "base_items" else BASE_ITEMS)
    with pytest.raises(ValueError, match="FireResist8" if drop == "mods" else "FourHelmetStr2"):
        build_items(MODS_BY_BASE, mods, base_items)


def _texts():
    return build_texts(BASE_ITEMS, TRADED)


def test_build_texts_gives_each_traded_item_its_class_description_and_directions():
    assert _texts()["Omen of Sinistral Erasure"] == {
        "class": "Omen",
        "text": "While this item is active in your inventory your next\nChaos Orb will remove only prefix modifiers",
        "use": "Right click this item in your inventory to set it to be active. This item is consumed when triggered.",
    }


@pytest.mark.parametrize("name, text, use", [
    # Markup removed; a Windows line ending becomes the game's line break.
    ("Flesh Catalyst", "Adds quality that enhances Life modifiers on a ring or amulet\nReplaces other quality types",
     "Right click this item then left click a ring or amulet to apply it."),
    # Edge spaces trimmed; no directions is "".
    ("Cadigan's Epiphany", "Place into an empty Augment Socket in a pair of Gloves to apply its effect to that item. "
     "Once socketed it cannot be retrieved or replaced.", ""),
    # Directions alone are worth keeping: they say what shards are for.
    ("Transmutation Shard", "", "A stack of 10 shards becomes an Orb of Transmutation"),
])
def test_build_texts_cleans_the_text_to_what_a_player_reads(name, text, use):
    assert (_texts()[name]["text"], _texts()[name]["use"]) == (text, use)


def test_build_texts_keeps_only_traded_items_that_have_text_by_name():
    # The game files still carry PoE1 items marked released (Orb of Scouring); PoE2's own Currency Exchange
    # doesn't trade them. A traded item with neither text (a Reliquary Key) has nothing to quote.
    assert list(_texts()) == [
        "Cadigan's Epiphany", "Chaos Orb", "Flesh Catalyst", "Omen of Sinistral Erasure", "Transmutation Shard"]


@pytest.mark.parametrize("extras", [None, {CUT_RUNE: {"adds": [{"on": "All", "text": "+6 to Strength"}]}}])
def test_build_texts_leaves_out_items_the_game_marks_cut(extras):
    # A "[DNT-Unused]" rune has text, and augments.json gives it an effect, but it isn't in the game.
    assert "[DNT-Unused] Rune of Chance" not in build_texts(BASE_ITEMS, TRADED | {CUT_RUNE}, extras)


def test_build_texts_refuses_a_traded_item_it_cant_resolve():
    # The exchange and the items pinned at different game versions: fail, don't guess.
    with pytest.raises(ValueError, match="CurrencyNotInTheExport"):
        build_texts(BASE_ITEMS, TRADED | {CURRENCY + "CurrencyNotInTheExport"})


def test_build_texts_refuses_two_traded_items_with_one_name():
    # The text is looked up by name, so a second "Chaos Orb" would be ambiguous.
    base_items = {**BASE_ITEMS, CURRENCY + "CurrencyRerollRareCopy": BASE_ITEMS[CURRENCY + "CurrencyRerollRare"]}
    with pytest.raises(ValueError, match="Chaos Orb"):
        build_texts(base_items, TRADED | {CURRENCY + "CurrencyRerollRareCopy"})


def test_build_exchange_names_names_every_traded_item_text_or_not():
    # The exchange prices by base id, so get_currency_prices needs a name for each -- the Reliquary Key
    # too, which has no text. Only traded items: not the PoE1 leftover Orb of Scouring.
    assert build_exchange_names(BASE_ITEMS, TRADED) == {
        CURRENCY + "CurrencyJewelleryQualityLife": "Flesh Catalyst",
        CURRENCY + "CurrencyRerollRare": "Chaos Orb",
        CURRENCY + "CurrencyUpgradeToMagicShard": "Transmutation Shard",
        CURRENCY + "OmenOnChaosPrefix": "Omen of Sinistral Erasure",
        "Metadata/Items/MapFragments/VaultKeyWorldDrop": "Twilight Reliquary Key",
        "Metadata/Items/SoulCores/RuneWarpingCreateJewelSocket": "Cadigan's Epiphany",
    }


def test_build_exchange_names_refuses_a_traded_item_it_cant_resolve():
    with pytest.raises(ValueError, match="CurrencyNotInTheExport"):
        build_exchange_names(BASE_ITEMS, TRADED | {CURRENCY + "CurrencyNotInTheExport"})


def _essence_mod(rownum, essence, category, mod="", display="", text="", outcomes="[]", weights="[]"):
    # An EssenceMods row as csv.DictReader reads it: every value text, "" when empty.
    return {"rownum": rownum, "Essence": essence, "TargetItemCategory": category, "Mod": mod, "DisplayMod": display,
            "Text": text, "OutcomeMods": outcomes, "OutcomeModWeights": weights}


# Shaped like repoe-fork/dat-export's essence tables (game 4.5.5.2), trimmed: real rows, fewer columns. An
# EssenceMods row points at its Essences, EssenceTargetItemCategories and Mods rows by rownum, and an
# Essences row at its BaseItemTypes row. One essence for each kind of row the game has.
ESSENCE_TABLES = {
    "BaseItemTypes": [
        {"rownum": "111", "Id": BODY_ESSENCE, "Name": "Greater Essence of the Body"},
        {"rownum": "134", "Id": CURRENCY + "CurrencyPerfectEssenceAttribute",
         "Name": "Perfect Essence of the Infinite"},
        {"rownum": "140", "Id": CURRENCY + "CurrencyCorruptedEssenceDelirium", "Name": "Essence of Delirium"},
        {"rownum": "143", "Id": CURRENCY + "CurrencyCorruptedEssenceAbyss", "Name": "Essence of the Abyss"},
    ],
    "Essences": [
        {"rownum": "24", "BaseItemType": "111"}, {"rownum": "47", "BaseItemType": "134"},
        {"rownum": "49", "BaseItemType": "140"}, {"rownum": "56", "BaseItemType": "143"},
    ],
    "EssenceTargetItemCategories": [
        {"rownum": "0", "Id": "AllEquipment", "Text": "[Equipment]"},
        {"rownum": "7", "Id": "BodyArmour", "Text": "Body Armour"},
        {"rownum": "9", "Id": "Amulet", "Text": "Amulet"},
        {"rownum": "13", "Id": "ShieldBeltHelmetBody", "Text": "Belt, Body Armour, Helmet or [Shield]"},
        {"rownum": "15", "Id": "AmuletBootsGloves", "Text": "Amulet, Boots or Gloves"},
    ],
    "Mods": [
        {"rownum": "84", "Id": "IncreasedLife7"}, {"rownum": "85", "Id": "IncreasedLife8"},
        {"rownum": "4589", "Id": "EssenceGrantedPassive"}, {"rownum": "4590", "Id": "EssenceAbyssPrefix"},
        {"rownum": "4591", "Id": "EssenceAbyssSuffix"}, {"rownum": "14312", "Id": "EssenceDisplayAttributes5"},
        {"rownum": "14345", "Id": "EssencePercentStrength1"}, {"rownum": "14346", "Id": "EssencePercentDexterity1"},
        {"rownum": "14347", "Id": "EssencePercentIntelligence1"},
    ],
    "EssenceMods": [
        _essence_mod("10", "49", "7", mod="4589", text="Allocates a random Notable Passive Skill"),
        _essence_mod("13", "56", "0", text="[MarkofAbyssalLord|Mark of the Abyssal Lord]", outcomes="[4590,4591]",
                     weights="[50,50]"),
        _essence_mod("18", "24", "13", mod="85"),
        _essence_mod("19", "24", "15", mod="84"),
        _essence_mod("90", "47", "9", display="14312", outcomes="[14345,14346,14347]", weights="[50,50,50]"),
    ],
}
# repoe-fork/poe2's mods.json entries for those Mods rows, trimmed to what an essence needs.
ABYSS_MARK = "Bears the [MarkofAbyssalLord|Mark of the Abyssal Lord]"
ESSENCE_MODS = {
    "IncreasedLife7": {"generation_type": "prefix", "text": "+(85-99) to maximum Life"},
    "IncreasedLife8": {"generation_type": "prefix", "text": "+(100-119) to maximum Life"},
    "EssenceGrantedPassive": {"generation_type": "prefix", "text": None},
    "EssenceAbyssPrefix": {"generation_type": "prefix", "text": ABYSS_MARK},
    "EssenceAbyssSuffix": {"generation_type": "suffix", "text": ABYSS_MARK},
    "EssenceDisplayAttributes5": {"generation_type": "unique",
                                  "text": "(7-10)% increased [Strength], [Dexterity] or [Intelligence]"},
    "EssencePercentStrength1": {"generation_type": "suffix", "text": "(7-10)% increased [Strength]"},
    "EssencePercentDexterity1": {"generation_type": "suffix", "text": "(7-10)% increased [Dexterity]"},
    "EssencePercentIntelligence1": {"generation_type": "suffix", "text": "(7-10)% increased [Intelligence]"},
}
BODY_ADDS = [
    {"on": "Belt, Body Armour, Helmet or Shield", "side": "prefix", "text": "+(100-119) to maximum Life"},
    {"on": "Amulet, Boots or Gloves", "side": "prefix", "text": "+(85-99) to maximum Life"},
]


def _essences():
    return build_essences(ESSENCE_TABLES, ESSENCE_MODS)


def test_build_essences_gives_each_essence_its_modifier_per_item_type():
    # By base id, like the exchange: the fields the essence's text entry gets. Rows in the game's order,
    # markup removed.
    assert _essences()[BODY_ESSENCE] == {"adds": BODY_ADDS}


@pytest.mark.parametrize("essence, adds", [
    # The row's own text wins: the modifier it grants has none.
    ("CurrencyCorruptedEssenceDelirium",
     {"on": "Body Armour", "side": "prefix", "text": "Allocates a random Notable Passive Skill"}),
    # A random pick of three shows as its display modifier; all three are suffixes.
    ("CurrencyPerfectEssenceAttribute",
     {"on": "Amulet", "side": "suffix", "text": "(7-10)% increased Strength, Dexterity or Intelligence"}),
    # A pick between a prefix and a suffix can land on either.
    ("CurrencyCorruptedEssenceAbyss",
     {"on": "Equipment", "side": "prefix or suffix", "text": "Mark of the Abyssal Lord"}),
])
def test_build_essences_shows_what_the_game_shows(essence, adds):
    assert _essences()[CURRENCY + essence] == {"adds": [adds]}


# The rows Greater Essence of the Body's first EssenceMods row leads to.
BODY_REFS = {"Mods": "85", "EssenceTargetItemCategories": "13", "Essences": "24", "BaseItemTypes": "111"}


@pytest.mark.parametrize("table", sorted(BODY_REFS))
def test_build_essences_refuses_a_row_it_cant_resolve(table):
    # With one of them gone, the export changed shape: fail, don't guess.
    tables = {**ESSENCE_TABLES, table: [r for r in ESSENCE_TABLES[table] if r["rownum"] != BODY_REFS[table]]}
    with pytest.raises(ValueError, match=f"{table} row {BODY_REFS[table]}"):
        build_essences(tables, ESSENCE_MODS)


def test_build_essences_refuses_a_modifier_mods_json_doesnt_have():
    mods = {k: v for k, v in ESSENCE_MODS.items() if k != "IncreasedLife8"}
    with pytest.raises(ValueError, match="IncreasedLife8"):
        build_essences(ESSENCE_TABLES, mods)


@pytest.mark.parametrize("rownum, column", [("10", "Text"), ("13", "OutcomeMods")])
def test_build_essences_refuses_a_row_it_cant_show(rownum, column):
    # Without its own text, Delirium's row has nothing to show (its modifier has no text); without its
    # outcomes, the Abyss row has no side.
    rows = [{**row, column: ""} if row["rownum"] == rownum else row for row in ESSENCE_TABLES["EssenceMods"]]
    with pytest.raises(ValueError, match=f"EssenceMods row {rownum}"):
        build_essences({**ESSENCE_TABLES, "EssenceMods": rows}, ESSENCE_MODS)


def test_build_texts_gives_a_traded_essence_what_it_adds():
    # Only items with something to add get "adds"; the essences the exchange doesn't trade (none of the
    # other three here) are left out like everything else.
    texts = build_texts(BASE_ITEMS, TRADED | {BODY_ESSENCE}, _essences())
    assert texts["Greater Essence of the Body"]["adds"] == BODY_ADDS
    assert "adds" not in texts["Chaos Orb"] and "Essence of Delirium" not in texts


# Shaped like repoe-fork/poe2's data/augments.json (export 4.5.5.2), trimmed: real entries, without the stat
# ids, item classes and type ids. "bonded_stat_text" is a Bonded modifier: the game's keyword says only a
# Shaman who allocated Wisdom of the Maji gets one.
AUGMENTS = {
    ROBUST_RUNE: {"type_name": "[Rune|Rune]", "categories": {
        "All": {"stat_text": ["+6 to [Strength|Strength]"]},
        "Armour": {"bonded_stat_text": ["+20 to maximum Life", "+20 to maximum Mana"]},
        "Martial Weapon": {"bonded_stat_text": ["Adds 6 to 10 [Physical|Physical] Damage to [Attack|Attacks]",
                                                "Adds 6 to 10 [Fire] damage to [Attack|Attacks]"]},
        "Wand or Staff": {"bonded_stat_text": ["+100 to [Armour]"]},
    }},
    THESIS: {"limit": "1 [Ancient|Ancient Augment]", "required_level": 60, "type_name": "[SoulCore|Soul Core]",
             "categories": {
                 "Body Armour": {"stat_text": ["10% of Physical Damage prevented [Recoup|Recouped] as Life"]},
                 "Boots": {"stat_text": ["Lose 5% of maximum Life per second while Sprinting",
                                         "25% increased Movement Speed while Sprinting"]},
                 "Helmet": {"stat_text": [
                     "Gain [Armour] equal to 35% of Life Lost from [Hit|Hits] in the past 8 seconds"]},
             }},
}
ROBUST_ADDS = [
    {"on": "All", "text": "+6 to Strength"},
    {"on": "Armour", "text": "", "bonded": "+20 to maximum Life\n+20 to maximum Mana"},
    {"on": "Martial Weapon", "text": "",
     "bonded": "Adds 6 to 10 Physical Damage to Attacks\nAdds 6 to 10 Fire damage to Attacks"},
    {"on": "Wand or Staff", "text": "", "bonded": "+100 to Armour"},
]


def test_build_augments_gives_each_kind_of_item_its_effect_and_bonded_effect():
    # A rune fills a socket, not an affix, so no side. "bonded" only where there is one -- and a kind of
    # item can have only a bonded effect.
    assert build_augments(AUGMENTS)[ROBUST_RUNE] == {"adds": ROBUST_ADDS}


def test_build_augments_keeps_the_limit_the_level_and_every_line_of_an_effect():
    assert build_augments(AUGMENTS)[THESIS] == {
        "adds": [
            {"on": "Body Armour", "text": "10% of Physical Damage prevented Recouped as Life"},
            {"on": "Boots", "text": "Lose 5% of maximum Life per second while Sprinting\n"
                                    "25% increased Movement Speed while Sprinting"},
            {"on": "Helmet", "text": "Gain Armour equal to 35% of Life Lost from Hits in the past 8 seconds"},
        ],
        "limit": "1 Ancient Augment",
        "level": 60,
    }


def test_build_augments_refuses_a_kind_of_item_with_no_effect():
    # Neither an effect nor a bonded one: the export changed shape.
    with pytest.raises(ValueError, match="Boots"):
        build_augments({THESIS: {**AUGMENTS[THESIS], "categories": {"Boots": {}}}})


def test_build_texts_keeps_an_item_whose_only_text_is_what_it_adds():
    # The export has no description or directions for Guatelitzi's Thesis, but its effects are worth
    # quoting; its limit and level come along.
    texts = build_texts(BASE_ITEMS, TRADED | {THESIS, ROBUST_RUNE}, build_augments(AUGMENTS))
    assert texts["Guatelitzi's Thesis"] == {
        "class": "SoulCore", "text": "", "use": "", **build_augments(AUGMENTS)[THESIS]}
    assert texts["Lesser Robust Rune"]["adds"] == ROBUST_ADDS


def _ultimatum(rownum, types, previous, name, tier, description):
    # An UltimatumModifiers row, trimmed: PreviousTier points at the version below, Types at
    # UltimatumModifierTypes rows.
    return {"rownum": rownum, "Types": types, "PreviousTier": previous, "Name": name, "Tier": tier,
            "Description": description}


# Shaped like repoe-fork/dat-export's trial tables (game 4.5.5.2), trimmed: real rows, fewer columns. The
# export writes a line break inside a text as the two characters \n (or \r\n).
CHAOS_TABLES = {
    "UltimatumModifierTypes": [{"rownum": str(i), "Id": type_id} for i, type_id in enumerate((
        "BuffOrDebuff", "ProjectileAreaDebuff", "AreaDenialDaemon", "CentralObjectDaemon", "TurretDaemon",
        "PlayerAttachedDaemon", "SpawnOneDaemon", "Wager", "WagerShade"))],
    "UltimatumModifiers": [
        _ultimatum("10", "[0]", "[]", "Time Paradox", "1",
                   "[Buff|Buffs] on you expire 50% faster and [Debuff|Debuffs] on you expire 25% slower"),
        _ultimatum("11", "[0]", "[10]", "Time Paradox II", "3",
                   "[Buff|Buffs] on you expire 100% faster and [Debuff|Debuffs] on you expire 50% slower"),
        _ultimatum("12", "[0]", "[11]", "Time Paradox III", "5",
                   "[Buff|Buffs] on you expire 200% faster and [Debuff|Debuffs] on you expire 100% slower"),
        _ultimatum("75", "[0]", "[]", "Lethal Rare Monsters", "1", "30% increased [Rarity|Rare] Monsters"),
        _ultimatum("76", "[0]", "[75]", "Lethal Rare Monsters", "3", "60% increased [Rarity|Rare] Monsters"),
        _ultimatum("77", "[0]", "[76]", "Lethal Rare Monsters", "5",
                   "[Rarity|Rare] Monsters have an additional [MonsterModifiers|Modifier]\\n100% increased "
                   "[Rarity|Rare] Monsters"),
        _ultimatum("78", "[5]", "[]", "Stormcaller Runes", "1",
                   "Runes will appear that will call deadly [Lightning] storms if you remain in them"),
        _ultimatum("79", "[5]", "[78]", "Stormcaller Runes II", "3",
                   "Large runes will appear that will call deadly [Lightning] storms if you remain in them"),
        _ultimatum("80", "[5]", "[79]", "Stormcaller Runes III", "5",
                   "Many large runes will appear that will call deadly [Lightning] storms if you remain in them"),
        _ultimatum("115", "[8]", "[]", "Wager of Ruin", "1",
                   "An invulnerable Shade stalks you, inflicting [UltimatumRuin|Ruin] with its Hits\\r\\nYour "
                   "current [UltimatumRuin|Ruin] is set to 5\\r\\nUnique Trial Bosses drop a Rare Unique Item"),
        _ultimatum("120", "[7]", "[]", "Wager of Chaos", "1",
                   "Upgrade 2 previously chosen Modifiers\\r\\nAll Rooms offer an additional Reward"),
        _ultimatum("121", "[7]", "[120]", "Wager of Chaos", "1",
                   "Upgrade all previously chosen Modifiers\\r\\nAll Rooms offer 2 additional Rewards"),
    ],
}
TIME_PARADOX = {"name": "Time Paradox", "kind": "modifier", "versions": [
    {"name": "Time Paradox", "tier": 1, "text": "Buffs on you expire 50% faster and Debuffs on you expire 25% slower"},
    {"name": "Time Paradox II", "tier": 3,
     "text": "Buffs on you expire 100% faster and Debuffs on you expire 50% slower"},
    {"name": "Time Paradox III", "tier": 5,
     "text": "Buffs on you expire 200% faster and Debuffs on you expire 100% slower"},
]}


def test_build_chaos_chains_each_modifiers_versions_in_order():
    # Each version points at the one below it; tiers can skip (1, 3, 5). Markup removed.
    assert build_chaos(CHAOS_TABLES)[0] == TIME_PARADOX


def test_build_chaos_says_whether_each_is_a_modifier_hazard_or_wager():
    # From the game's type names: its "...Daemon" types are room hazards, its "Wager..." types wagers. In
    # the game's order; same-named versions (Lethal Rare Monsters, Wager of Chaos) still chain.
    assert [(c["name"], c["kind"], len(c["versions"])) for c in build_chaos(CHAOS_TABLES)] == [
        ("Time Paradox", "modifier", 3), ("Lethal Rare Monsters", "modifier", 3),
        ("Stormcaller Runes", "hazard", 3), ("Wager of Ruin", "wager", 1), ("Wager of Chaos", "wager", 2)]


def test_build_chaos_turns_the_exports_escaped_line_breaks_into_real_ones():
    versions = {c["name"]: c["versions"] for c in build_chaos(CHAOS_TABLES)}
    assert versions["Lethal Rare Monsters"][2]["text"] == (
        "Rare Monsters have an additional Modifier\n100% increased Rare Monsters")
    assert versions["Wager of Chaos"][1]["text"] == (
        "Upgrade all previously chosen Modifiers\nAll Rooms offer 2 additional Rewards")


def test_build_chaos_refuses_a_version_pointing_at_a_row_that_isnt_there():
    # Time Paradox III points at II: without II, the export changed shape.
    rows = [row for row in CHAOS_TABLES["UltimatumModifiers"] if row["rownum"] != "11"]
    with pytest.raises(ValueError, match="UltimatumModifiers row 11"):
        build_chaos({**CHAOS_TABLES, "UltimatumModifiers": rows})


def _sanctum(rownum, name, category, next_effect="", boon="", curse="", values="[]"):
    # A SanctumPersistentEffects row, trimmed: EffectCategory points at a SanctumPersistentEffectCategories
    # row, NextEffect at the step an effect turns into.
    return {"rownum": rownum, "Name": name, "EffectCategory": category, "NextEffect": next_effect,
            "BoonDesc": boon, "CurseDesc": curse, "StatValues": values}


SANCTUM_CATEGORIES = (("None", ""), ("MinorCurse", "Minor Afflictions"), ("MinorBoon", "Minor Boons"),
                      ("MajorCurse", "Major Afflictions"), ("MajorBoon", "Major Boons"), ("Pact", "Pledges"))
SEKHEMAS_TABLES = {
    "SanctumPersistentEffectCategories": [{"rownum": str(i), "Id": category_id, "Name": name}
                                          for i, (category_id, name) in enumerate(SANCTUM_CATEGORIES)],
    "SanctumPersistentEffects": [
        _sanctum("7", "[UNUSED]", "3", curse="Rooms spawn [Volatiles|Volatile] Anomalies", values="[1]"),
        _sanctum("35", "Earned Honour", "4", boon="Restore {0} of your [Honour] on room completion", values="[7]"),
        _sanctum("42", "Ghastly Scythe", "3", next_effect="43",
                 curse="Losing [Honour] ends the Trial\\r\\n(removed after 3 rooms)", values="[1]"),
        _sanctum("43", "Ghastly Scythe", "3", next_effect="44",
                 curse="Losing [Honour] ends the Trial\\r\\n(removed after 2 rooms)", values="[1]"),
        _sanctum("44", "Ghastly Scythe", "3", curse="Losing [Honour] ends the Trial\\r\\n(removed after 1 room)",
                 values="[1]"),
        _sanctum("62", "Wooden Effigy", "2", boon="[UNUSED]"),
        _sanctum("108", "Iron Manacles", "1", curse="You have no [Evasion]", values="[1]"),
        _sanctum("113", "Pledge to the Powerful", "5", boon="50% less [Honour] lost in Boss Rooms",
                 curse="100% more [Honour] lost in non-Boss Rooms", values="[100,-50]"),
        _sanctum("116", "", "0"),  # a hidden quest flag
    ],
}


def test_build_sekhemas_lists_the_effects_a_run_can_offer_in_the_games_order():
    # Not the rows the game marks UNUSED, nor the nameless quest flag; and a chain (Ghastly Scythe counting
    # down its rooms) once, by the step it starts at.
    assert [e["name"] for e in build_sekhemas(SEKHEMAS_TABLES)] == [
        "Earned Honour", "Ghastly Scythe", "Iron Manacles", "Pledge to the Powerful"]


@pytest.mark.parametrize("effect", [
    {"name": "Iron Manacles", "category": "Minor Afflictions", "text": "You have no Evasion"},
    # A pledge is a boon with a cost.
    {"name": "Pledge to the Powerful", "category": "Pledges", "text": "50% less Honour lost in Boss Rooms",
     "cost": "100% more Honour lost in non-Boss Rooms"},
    # The game fills {0} in from the row's values; how it formats them isn't in the export.
    {"name": "Earned Honour", "category": "Major Boons", "text": "Restore {0} of your Honour on room completion",
     "values": [7]},
    {"name": "Ghastly Scythe", "category": "Major Afflictions",
     "text": "Losing Honour ends the Trial\n(removed after 3 rooms)"},
])
def test_build_sekhemas_gives_each_effect_its_category_and_text(effect):
    assert effect in build_sekhemas(SEKHEMAS_TABLES)


@pytest.mark.parametrize("table, rownum", [("SanctumPersistentEffects", "43"),
                                           ("SanctumPersistentEffectCategories", "5")])
def test_build_sekhemas_refuses_a_row_it_cant_resolve(table, rownum):
    tables = {**SEKHEMAS_TABLES, table: [row for row in SEKHEMAS_TABLES[table] if row["rownum"] != rownum]}
    with pytest.raises(ValueError, match=f"{table} row {rownum}"):
        build_sekhemas(tables)


def _passive(rownum, passive_id, node, name):
    return {"rownum": rownum, "Id": passive_id, "PassiveSkillGraphId": node, "Name": name}


# Shaped like repoe-fork/dat-export's PassiveSkills.csv (game 4.5.5.2), trimmed: real rows, fewer columns. A
# row's PassiveSkillGraphId is the node id Path of Building and our tree snapshot use; its Id is what the
# in-game Build Planner's .build files name a passive by. A small node, three named ones, an ascendancy node.
PASSIVE_TABLES = {"PassiveSkills": [
    _passive("0", "attributes1", "3251", "Attribute"),
    _passive("3571", "mana_regeneration49", "94", "Efficient Killing"),
    _passive("5133", "ailments38", "55", "Fast Acting Toxins"),
    _passive("5944", "passive_keystone_zealots_oath", "52", "Zealot's Oath"),
    _passive("6153", "AscendancyWitch1Notable1", "36564", "Beidat's Gaze"),
]}


def test_build_passives_maps_each_tree_node_to_its_build_planner_id():
    # Every row -- small and ascendancy nodes too, which a guide allocates as well -- keyed by node id in
    # numeric order, so a regeneration reads as a small diff.
    passives = build_passives(PASSIVE_TABLES)
    assert passives == {"52": "passive_keystone_zealots_oath", "55": "ailments38", "94": "mana_regeneration49",
                        "3251": "attributes1", "36564": "AscendancyWitch1Notable1"}
    assert list(passives) == ["52", "55", "94", "3251", "36564"]


def test_build_passives_skips_a_row_with_no_place_on_the_tree():
    rows = [*PASSIVE_TABLES["PassiveSkills"], _passive("9800", "not_on_the_tree", "", "")]
    assert "not_on_the_tree" not in build_passives({"PassiveSkills": rows}).values()


def test_build_passives_refuses_two_rows_for_one_node():
    # Which Id would the planner want? The export changed shape.
    rows = [*PASSIVE_TABLES["PassiveSkills"], _passive("9801", "zealots_oath_copy", "52", "Zealot's Oath")]
    with pytest.raises(ValueError, match="node 52"):
        build_passives({"PassiveSkills": rows})


def test_build_passives_names_a_renamed_column():
    # dat-export's column names are guesses that can change between runs (CONTRIBUTING.md step 9).
    rows = [{("GraphId" if k == "PassiveSkillGraphId" else k): v for k, v in row.items()}
            for row in PASSIVE_TABLES["PassiveSkills"]]
    with pytest.raises(KeyError, match="PassiveSkillGraphId"):
        build_passives({"PassiveSkills": rows})


def _base(rownum, base_id, name):
    return {"rownum": rownum, "Id": base_id, "Name": name}


# Shaped like dat-export's BaseItemTypes.csv (game 4.5.5.2), trimmed: real rows, fewer columns. A gem's Id is
# what Path of Building's gemId and the Build Planner's .build files name it by -- under Gems/ or, for some,
# Gem/ -- and its Name is the one the game shows, which the Id doesn't always spell (Fire Infusion). A few
# names are templates the game fills in (a Spectre's monster); unused gems are marked [DNT] ("do not translate").
GEM_TABLES = {"BaseItemTypes": [
    _base("4210", "Metadata/Items/Gems/SupportGemMeatShieldTwo", "Meat Shield II"),
    _base("4011", "Metadata/Items/Gems/SupportGemFireInfusion", "Fire Attunement"),
    _base("5120", "Metadata/Items/Gem/SkillGemAscendancySummonInfernalHound", "Summon Infernal Hound"),
    _base("17", "Metadata/Items/Currency/CurrencyRerollRare", "Chaos Orb"),
    _base("4999", "Metadata/Items/Gems/SkillGemUnreleased", ""),
    _base("4310", "Metadata/Items/Gem/SkillGemSpectre", "Spectre: {0}"),
    _base("4402", "Metadata/Items/Gem/SkillGemFlameLink", "[DNT] Flame Link"),
]}


def test_build_gems_names_each_gem_by_its_planner_id():
    # Both spellings of the path, in id order, so a regeneration reads as a small diff.
    gems = build_gems(GEM_TABLES)
    assert gems == {"Metadata/Items/Gem/SkillGemAscendancySummonInfernalHound": "Summon Infernal Hound",
                    "Metadata/Items/Gem/SkillGemSpectre": "Spectre",
                    "Metadata/Items/Gems/SupportGemFireInfusion": "Fire Attunement",
                    "Metadata/Items/Gems/SupportGemMeatShieldTwo": "Meat Shield II"}
    assert list(gems) == sorted(gems)


def test_build_gems_leaves_out_other_items_and_gems_with_no_name_or_marked_unused():
    left_out = {"Metadata/Items/Currency/CurrencyRerollRare", "Metadata/Items/Gems/SkillGemUnreleased",
                "Metadata/Items/Gem/SkillGemFlameLink"}
    assert not left_out & set(build_gems(GEM_TABLES))


def test_build_gems_names_a_renamed_column():
    # dat-export's column names are guesses that can change between runs (CONTRIBUTING.md step 9).
    rows = [{("Title" if k == "Name" else k): v for k, v in row.items()} for row in GEM_TABLES["BaseItemTypes"]]
    with pytest.raises(KeyError, match="Name"):
        build_gems({"BaseItemTypes": rows})


# Words rows as csv.DictReader reads them (game 4.5.5.2), trimmed. Wordlist 6 is UniqueName -- what a .build
# file's unique_name names; the others are the words rare names are made of.
WORDS_TABLES = {"Words": [
    {"rownum": "0", "Wordlist": "1", "Text": "Dire", "Text2": "Dire"},
    {"rownum": "2177", "Wordlist": "6", "Text": "Bones of Ullr", "Text2": "Bones of Ullr"},
    {"rownum": "2290", "Wordlist": "6", "Text": "Rigvald's Charge", "Text2": "Rigwald's Charge"},
    {"rownum": "2301", "Wordlist": "6", "Text": "Nascent Hope", "Text2": "Nascent Hope"},
    {"rownum": "2302", "Wordlist": "6", "Text": "Nascent Hope", "Text2": "Nascent Hope"},
    {"rownum": "3100", "Wordlist": "5", "Text": " the Accursed", "Text2": " the Accursed"},
]}


def test_build_unique_names_lists_every_unique_name_in_either_spelling():
    # Text2 is what the game shows; Text is an older spelling some rows keep. Either may be what a guide
    # wrote, so both count. A name on several rows is listed once, in order.
    assert build_unique_names(WORDS_TABLES) == ["Bones of Ullr", "Nascent Hope", "Rigvald's Charge",
                                                "Rigwald's Charge"]


def test_build_unique_names_refuses_a_table_with_no_unique_names():
    # Wordlist 6 is a guess at dat-export's enum: if it ever holds nothing, the export changed shape.
    with pytest.raises(ValueError, match="UniqueName"):
        build_unique_names({"Words": [WORDS_TABLES["Words"][0]]})


TRIALS = {"patch": "0.5.5", "chaos": build_chaos(CHAOS_TABLES), "sekhemas": build_sekhemas(SEKHEMAS_TABLES)}


def _trial_names(trial, search=None):
    return [entry["name"] for entry in trial_pool(TRIALS, trial, search)["matches"]]


def test_trial_pool_gives_a_trials_whole_pool_in_the_games_order():
    assert trial_pool(TRIALS, "chaos") == {
        "patch": "0.5.5", "trial": "chaos", "total": 5, "matches": build_chaos(CHAOS_TABLES)}


def test_trial_pool_search_matches_names_texts_and_what_kind_of_entry_it_is():
    # Any case, trial included; a version's text counts, and so does a modifier's kind or an effect's category.
    assert _trial_names("Chaos", "BUFFS ON YOU") == ["Time Paradox"]
    assert _trial_names("chaos", "hazard") == ["Stormcaller Runes"]
    assert _trial_names("sekhemas", "pledges") == ["Pledge to the Powerful"]


def test_trial_pool_search_reads_a_pledges_cost_and_line_breaks_as_spaces():
    # "non-boss rooms" is only in the pledge's cost; Ghastly Scythe's text breaks before "(removed".
    assert _trial_names("sekhemas", "non-boss rooms") == ["Pledge to the Powerful"]
    assert _trial_names("sekhemas", "trial (removed") == ["Ghastly Scythe"]


def test_trial_pool_suggests_names_when_nothing_matches():
    # As item_text does: here, the one name sharing a word with the misspelling.
    assert trial_pool(TRIALS, "chaos", "Time Paradoks") == {
        "patch": "0.5.5", "trial": "chaos", "total": 0, "matches": [], "suggestions": ["Time Paradox"]}


@pytest.mark.parametrize("trial", ["sanctum", "ultimatum", ""])
def test_trial_pool_rejects_a_trial_it_doesnt_know(trial):
    with pytest.raises(ValueError, match="chaos"):
        trial_pool(TRIALS, trial)


def test_render_items_is_json_with_one_entry_per_line():
    items = {**_items(), "texts": _texts(), "chaos": build_chaos(CHAOS_TABLES),
             "sekhemas": build_sekhemas(SEKHEMAS_TABLES), "passives": build_passives(PASSIVE_TABLES),
             "gems": build_gems(GEM_TABLES), "exchange": build_exchange_names(BASE_ITEMS, TRADED),
             "uniques": build_unique_names(WORDS_TABLES)}
    text = render_items(items, "0.5.5", "repoe-fork/poe2@abc123 (game 4.5.5.2)")
    snapshot = json.loads(text)
    assert snapshot["patch"] == "0.5.5" and snapshot["source"] == "repoe-fork/poe2@abc123 (game 4.5.5.2)"
    assert {k: snapshot[k] for k in ("groups", "bases", "mods", "texts", "chaos", "sekhemas", "passives",
                                     "gems", "exchange", "uniques")} == items
    assert list(snapshot["passives"]) == list(items["passives"])  # numeric order survives the round trip
    lines = text.splitlines()
    assert sum('"side":' in line for line in lines) == len(snapshot["mods"])
    assert sum('"use":' in line for line in lines) == len(snapshot["texts"])
    assert sum('"versions":' in line for line in lines) == len(snapshot["chaos"])  # a modifier and its versions
    assert sum('"category":' in line for line in lines) == len(snapshot["sekhemas"])
    assert sum(f'"{node}": "{passive_id}"' in line
               for line in lines for node, passive_id in snapshot["passives"].items()) == len(snapshot["passives"])
    assert sum(f'"{gem_id}": "{name}"' in line
               for line in lines for gem_id, name in snapshot["gems"].items()) == len(snapshot["gems"])
    assert sum(f'"{base_id}": {json.dumps(name)}' in line
               for line in lines for base_id, name in snapshot["exchange"].items()) == len(snapshot["exchange"])
    assert sum(json.dumps(name) in line for line in lines for name in snapshot["uniques"]) == len(snapshot["uniques"])
    assert text.endswith("\n")


COMMIT = "0123abcd"
REPO = f"/repoe-fork/poe2/{COMMIT}"
EXPORT = {"mods_by_base": MODS_BY_BASE, "mods": MODS, "base_items": BASE_ITEMS, "augments": AUGMENTS,
          "game_version": "4.5.5.2"}
EXCHANGE_COMMIT = "4567cdef"
TABLES = f"/repoe-fork/dat-export/{EXCHANGE_COMMIT}/current/poe2/heuristics/csv"
# Shaped like repoe-fork/dat-export's CurrencyExchange.csv and BaseItemTypes.csv (game 4.5.5.2), trimmed: real
# rows, fewer columns. An exchange row's Item is a BaseItemTypes rownum.
EXCHANGE_CSV = (
    '"rownum","Item","Category","SubCategory","EnabledInStandardLeague","EnabledInChallengeLeague",'
    '"GoldPurchaseFee","bool_54","bool_55"\n'
    '12,3,0,0,1,1,160,"",1\n'
    '330,4436,6,41,1,1,1000,"",1\n'
    '318,4442,6,41,1,"",450,"",1\n'
)
BASE_ITEM_TYPES_CSV = (
    '"rownum","Id","Name"\n'
    '3,"Metadata/Items/Currency/CurrencyRerollRare","Chaos Orb"\n'
    '17,"Metadata/Items/Currency/CurrencyConvertToNormal","Orb of Scouring"\n'
    '4436,"Metadata/Items/Currency/OmenOnChaosPrefix","Omen of Sinistral Erasure"\n'
    '4442,"Metadata/Items/Currency/OmenOnVaalRemoveDoNothingOutcome","Omen of Corruption"\n'
)


def _transport(calls: list[str], status: int = 200) -> httpx.MockTransport:
    """GitHub's raw file host, serving both fixture exports at their commits; records each URL asked for."""
    served = {f"{REPO}/data/mods_by_base.json": MODS_BY_BASE, f"{REPO}/data/mods.json": MODS,
              f"{REPO}/data/base_items.json": BASE_ITEMS, f"{REPO}/data/augments.json": AUGMENTS,
              f"{REPO}/version.txt": "4.5.5.2\n",
              f"{TABLES}/CurrencyExchange.csv": EXCHANGE_CSV, f"{TABLES}/BaseItemTypes.csv": BASE_ITEM_TYPES_CSV}

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        if status != 200:
            return httpx.Response(status)
        body = served[request.url.path]
        return httpx.Response(200, text=body) if isinstance(body, str) else httpx.Response(200, json=body)

    return httpx.MockTransport(handler)


def test_fetch_export_reads_its_files_and_the_game_version_at_the_commit():
    calls: list[str] = []
    assert fetch_export(COMMIT, transport=_transport(calls)) == EXPORT
    assert sorted(calls) == sorted(f"https://raw.githubusercontent.com{REPO}/{path}" for path in (
        "data/mods_by_base.json", "data/mods.json", "data/base_items.json", "data/augments.json", "version.txt"))


def _rows(csv_text):
    # A table's rows as csv.DictReader reads them -- what fetch_tables returns for it.
    return list(csv.DictReader(io.StringIO(csv_text)))


EXCHANGE_TABLES = {"CurrencyExchange": _rows(EXCHANGE_CSV), "BaseItemTypes": _rows(BASE_ITEM_TYPES_CSV)}


def test_fetch_tables_reads_each_table_at_the_commit_as_rows():
    calls: list[str] = []
    tables = fetch_tables(EXCHANGE_COMMIT, ["CurrencyExchange", "BaseItemTypes"], transport=_transport(calls))
    assert tables == EXCHANGE_TABLES
    # A row is column -> text, "" when empty.
    assert tables["CurrencyExchange"][2] == {
        "rownum": "318", "Item": "4442", "Category": "6", "SubCategory": "41", "EnabledInStandardLeague": "1",
        "EnabledInChallengeLeague": "", "GoldPurchaseFee": "450", "bool_54": "", "bool_55": "1"}
    assert sorted(calls) == sorted(f"https://raw.githubusercontent.com{TABLES}/{name}.csv"
                                   for name in ("CurrencyExchange", "BaseItemTypes"))


def test_exchange_ids_are_what_the_currency_exchange_trades():
    # Every row counts: Omen of Corruption's isn't enabled in challenge leagues, but it is in Standard, so
    # the omen is in the game. Orb of Scouring has a BaseItemTypes row but no exchange row.
    assert exchange_ids(EXCHANGE_TABLES) == {
        CURRENCY + "CurrencyRerollRare", CURRENCY + "OmenOnChaosPrefix", CURRENCY + "OmenOnVaalRemoveDoNothingOutcome"}


def test_exchange_ids_refuses_a_row_it_cant_resolve():
    # An exchange row naming an item BaseItemTypes doesn't have: the export changed shape.
    rows = [*EXCHANGE_TABLES["CurrencyExchange"], {"rownum": "400", "Item": "9999"}]
    with pytest.raises(ValueError, match="BaseItemTypes row 9999"):
        exchange_ids({**EXCHANGE_TABLES, "CurrencyExchange": rows})


def _fetch_two_tables(commit, transport):
    return fetch_tables(commit, ["CurrencyExchange", "BaseItemTypes"], transport=transport)


@pytest.mark.parametrize("fetch", [fetch_export, _fetch_two_tables])
@pytest.mark.parametrize("ref", ["master", "develop", "v4.5.5", "abc12", ""])
def test_each_fetch_takes_a_pinned_commit_only(fetch, ref):
    # A branch or tag can move under you; the snapshot has to say exactly which export it came from.
    with pytest.raises(ValueError, match="commit"):
        fetch(ref, transport=_transport([]))


@pytest.mark.parametrize("fetch", [fetch_export, _fetch_two_tables])
def test_each_fetch_raises_on_an_http_error(fetch):
    with pytest.raises(RuntimeError, match="HTTP 404"):
        fetch(COMMIT, transport=_transport([], status=404))


# What main reads, made to fit together: the exchange trades Chaos Orb and Greater Essence of the Body
# (real rows, fewer columns), and the export's mods include the essence tables' modifiers.
MAIN_EXPORT = {**EXPORT, "mods": {**MODS, **ESSENCE_MODS}}
MAIN_TABLES = {
    **ESSENCE_TABLES,
    **CHAOS_TABLES,
    **SEKHEMAS_TABLES,
    **PASSIVE_TABLES,
    **WORDS_TABLES,
    "BaseItemTypes": [*ESSENCE_TABLES["BaseItemTypes"],
                      {"rownum": "3", "Id": CURRENCY + "CurrencyRerollRare", "Name": "Chaos Orb"},
                      _base("4011", "Metadata/Items/Gems/SupportGemFireInfusion", "Fire Attunement")],
    "CurrencyExchange": [{"rownum": "12", "Item": "3"}, {"rownum": "76", "Item": "111"}],
}


def _fake_fetches(monkeypatch):
    # Each fetch answers only its own commit, so swapped arguments fail; fetch_tables gives only the
    # tables asked for, so a table main forgets to ask for fails too.
    def fetch_tables(commit, names):
        assert commit == EXCHANGE_COMMIT
        return {name: MAIN_TABLES[name] for name in names}

    monkeypatch.setattr(gamedata, "fetch_export", {COMMIT: MAIN_EXPORT}.__getitem__)
    monkeypatch.setattr(gamedata, "fetch_tables", fetch_tables)


def test_main_writes_the_snapshot_as_utf8_with_lf_naming_its_sources(monkeypatch, tmp_path):
    # Written by main itself, not a shell redirect: PowerShell 5.1's `>` writes UTF-16.
    _fake_fetches(monkeypatch)
    out = tmp_path / "items_0_5_5.json"
    main(["items", COMMIT, EXCHANGE_COMMIT, "0.5.5", str(out)])
    raw = out.read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf") and b"\r\n" not in raw
    snapshot = json.loads(raw.decode("utf-8"))
    assert snapshot["patch"] == "0.5.5"
    assert snapshot["source"].startswith(
        f"repoe-fork/poe2@{COMMIT} (game 4.5.5.2), repoe-fork/dat-export@{EXCHANGE_COMMIT} ")
    assert "Rusted Greathelm" in snapshot["bases"] and "Chaos Orb" in snapshot["texts"]
    assert snapshot["texts"]["Greater Essence of the Body"]["adds"] == BODY_ADDS
    # Every augment gets its entry, traded or not: the exchange trades neither of these.
    assert snapshot["texts"]["Lesser Robust Rune"]["adds"] == ROBUST_ADDS
    assert snapshot["texts"]["Guatelitzi's Thesis"]["limit"] == "1 Ancient Augment"
    # Both trials' pools, from the same tables fetch.
    assert snapshot["chaos"][0] == TIME_PARADOX
    assert [e["name"] for e in snapshot["sekhemas"]] == [
        "Earned Honour", "Ghastly Scythe", "Iron Manacles", "Pledge to the Powerful"]
    # The Build Planner's passive ids, from the same fetch (PassiveSkills is in TABLE_NAMES).
    assert snapshot["passives"]["52"] == "passive_keystone_zealots_oath"
    # And its gem names, from BaseItemTypes.
    assert snapshot["gems"] == {"Metadata/Items/Gems/SupportGemFireInfusion": "Fire Attunement"}
    # And a name for everything the exchange trades, from the same CurrencyExchange table as the texts.
    assert snapshot["exchange"][CURRENCY + "CurrencyRerollRare"] == "Chaos Orb"
    # And every unique's name, from Words (the Build Planner's unique_name).
    assert "Bones of Ullr" in snapshot["uniques"]


@pytest.mark.parametrize("argv", [
    [],
    ["items", COMMIT, "0.5.5", "out.json"],  # the old form, before the exchange commit
    ["trees", COMMIT, EXCHANGE_COMMIT, "0.5.5", "out.json"],
])
def test_main_requires_its_arguments(argv):
    with pytest.raises(SystemExit):
        main(argv)


@pytest.mark.parametrize("patch", ["latest", "0.5", "5"])
def test_main_rejects_a_patch_that_isnt_a_version(monkeypatch, tmp_path, patch):
    # Snapshots are per patch ("0.5.5", or a hotfix like "0.5.5e"); the tool picks the newest by it.
    _fake_fetches(monkeypatch)
    with pytest.raises(SystemExit):
        main(["items", COMMIT, EXCHANGE_COMMIT, patch, str(tmp_path / "out.json")])


SNAPSHOT = {**build_items(MODS_BY_BASE, MODS, BASE_ITEMS), "patch": "0.5.5", "source": "fixture"}
WHELPLING = {"name": "of the Whelpling", "itemLevel": 1, "text": "+(6-10)% to Fire Resistance"}
TZTEOSH = {"name": "of Tzteosh", "itemLevel": 82, "text": "+(41-45)% to Fire Resistance"}


def test_mod_tiers_lists_the_matching_families_of_a_base_with_every_tier():
    # The base name matches in any case; search matches part of a tier's text.
    assert mod_tiers(SNAPSHOT, "rusted greathelm", search="fire") == {
        "base": "Rusted Greathelm",
        "patch": "0.5.5",
        "variants": [{
            "class": "Helmets",
            "requirements": {"level": 1, "str": 0, "dex": 0, "int": 0},
            "families": [{"family": "FireResistance", "side": "suffix", "tiers": [WHELPLING, TZTEOSH]}],
        }],
    }


def test_mod_tiers_search_matches_a_family_name_too():
    # "fireresistance" isn't in any tier's text ("Fire Resistance" has a space) -- only the family's name.
    families = mod_tiers(SNAPSHOT, "Rusted Greathelm", search="fireresistance")["variants"][0]["families"]
    assert [f["family"] for f in families] == ["FireResistance"]


def test_mod_tiers_without_search_lists_every_family_prefixes_first():
    families = mod_tiers(SNAPSHOT, "Rusted Greathelm")["variants"][0]["families"]
    assert [(f["side"], f["family"]) for f in families] == [("prefix", "IncreasedLife"), ("suffix", "FireResistance")]


def test_mod_tiers_says_which_tiers_can_roll_at_an_item_level():
    tiers = mod_tiers(SNAPSHOT, "Rusted Greathelm", search="fire", item_level=45)["variants"][0]["families"][0]["tiers"]
    assert tiers == [{**WHELPLING, "canRoll": True}, {**TZTEOSH, "canRoll": False}]


def test_mod_tiers_says_when_no_family_on_the_base_matches():
    # The answer to "can this roll here at all?" when it can't: the base is found, no family matches.
    out = mod_tiers(SNAPSHOT, "Rusted Greathelm", search="minion")
    assert out["base"] == "Rusted Greathelm" and out["variants"][0]["families"] == []


def test_mod_tiers_gives_each_variant_of_a_shared_name():
    variants = mod_tiers(SNAPSHOT, "Ascetic Garb")["variants"]
    assert [v["requirements"]["level"] for v in variants] == [45, 51]
    assert [[f["family"] for f in v["families"]] for v in variants] == [["FireResistance"], ["IncreasedLife"]]


def test_mod_tiers_suggests_close_names_for_an_unknown_base():
    assert mod_tiers(SNAPSHOT, "greathelm") == {
        "base": None, "patch": "0.5.5", "variants": [], "suggestions": ["Rusted Greathelm", "Soldier Greathelm"]}


def test_mod_tiers_suggests_names_sharing_words_when_none_contains_the_name():
    # An old or mistyped full name ("Expert Hunter Hood" isn't a 0.5.5 base) contains no base name, so
    # suggest by shared whole words: most shared first, then fewer words (closer), then by name. Real
    # 0.5.5 names; "Hooded" isn't the word "Hood".
    names = ["Covert Hood", "Hooded Mask", "Hunter Hood", "Lace Hood", "Runeforged Hunter Hood",
             "Runemastered Hunter Hood"]
    snapshot = {"patch": "0.5.5", "bases": {name: [] for name in names}, "groups": [], "mods": {}}
    assert mod_tiers(snapshot, "Expert HUNTER hood")["suggestions"] == [
        "Hunter Hood", "Runeforged Hunter Hood", "Runemastered Hunter Hood", "Covert Hood", "Lace Hood"]


def test_mod_tiers_suggests_nothing_when_no_name_shares_a_word():
    assert mod_tiers(SNAPSHOT, "Mirror of Kalandra")["suggestions"] == []


@pytest.mark.parametrize("level", [0, -1])
def test_mod_tiers_rejects_an_item_level_below_1(level):
    with pytest.raises(ValueError, match="item_level"):
        mod_tiers(SNAPSHOT, "Rusted Greathelm", item_level=level)


def test_top_rolls_gives_the_highest_value_each_item_level_unlocks():
    # Across every base the family rolls on: a tier's highest value is the last number in its text.
    assert top_rolls(SNAPSHOT, "IncreasedLife") == ((1, 19), (6, 29))
    assert top_rolls(SNAPSHOT, "FireResistance") == ((1, 10), (82, 45))


def test_top_rolls_keeps_only_the_levels_where_the_highest_roll_goes_up():
    # Real boots and jewel tiers, plus two made up: one tops out below what a lower level already gives (it
    # never raises the cap), one has no number to roll.
    tiers = {"JewelMovementSpeed": (1, "(1-2)% increased Movement Speed"),
             "MovementVelocity1": (1, "10% increased Movement Speed"),
             "MovementVelocity2": (16, "15% increased Movement Speed"),
             "MadeUpLowTier": (20, "(3-5)% increased Movement Speed"),
             "MadeUpNoNumber": (30, "Movement Speed cannot be slowed")}
    snapshot = {"mods": {tier: {"family": "MovementVelocity", "level": level, "text": text}
                         for tier, (level, text) in tiers.items()}}
    assert top_rolls(snapshot, "MovementVelocity") == ((1, 10), (16, 15))


def test_top_rolls_is_empty_for_a_family_no_base_rolls():
    assert top_rolls(SNAPSHOT, "MinionLife") == ()


# Rows of the committed snapshot's texts (game 4.5.5.2).
OMEN_USE ="Right click this item in your inventory to set it to be active. This item is consumed when triggered."
TEXTS = {
    "Chaos Orb": {
        "class": "StackableCurrency",
        "text": "Removes a random modifier and augments a Rare item with a new random modifier",
        "use": "Right click this item then left click a rare item to apply it."},
    "Diluted Liquid Ire": {
        "class": "StackableCurrency",
        "text": "Removes a random modifer and Augments a Rare Basic Jewel with a\nnew guaranteed Crafted modifier",
        "use": "Can be used at The Withered Willow to Instil Amulets with a Notable Passive Skill.\n"
               "Right click this item then left click a Rare Jewel to apply it."},
    "Omen of Sinistral Annulment": {
        "class": "Omen",
        "text": "While this item is active in your inventory your next\n"
                "Orb of Annulment will remove only prefix modifiers",
        "use": OMEN_USE},
    "Omen of Sinistral Erasure": {
        "class": "Omen",
        "text": "While this item is active in your inventory your next\nChaos Orb will remove only prefix modifiers",
        "use": OMEN_USE},
    "Orb of Annulment": {
        "class": "StackableCurrency",
        "text": "Removes a random modifier from an item",
        "use": "Right click this item then left click on a magic or rare item to apply it."},
    "Orb of Transmutation": {
        "class": "StackableCurrency",
        "text": "Upgrades a Normal item to a Magic item with 1 modifier",
        "use": "Right click this item then left click a normal item to apply it."},
    "Transmutation Shard": {
        "class": "StackableCurrency", "text": "", "use": "A stack of 10 shards becomes an Orb of Transmutation"},
}
TEXT_SNAPSHOT = {"patch": "0.5.5", "texts": TEXTS}


def _names(out):
    return [match["name"] for match in out["matches"]]


def test_item_text_finds_an_item_and_what_mentions_it_exact_name_first():
    # Any case. The omen's text names the orb; the orb comes first, though it sorts after the omen.
    assert item_text(TEXT_SNAPSHOT, "orb of ANNULMENT") == {
        "patch": "0.5.5",
        "total": 2,
        "matches": [{"name": "Orb of Annulment", **TEXTS["Orb of Annulment"]},
                    {"name": "Omen of Sinistral Annulment", **TEXTS["Omen of Sinistral Annulment"]}],
    }


def test_item_text_reads_line_breaks_as_spaces():
    # The game breaks "your next\nChaos Orb" for display; a search shouldn't depend on where.
    assert _names(item_text(TEXT_SNAPSHOT, "next chaos orb")) == ["Omen of Sinistral Erasure"]


def test_item_text_searches_the_directions_too():
    # Some facts live only there: where an item is used, and what shards add up to.
    assert _names(item_text(TEXT_SNAPSHOT, "instil")) == ["Diluted Liquid Ire"]
    assert _names(item_text(TEXT_SNAPSHOT, "Orb of Transmutation")) == ["Orb of Transmutation", "Transmutation Shard"]


def test_item_text_stops_at_20_matches_and_counts_them_all():
    texts = {f"Orb {i:02}": {"class": "StackableCurrency", "text": "", "use": ""} for i in range(25)}
    out = item_text({"patch": "0.5.5", "texts": texts}, "orb")
    assert out["total"] == 25 and _names(out) == [f"Orb {i:02}" for i in range(20)]


def test_item_text_suggests_names_sharing_words_when_nothing_matches():
    # Orb of Scouring is a PoE1 leftover the exchange doesn't trade. As in mod_tiers: most shared words
    # first, then fewer words -- so names sharing only "of" come last, but they do come.
    assert item_text(TEXT_SNAPSHOT, "Orb of Scouring") == {
        "patch": "0.5.5",
        "total": 0,
        "matches": [],
        "suggestions": ["Orb of Annulment", "Orb of Transmutation", "Chaos Orb", "Omen of Sinistral Annulment",
                        "Omen of Sinistral Erasure"],
    }


@pytest.mark.parametrize("search", ["", "   "])
def test_item_text_rejects_a_blank_search(search):
    # It would match every item.
    with pytest.raises(ValueError, match="search"):
        item_text(TEXT_SNAPSHOT, search)


def test_item_text_searches_what_an_essence_adds_and_where():
    essence = {"class": "StackableCurrency",
               "text": "Upgrades a Magic item to a Rare item, adding a guaranteed modifier",
               "use": "Right click this item then left click a Magic item to apply it.", "adds": BODY_ADDS}
    snapshot = {"patch": "0.5.5", "texts": {**TEXTS, "Greater Essence of the Body": essence}}
    assert item_text(snapshot, "maximum life")["matches"] == [{"name": "Greater Essence of the Body", **essence}]
    assert _names(item_text(snapshot, "boots")) == ["Greater Essence of the Body"]


def test_item_text_searches_a_runes_bonded_effects_too():
    rune = {"class": "SoulCore", "text": "Place into an empty Augment Socket in any Equipment to apply its effect to "
            "that item. Once socketed it cannot be retrieved but can be replaced by other Augment items.",
            "use": "", "adds": ROBUST_ADDS}
    snapshot = {"patch": "0.5.5", "texts": {**TEXTS, "Lesser Robust Rune": rune}}
    assert _names(item_text(snapshot, "maximum mana")) == ["Lesser Robust Rune"]


def test_newest_snapshot_picks_the_highest_patch():
    # By patch, not text: 0.5.10 is after 0.5.5, and a hotfix letter after its base patch.
    names = ["items_0_5_5.json", "items_0_5_5e.json", "items_0_5_10.json", "tree_0_5.json", "items_notes.json"]
    assert newest_snapshot(names) == "items_0_5_10.json"
    assert newest_snapshot(["items_0_5_5.json", "items_0_5_5e.json"]) == "items_0_5_5e.json"
    assert newest_snapshot(["tree_0_5.json"]) is None


def test_load_items_reads_the_committed_snapshot_once():
    items = load_items()
    assert items["patch"] == "1.0.1" and "Rusted Greathelm" in items["bases"]
    assert "Waystone (Tier 16)" in items["bases"] and "Ritual Tablet" in items["bases"]
    assert "Chaos Orb" in items["texts"] and "Orb of Scouring" not in items["texts"]  # a PoE1 leftover
    assert items["texts"]["Greater Essence of the Body"]["adds"]
    assert items["texts"]["Lesser Robust Rune"]["adds"]
    assert items["chaos"] and items["sekhemas"]
    assert items["passives"]["52"] == "passive_keystone_zealots_oath"
    assert items["exchange"]["Metadata/Items/Currency/CurrencyModValues"] == "Divine Orb"
    assert "Bones of Ullr" in items["uniques"] and "New Item" not in items["uniques"]
    assert load_items() is items


def test_the_committed_snapshot_names_every_node_of_the_tree_snapshot_for_the_build_planner():
    # A .build file names passives by PassiveSkills Id; parse_pob_code and the tree snapshot give node ids.
    assert set(load_tree_snapshot("1_0")["nodes"]) <= set(load_items()["passives"])
