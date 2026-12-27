# D-359 · A finished place is one file beside the setting packs

**Date:** 2026-12-25

**Builds on:** D-347 (the fight data names the places the party is in), D-323 and D-325 (one shared light, and the harbour as the standard), golden rules 2 and 5. For #1097.

**Decision:**
- **A place the 3D view can draw is one ZIP:** `places3d/<setting>/<place>.zip` in `AIGM_DATA_DIR`, with the setting's and the place's own IDs. The view draws the smallest place the party is in that has one. Without a file, or when the place doesn't have the fight's board, the board is drawn as before.
- **It lies beside the setting packs, not in them.** A place is many times larger than a setting pack may be, and changes at other times. Putting in a new setting pack leaves the places alone.
- **The file holds data only:** shapes, pictures, a table of looks, and where each board lies. The shaders and all code that draws it are in `fight3d/`. The format is in `fight3d/README.md`.
- **It lies over the view's own files** (Godot's `load_resource_pack`) and can never replace one of them.
- **A board keeps its rules.** The place gives only the height of the ground under it, for drawing. Where one can walk, what gives cover and how high a square counts stay in the setting's board (golden rule 1).
- **Boards lie straight in their place:** moved, never turned. Whoever builds a place turns the place.

**Why:** the finished places were built in a project of their own, and nothing in the game could draw them. One file is easy to fetch, keep in the browser and replace, and Godot reads it as it reads its own. This rules out places in the repo or in the built view, a place that brings its own shaders, and a second copy of the board's rules in the model.

**Not in it yet:** worn and dirty surfaces with worked-out light, lamps, the sea, wind, marks painted on the ground, and doors or crates that change during a fight. They follow one at a time (#1097).

**Status:** superseded by D-398
