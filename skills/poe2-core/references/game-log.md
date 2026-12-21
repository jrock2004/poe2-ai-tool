# The game log (`game_log`)

The game writes a log of what the player does as they play. `game_log` reads it and returns facts:
where the player is, the last character it saw level up, and each recent play session's areas, map runs,
level-ups, deaths and quest rewards. Read it **before asking the player** for their level, act or
recent progress: when the log answers, don't ask.

## What it can and can't tell

| It says | It can't say |
|---|---|
| The area the player last entered: name, `areaId`, `areaLevel` (the monster level there) | Who is logged in right now: login names no character |
| A character's name, class and level, **each time it levels up** | Skills used, kills, loot, damage |
| Each death: who, when, where | What killed them |
| Points the game announced ("You have received 2 Passive Skill Points.", "… 2 Weapon Set Passive Skill Points.", atlas and Genesis Tree points) | Which campaign rewards were taken: from 1.0 they are passive-tree nodes, and the log names none of them. Anything before `coveredFrom` (only the log's end is read; players also delete it) |
| Each map run: which map, its area level, how many times they went in, minutes inside, deaths there | Whether a map was finished, or which league mechanics were run in it (Ritual, Expedition, Breach…) |

- **`class` is the ascendancy once the character has one**: a Witch's level-ups read "Witch" until they
  ascend and "Lich" after.
- **Area ids** seen so far: `G<n>_…` is Act n of the campaign, 1 to 6 (`G1_2` Clearfell, `G2_4_1` Keth,
  `G5_1` Oriath Harbour), its town `G<n>_town`; `P<n>_…` an Interlude, in a log from before 1.0 (1.0
  removed the Interludes); `Hideout…` a hideout (always area level 65, whatever the
  character's level); `Sanctum_…` the Trial of the Sekhemas; `Map<Name>` a map (`MapFlotsam`). An id you don't
  recognise is "an area I can't place", not a guess.
- A town's `areaLevel` is the level of the act's highest area, not the character's.

## Is it this character?

`current.character` is the last character that levelled up, and its `at` says when. Use its level only
for the character being worked on (same name), and only while it's still true:

- **Trust it** when it levelled during the newest session (`at` after that session's `start`).
- **Confirm it** when a session that `startedBy: "launch"` began after its `at`: the player may have
  logged into another character since. One line with choices: "Your game last saw **Name** at level 22
  (Lich), on <date>. Still playing them?"
- A Path of Building code or screenshot newer than the log's `at` wins over the log.
- A roster character that isn't the active one, levelling in the newest session: say so and offer to
  switch the active character (`poe2-character`). Never switch on the log alone.

## Rewards

From 1.0, a session's `rewards` are only points: a skill-point book gives "You have received 2 Passive
Skill Points." and "You have received 2 Weapon Set Passive Skill Points." together, and the atlas and
Genesis Tree give their own. The campaign's stat rewards (`campaign_rewards`: resistances, spirit,
life) are free passive-tree nodes, and the log never mentions one — so it can't say whether one was
taken; a character-import PoB code can (`campaignRewards`). A log from before 1.0 may still name them
("+10% to Cold Resistance"): such a line for this character means that reward was taken then. Only a
level-up or death names a character, so a "You have received …" line belongs to whoever played that
session (`character`).

## When it comes back empty

- **`status: "no-log"`** — not found (or not on this machine). Carry on without it. Ask for the folder
  only when the log is what the question needs ("how many times did I die last night?"), with
  `how-to.md` → "Find the game's install folder", then call again with `folder=`.
- **`englishText: false`** — the game runs in another language, and level-ups, deaths and rewards are
  only read in English: they come back empty. Say the log can't show them, not that none happened.
- **No `current.character`** — nothing levelled up in what was read. Ask, as before.

## Map runs

A session's `maps` lists its map runs, oldest first: `area`, `areaLevel`, `entries`, `minutes`, `deaths`.
`entries` is 1 plus each time the player went back in through a portal, so `entries - 1` is portals used.
`minutes` is time inside the map, not counting the hideout trips in between. Use these; don't count maps
from `areas` yourself.

- **A run isn't a finished map.** Nothing in the log says a map was completed; a run only ends when
  another map opens or the session does. Say "ran", never "cleared".
- **No mechanics.** What they did inside (Ritual, Expedition, Breach, bosses) isn't logged. Ask if the
  answer needs it; never infer it from the map or from NPC lines.
- **Deaths per map** are what the log shows of risk: several in one map is worth pointing out, but what
  killed them isn't logged.
