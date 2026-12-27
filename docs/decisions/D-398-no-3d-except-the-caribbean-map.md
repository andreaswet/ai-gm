# D-398 · No 3D except the Caribbean map: the game is played in the browser

**Date:** 2026-12-26

**Supersedes:** D-214, D-235, D-240, D-265, D-322 (what it says of the 3D world; its look for the pages stays), D-323, D-324, D-325, D-326, D-347, D-348, D-351, D-353, D-359, D-362, D-377, D-384, D-385, D-386, D-387, D-388, D-389, D-390, D-391, D-392, D-393, D-394 and D-395. **Amends:** D-236 and D-259 (the 3D view and its page go; the map maker, the grid, and presses settled at once stay), D-254 (the fight data feeds the page only) and D-354 (the flat board and the map fill the world, for good).

**Decision:** Andreas wrote on 2026-12-26: "I don't want to do this 3D stuff anymore, can you use Git to make me not have to deal with this?" On 2026-12-27 he added: "I want you to keep the 3D map of the Caribbean we started on."
- **The 3D view, the desktop program and the tools that made 3D characters are out of the repository.** Nobody builds, reviews or plans 3D work, apart from the Caribbean map.
- **The game is the web app.** Fights on land are played on the flat board on the Play page, in both games. Sea fights, the map and every other page are as they were.
- **The 3D map of the Caribbean is kept.** D-213, D-215, D-216, D-217 and D-229 still hold for it. It was never in the game or in this repository: so far it is New Providence and Nassau's waters on a test page of its own, and its files are in the project's shared folder, under `caribbean-map/`. Bringing it into the game is a task of its own, and starts when Andreas asks for it.
- **Nothing in the rules changes.** Heights, floors, walls, sight, reach and the chance to hit are worked out by code as before, and running campaigns go on.

**How we read it** (easy to change): the move to a desktop program was made for the 3D view, so it stops too.

**Bringing it back:** the last version with all of it is commit `7eb18b3`. The unfinished desktop play screen is commit `a76b712`, the head of pull request #1270. Reverting the pull request that added this file puts the merged part back. Models and pictures were never in the repository.

**Why:** the 3D work took most of the time and decisions, and Andreas doesn't want it. The core loop (D-396) can be played and judged without it. This rules out new 3D assets, shaders and engines for anything but the Caribbean map, and holding a feature back until a 3D view can show it.

**Status:** accepted
