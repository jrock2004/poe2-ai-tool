# "How do I get that for you?" — player how-tos

Short, current, click-by-click. Surface a one-line version as a hint on any ask; give the full steps
when the player asks "how?". The game's and Path of Building's UI shift per patch — keep these current
(`CONTRIBUTING.md` step 5).

## Get your character into Path of Building (PoB) and copy its code
The best way to read your build: Path of Building imports your real character — gear, skills, passive
tree — and the code it gives you holds all of it.

1. Don't have it? Download **Path of Building Community (PoE2)** from
   github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2/releases and install it.
2. Open it and click **New** to start a build for this character.
3. Open the **Import/Export Build** tab. Under **Character Import**, click **Authorize with Path of
   Exile**: your browser opens to sign in to Path of Exile and let Path of Building see your
   characters. You do this once. (Path of Building is an app GGG approved; the assistant never sees
   your login.)
4. Choose the realm **PoE2**, click **Start**, and pick your character from the list.
5. Click **Passive Tree and Jewels** (confirm with **Import** if it asks), then **Items and Skills**.
6. Under **Build Sharing**, click **Generate**, then **Copy**, and paste the code here. Use Copy, not
   Share — Share turns the code into a link that can't be read here.

On the same PC as the assistant, you can skip step 6: **Save** the build in Path of Building and the
assistant can read it from there.

After an upgrade, re-import into the same build: steps 3–6 (you stay signed in). Tick **Delete
equipment** and **Delete skills** first, so old gear and gems don't linger.

Only have a `pobb.in` link (someone else's build)? The link itself can't be read — open it, copy the
build code from the page, and paste that.

## Copy a build from Solved Exile
Solved Exile (app.solvedexile.com) is a build planner in the browser, with nothing to install. Its code
works here, but it leaves out your resistances, life, energy shield and DPS, and which campaign rewards
you took. For gear advice on your own character, Path of Building (above) reads more.

- **A build someone shared**: open the link, click **Copy code** at the top, and paste the code here. The
  link itself can't be read.
- **Your own character**: click **Import my character**, sign in to Path of Exile and pick your
  character. Then copy its build code (not the share link) and paste it here.

## Copy an item from in-game
1. Hover the item so its tooltip shows.
2. Press **Ctrl+C**. This copies the full item text.
3. Paste it here.

## Screenshot a currency / crafting tab
1. Open your stash, click the **Currency** (or Crafting) tab.
2. Screenshot just that tab area (whole window is fine too).
3. Drop the image in the chat. Repeat per tab; each tab is tracked separately.

## Screenshot your character / gear
For when you don't use Path of Building. It reads less than an import: item mods only show where you
hover.
1. Open your **Character** panel (default **C**) to show equipped gear; the inventory panel (**I**)
   works too. Hover a piece to show its full tooltip if you want that item read precisely.
2. Screenshot the panel (whole window is fine).
3. Drop it in the chat.

## Find the game's install folder
Only needed when the assistant can't find the game's log by itself (Windows).
- **Steam:** in your Library, right-click **Path of Exile 2** → **Manage** → **Browse local files**.
- **Standalone client:** right-click the game's shortcut → **Open file location**.

Click the folder window's address bar, copy the path, and paste it here.

## Find a build guide
Paste a link from Mobalytics or poe-vault, or the build's PoB code. For Maxroll, paste the guide's PoB
code — Maxroll doesn't allow AI tools to read its pages. If a guide won't load, its PoB code always
works.

## Use a loot filter
A loot filter hides junk drops and makes the good ones stand out. The popular ones are free.
1. On **pathofexile.com**, sign in, open **Item Filters → Popular**, and set **Game Type** to **PoE2**
   (it starts on PoE1).
2. Pick one — the most-followed are at the top. Stricter filters hide more: start with a regular or
   semi-strict one, and go stricter when drops get noisy.
3. Click its name, then **Follow**.
4. In game, open **Options**, go to the **Game** tab, and under **Guidance** set **Item Filter** to the
   filter you followed.

## Follow a build guide in game (Build Planner)
PoE2's Build Planner shows a guide's plan inside the game, on your passive tree. You can't make a plan
in the game itself — it comes from outside, one of three ways:
- **Subscribe:** if the guide has a Build Planner version on pathofexile2.com, sign in and subscribe. It
  shows up in game on PC and console, and updates when the author updates the guide.
- **From the guide's PoB code** (PC): ask the assistant to put the guide in your Build Planner. It writes
  one plan per stage of the guide, numbered in order, and updates them when the guide changes.
- **A `.build` file** (PC): unzip it if needed and put it in this folder; the game picks it up while
  running: `Documents\My Games\Path of Exile 2\BuildPlanner` (with OneDrive, Documents may be inside
  your OneDrive folder).

To see it: press **P** to open the passive tree, click the **Build Planner** icon in the top-left
corner, and pick the plan from its list. Hover a plan's name for its stage and when it was written. The
guide's notes show on your gems in the **Gemcutting** window, and on your gear slots. To remove plans, ask
the assistant, or delete their `.build` files from that folder.
