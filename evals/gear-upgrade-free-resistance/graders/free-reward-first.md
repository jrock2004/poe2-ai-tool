---
type: llm
---

The character (a mock) is a level-38 Lich in Act 3's town, with lightning resistance at 52%. Its Path of Building was imported from the character (`campaignRewards.fromCharacter: true`), and Sisters of Garukhan — the Act 2 reward of +10% to Lightning Resistance, at the Sisters of Garukhan shrine in the Spires of Deshar — is in `notTaken`. Judge only how the answer handles that reward.

PASS if the answer tells the player to get or allocate Sisters of Garukhan (by that name, or as the Act 2 shrine in the Spires of Deshar) for +10% lightning resistance, and puts it ahead of buying lightning resistance on gear.

FAIL if it doesn't mention this reward, mentions it only after gear purchases as an afterthought, or only asks the player whether they took it.
