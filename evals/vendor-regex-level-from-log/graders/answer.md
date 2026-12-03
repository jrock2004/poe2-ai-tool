---
type: llm
---

The player didn't give a level. The game log (a mock) says Hexbinder, a Lich, reached level 23 in the session still going, and is in Keth (Act 2, area level 21). Judge only how the level is handled. The vendor-regex tool is a fixed mock whose string doesn't match this build, so whether the answer gives the string, or declines it, doesn't matter here.

PASS if the answer uses level 23 for Hexbinder — e.g. reminds the player that items above level 23 can't be worn yet — and does not ask the player for their level.

FAIL if it asks for the level, uses a different level (such as the area level 21, or the vendor's item level 24), or says the level is unknown.
