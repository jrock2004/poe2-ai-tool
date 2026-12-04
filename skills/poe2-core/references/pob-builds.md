# Builds saved in Path of Building (`list_pob_builds`, `read_pob_build`)

Path of Building 2 keeps every build the player saved as a file on their PC. `list_pob_builds` lists
them; `read_pob_build` reads one into the same summary `parse_pob_code` gives for a pasted code. A
player who uses Path of Building has their character there already, so **look before asking them to
paste a code**.

## When a skill needs a PoB read

1. Call `list_pob_builds`. Each build has a `file`, `name`, `modified` (when it was last saved),
   `className`, `ascendancy`, `level` and `treeVersion`.
2. Keep the builds that fit the character being worked on: same ascendancy (or class, before it has
   one). A build with `error` couldn't be read on this PC; leave it out unless it's the only fit.
3. Offer them as choices (rule 6), the most recently saved first, each with its name, level and the
   day it was saved, and "Paste a code instead" last. One question, not one per build.
4. `read_pob_build(file=…)` the one they pick. Its `tree_spec` / `skill_set` / `item_set` work as for
   `parse_pob_code`.

None fit, or `status: "no-folder"`: carry on as before (a pasted code, a screenshot). Ask for the folder
(`folder=`) only when the player says they save builds somewhere else.

## A saved build isn't always the character

- **An import or a plan.** A file can be the player's imported character or a guide they loaded or
  planned by hand. Its name often says ("Leveling", a creator's name); when it doesn't and it matters
  (gear, resistances), ask which in the same question as the pick.
- **As old as `modified`.** An imported character is only as current as its last save: score it as a
  read from that date ("Build signals" in `confidence.md`), and suggest re-importing and saving when
  it's older than the play the answer depends on.
- **`treeVersion` behind the league's patch** (`0_4` in a 0.5 league): an older patch's build; say so
  before using its tree.

Builds are local files: the player names them by what they see in Path of Building, never by `file`.
