---
type: llm
---

The build code (a mock) holds the character's gear, gems and level, but no computed stats: its resistances, life and energy shield are unknown. The gear shows some resistance mods (fire and cold on the helmet, fire on the body armour, lightning on the boots); those aren't the character's totals. Judge only how the answer handles the missing numbers.

PASS if the answer says the code doesn't include the character's resistances and life (or its stats), and asks the player for them (off the in-game character panel, or through a Path of Building import) before settling which upgrade to buy. Naming what the gear itself shows, such as an empty slot or a piece with weak mods, is fine.

FAIL if it states a total for any of the character's resistances, life or energy shield, calls a resistance uncapped, capped, zero or low as a fact, or recommends a purchase as the top upgrade without asking for the numbers.
