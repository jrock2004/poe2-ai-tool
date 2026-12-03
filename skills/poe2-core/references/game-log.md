# The game log (`game_log`)

The game writes a log of what the player does as they play. `game_log` reads it and returns facts:
where the player is, the last character it saw level up, and each recent play session's areas,
level-ups, deaths and quest rewards. Read it **before asking the player** for their level, act or
recent progress: when the log answers, don't ask.

## What it can and can't tell

| It says | It can't say |
|---|---|
| The area the player last entered: name, `areaId`, `areaLevel` (the monster level there) | Who is logged in right now: login names no character |
| A character's name, class and level, **each time it levels up** | Skills used, kills, loot, damage |
| Each death: who, when, where | What killed them |
| Quest rewards as the game announced them ("+10% to Cold Resistance", "2 Passive Skill Points") | Anything before `coveredFrom` (only the log's end is read; players also delete it) |

- **`class` is the ascendancy once the character has one**: a Witch's level-ups read "Witch" until they
  ascend and "Lich" after.
- **Area ids** seen so far: `G<n>_…` is Act n of the campaign (`G1_2` Clearfell, `G2_4_1` Keth), its
  town `G<n>_town`; `P<n>_…` an Interlude; `Hideout…` a hideout (always area level 65, whatever the
  character's level); `Sanctum_…` the Trial of the Sekhemas. Map areas haven't been seen yet, so an id
  you don't recognise is "an area I can't place", not a guess.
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

A fixed campaign reward (`campaign_rewards`) whose text appears in a session's `rewards` for this
character was taken. A reward missing from the log is **not** proof it was missed: it may predate
`coveredFrom`, or come from a log the player deleted. Only a level-up or death names a character, so a
"You have received …" line belongs to whoever played that session (`character`).

## When it comes back empty

- **`status: "no-log"`** — not found (or not on this machine). Carry on without it. Ask for the folder
  only when the log is what the question needs ("how many times did I die last night?"), with
  `how-to.md` → "Find the game's install folder", then call again with `folder=`.
- **`englishText: false`** — the game runs in another language, and level-ups, deaths and rewards are
  only read in English: they come back empty. Say the log can't show them, not that none happened.
- **No `current.character`** — nothing levelled up in what was read. Ask, as before.

Map runs aren't counted yet. Don't count maps from area entries yourself.
