---
patch: 1.0.1
refreshed: 2026-12-24
---
# Farming knowledge (patch-dependent — verify against the live game)

> **Freshness stamp: researched 2026-10-03, patch 0.5.5; refreshed 2026-12-24 for patch 1.0.0 through
> 1.0.1 and its Hotfix 3 (the Conquerors of Wraeclast league, started 2026-12-11).** Mechanics shift by patch. Treat this as **best-effort, not authoritative**; if the
> player sees something different in game, trust the game and lower confidence.
>
> **Sources:** official 0.5.5 patch notes (pathofexile.com forum thread 4000864 — quoted lines below
> are verbatim) and its hotfixes through 0.5.5e (thread 4009785; checked 2026-10-05); official 1.0.0
> patch notes through 1.0.1 (pathofexile2.com community patch notes, post 683 for 1.0.0, post 24252 for
> 1.0.1; checked 2026-12-24); poe2db.tw mechanic pages (Breach, Delirium, Ritual, Expedition, Abyss). Item
> families come from **poe2scout's live category lists** (re-pulled for Conquerors of Wraeclast
> 2026-12-20), not from memory. Not used: poe2wiki
> (bot-challenge wall), game8 (blocks AI crawlers), Maxroll (license forbids AI use), and the
> currency-seller "guide" sites that dominate search results.
>
> The patch-note lines here are *changes*, so this isn't every rule: one it doesn't state is not
> researched, not "no".

This file says **how each mechanic is targeted and what its outputs are for**. It deliberately has
**no yields, drop rates, or run times** — nothing reliable reports them. Pair it with
`market_movers` for *what those outputs are worth right now*; never turn the two into "X div/hour".

## Mechanics → what they produce

| Mechanic | Target it with | poe2scout category | Output families (from live data) |
|---|---|---|---|
| Breach | Breach Tablets | `breach`, `fragments` | Catalysts (basic + Refined); Breach Splinter → Breachstone; Breachlord Sac |
| Delirium | Delirium Tablets; Grand Mirrors | `delirium`, `fragments` | Liquid emotions (Diluted → Concentrated → Potent, each with an "Ancient" variant); Simulacrum Splinter → Simulacrum |
| Ritual | Ritual Tablets | `ritual` | Omens; Idols; Raven-Touched Shard; Head of the King; Call of the Shadows; An Audience with the King (in `fragments`) |
| Expedition | Expedition Tablets; Logbooks | `expedition` | Expedition Logbook; Sagas; Flux (Thaumaturgic by level, Blazing/Chilling/Crackling/Void, Perfect); Carved / Emergent artifacts |
| Abyss | Abyss Tablets; Abyssal Ravines | `abyss` | Bones — Gnawed / Preserved / Ancient Jawbone, Rib, Collarbone; Preserved Cranium; Altered Collarbone; Gaze augments |
| Essences | (found in maps) | `essences` | Essences by tier (Lesser → Greater → Perfect, plus untiered) |
| Runes | (general drops; some from Expedition) | `runes` | Runes by tier and named runes |

## Per mechanic

**Breach.** Breach Tablets add Breaches to a map. Splinters combine into a Breachstone, which opens
a Breach domain. Catalysts add quality to rings, amulets and jewels that boosts a specific mod type —
so their prices follow which mods the crafting meta wants. 0.5.5: *"When stabilising an Unstable
Breach, it now spawns the Rare Monsters in waves of 5, instead of spawning them all at once."*

**Delirium.** Walk through a Mirror of Delirium and stay inside the expanding fog. Liquid emotions
instil notables onto amulets (and modify jewels), so their prices track which notables builds want.
300 Simulacrum Splinters make a Simulacrum, a wave encounter leading to the Delirium pinnacle boss.
0.5.5: *"The amount of maps the Delirium Fog spreads to from a Grand Mirror has been reduced to 10"*
and *"The number of Delirium Monster Packs no longer scales higher beyond 100% Deliriousness."*
0.5.5b: *"Increased the droprate of Expedition, Temple & Delirium Tablets."*
1.0: *"Simulacrum Splinter drops are no longer withheld until the end of Delirium Encounters."*

**Ritual.** Ritual Tablets add altars; killing revived monsters earns Tribute, spent on the altar's
offered rewards (rerollable, deferrable). Omens modify how other crafting currency behaves (e.g.
which side Chaos/Regal/Exalted Orbs act on), so omen prices track the crafting meta. 0.5.5e: *"Fixed a
bug where killing some specific bosses would prevent Ritual encounters from starting."* 1.0: *"The
following Ritual Omens are no longer obtainable: Omen of Chaotic Rarity, Omen of Chaotic Quantity, Omen
of Chaotic Monsters, and Omen of Chaotic Effectiveness."* — what's listed of those is old stock, so
their prices are thin and jumpy; don't read a trend into them. What Head of the King and Call of the
Shadows are for is not researched.

**Expedition.** Core (not league-only) since 0.5.5: *"Expedition Tablets can now be found in
Standard and in the new Forbidden Rites League."* Tablets add expeditions to maps; Logbooks open
larger Grand Expeditions; Sagas modify Grand Expeditions. Artifacts are traded to the Expedition
NPCs for items. 0.5.5b: *"Fixed a bug where Expedition could not spawn naturally in Endgame."* and
raised the Expedition Tablet drop rate (see Delirium). 1.0's cut to pinnacle-boss Atlas points
*"Expedition is not affected by"* (see Atlas and league).

**Abyss.** Abyss Tablets add Abysses. 0.5.5: *"Large Abyssal Ravines can now appear throughout the
Atlas. Maps found on these ravine are guaranteed to contain Abysses."* — so Abyss can be targeted by
where you map. 1.0: *"Amanamu's Void Omens now only have a chance to drop, rather than being 100%
chance. All Abyssal Omens now scale with quantity modifiers but have a lower base chance to drop."*
Bones desecrate rare items at the Well of Souls (jawbone → weapons/quivers, rib →
armour, collarbone → jewellery, cranium → jewels); their prices follow desecration crafting demand.

**Essences.** 1.0.1 on the league's Sanguar essences: *"Monsters from these essences are now stronger but
more rewarding"*, and *"2 Sanguar exclusive essences have been added"*, Essence of the Sanguar and
Bloodbound Essence (`item_text` has what they add). How often either drops is not researched.

**Fragments (not researched).** `fragments` mixes several mechanics' keys: Breach and Simulacrum
splinters (above), An Audience with the King (Ritual), and items this research could not confirm —
Crisis Fragments, the Fates, Origin Spark / Core / Cradle, Azmeri Reliquary Key, Kulemak's
Invitation. The only verified line: *"Fixed a bug where the Bring Me Your Leader Atlas Passive was
not dropping Crisis Fragments in high level areas."* 1.0: Ancient, Faded and Weathered Crisis
Fragments, Origin Cradle and Origin Spark *"no longer scale their drop chance with the increased
Waystones found in Area Tablet Modifier, but still scale with Waystone chance found on Waystones
themselves."* **Price these, don't explain them** — say the mechanic isn't in this file.

**Verisium (not researched).** poe2scout's `verisium` category (Verisium, Alloys, Starlit Ores, the
Crests) is new to this file; what targets it and what it's for weren't researched. Price, don't explain.

## Atlas and league (1.0)

- *"The Core Atlas Tree Has been completely recreated"*: 75 points fill it, and *"Points for the Core
  Atlas Tree now only come from maps with Icons in the fortress or quest objectives"* — with *"a lot
  more points available than points required"*, so most of those maps are optional.
- *"Defeating League Pinnacle Bosses now award 3 Atlas Passive Points from their relevant Atlas Passive
  Tree (previously 6), Expedition is not affected by this change."*
- **Conquerors of Wraeclast** (the 1.0 league): you build an army and take castles. Castle treasury
  rooms hold *"a new type of crafting material that lets you reforge your gear, replacing unwanted
  modifiers with random fractured modifiers"*; commanders can be given *"troops and Waystones, and
  they'll send their army to clear maps and collect the rewards."* Which poe2scout category the
  reforge material sits in is not researched.
- 1.0.1: *"Warlords in Conquerors of Wraeclast may now only be Beckoned in T15+ maps."* It also *"Reduced
  the amount of power required and consumed when running maps using the Commanders"*, and the pinnacle boss
  Sevira, Sovereign of Silas *"now drops the correct quality and quantity of loot"* and *"has 50% more
  Life"*, both to match other pinnacle fights.
- 1.0.1 made the Atlas passive Armaments of Evil *"a multichoice node, granting Tier 5 Rares dropped by
  Abyssal Monsters your choice of: 1 Desecrated Modifier, a 10% chance of 2 Desecrated Modifiers, or maximum
  sockets."*

## Decision principles (stable across patches)

- **A mechanic is worth farming for its outputs' value *and* depth.** A rising but thin output
  can't be sold at the quoted price.
- **Crafting-input prices follow the crafting meta** (catalysts, emotions, omens, bones): a new
  popular craft lifts one family and leaves the rest flat. Expect split movement within a category.
- **League phase matters.** Early in a league, outputs used for progression sell high and fall as
  supply catches up; late in a league or event, demand thins out. Conquerors of Wraeclast started
  2026-12-11.
- **Never claim a rate.** "Breach outputs are up and deep" is supportable; "Breach makes 3 div/hour"
  is not.
