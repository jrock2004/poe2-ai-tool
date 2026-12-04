---
name: poe2-map-mods
description: Say whether a Path of Exile 2 waystone is safe to run for the player's build — which of its mods hurt this character, and what each one pays — and what a precursor tablet adds to a map. Use when the player pastes a waystone or tablet, or asks "can I run this map", "is this waystone safe", "which waystone mods are dangerous for my build", "what mods should I avoid", or "what does this tablet do".
---
# poe2-map-mods

**Before any other tool call, invoke the `poe2-core` skill** with the Skill tool; its rules apply here
and aren't restated. One waystone (or tablet), one character: **which of its mods does this build
care about, and is the map worth running?** The value is the one mod that breaks this build, not a
read-out of every line.

What a mod does and what it pays come **only** from `mod_tiers` — the game's own text for each mod,
which includes the reward lines ("25% more Waystones found in Area", "10% more Pack size"). What the
character can take comes **only** from its build read. A mechanic neither of them explains (what a
curse does, how a ground effect behaves) is looked up as `poe2-core/references/sources.md` says — a
curse is a skill gem, so its poe2db page — or called "not researched". Never fill one in from memory.

## 1. Read the waystone

Get, best fidelity first: the **item text** (Ctrl+C in game, per `poe2-core/references/how-to.md`),
else a **screenshot**, else the mods as the player types them. From it, establish:

- **Its base**: "Waystone (Tier 15)", or a tablet's name ("Ritual Tablet").
- **Each mod.** Match it with `mod_tiers(base=…, search=…)` — a few distinctive words from its first
  line ("maximum Player Resistances", "Temporal Chains"). The match's `text` is the whole mod: its first
  line is what it does, and the lines after it are what it adds to the map. Quote them as written.
- A waystone rolls the mods of its **tier band** (T1–5, T6–10, T11–15, T16); their `itemLevel` is 1, so
  item level tells you nothing here.
- **A mod `mod_tiers` doesn't have** for this base (no matching family): it didn't roll as a prefix or
  suffix — corruption, for instance. Say you can't place it, quote it, and judge it only by its own
  words.
- **Corrupted?** Say so; what can still change it is a crafting question (`poe2-crafting`).

Anything inferred rather than read (a mod from a description, its numbers), say so — it lowers
confidence.

## 2. Read the character

Resolve the character via `poe2-character` (the active one, or a named override). Read its build as
`poe2-gear-upgrade` does in **"Get the character, its gear, and its targets"** — including its check
that a saved read is still current. The numbers a waystone hits:

- **Resistances** — each elemental one against its maximum, and chaos. A "maximum Player Resistances"
  mod lowers the maximum itself, so every resistance at the cap drops to the new maximum — overcap
  doesn't keep it up. Say where each one ends, with the numbers.
- **Life, energy shield, and how it recovers** (regeneration, leech, flasks, energy-shield recharge) —
  for mods that cut recovery, flask charges, or cooldowns.
- **What its damage is** (element, minions, attacks or spells) — for mods that give monsters
  resistances, armour, evasion or energy shield.
- **How it avoids damage** (armour, evasion, block) — for mods that break armour, add accuracy, or
  penetrate resistances.

No build read and the player can't give one: judge each mod by its text alone, and say that the answer
would change with their resistances and recovery.

## 3. Judge each mod

For every mod, one of:

- **Dangerous for this build** — only when the mod's text **and** a number from step 2 both show it:
  "-8% maximum resistances puts your capped fire, cold and lightning at 67%, with 640 life". Name the
  numbers.
- **A nuisance** — it costs the build something it can live with: say what.
- **Doesn't touch this build** — e.g. a monster-armour mod on a build whose damage isn't hits.

Don't rank a mod as dangerous because it's dangerous in general. Curses, ground effects, and recovery
cuts get the same test: what the mod does, looked up if the text doesn't say, against what this build
has. Then what each mod pays, its reward lines as its text gives them. Don't total them across mods —
how the game combines them isn't researched.

## 4. Verdict

Lead with it, in one line:

- **Run it** — nothing dangerous for this build.
- **Run it, but** — name the one mod to play around, and how (stay out of the burning ground; use a
  flask before the boss).
- **Don't run it** — a dangerous mod. Say which, and what in the build would have to change to run it,
  or what to do with the waystone instead. Changing its mods is a crafting question
  (`poe2-crafting`); selling it, a price check (`poe2-price-check`).

Then the mod-by-mod list (dangerous first), and confidence.

## Tablets

A tablet's mods add to maps — more of a mechanic, more pack size, more rarity — and its pool is the
tablet's own (`mod_tiers` with the tablet's name). Read each mod as in §1 and say what it adds, in its
words. Mods that make monsters stronger get the §3 test like a waystone's. "Which tablet should I use?"
is a farming question: say what each one adds, then hand the choice of mechanic to
`poe2-meta-strategy`. How tablets are placed on the Atlas is not covered here — say "not researched"
rather than guess.

## "Which mods should I never run?"

No waystone in hand: ask which tier the player runs, as a choice of the four bands, then call
`mod_tiers` for one waystone of that band ("Waystone (Tier 15)") and apply §3 to every mod in it.
Answer with the few that are dangerous for this build, each with its number from §2, and say the rest
are safe for it. A search string that hides those waystones in the stash isn't built yet — say so if
they ask.

## Confidence (per `poe2-core/references/confidence.md`)

- **High** — the waystone read from its item text or a clear screenshot, every mod matched in
  `mod_tiers` on the live patch, and a current build read ("Build signals").
- **Medium** — a saved build read the player hasn't confirmed, a mod you couldn't match, or the
  snapshot's `patch` behind the live one.
- **Low** — mods only described, or no build read. Name the one thing that would raise it (the
  waystone's item text, or a fresh Path of Building import).

## Guardrails

- **A mod is dangerous for a reason you can show** — its text, and a number from the build.
- **Quote mod text; never invent a value** or a reward line it doesn't have. No drop rates, "X per
  hour", or odds.
- **Look up what the text doesn't explain**, or say "not researched".
- Never buy, list, or whisper.
