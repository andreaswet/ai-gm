# D-214 · The Misty Vale map uses Godot too

**Date:** 2026-12-22

**Extends:** D-213, which chose Godot and Blender for the Caribbean map and left the Misty Vale open.

**Decision:**
- **One map system.** The 3D Misty Vale map is the Godot map from the Misty Vale trial, built the same way as D-213 sets out for the Caribbean map: Godot 4 web export, models from Blender as glTF.
- **The three.js map is not merged.** PR #796, which drew the Misty Vale by code in three.js, is closed without merging. Its branch `claude/project-thread-35c3or` is kept. The decision file that PR carried was never accepted and does not exist.
- **The map only draws,** as in D-213: the game keeps positions and decides every outcome.
- **Not decided here:** how a Godot map sits inside the web app's Map tab. Until that is built, the Map tab keeps the flat picture with dots (D-030, D-130).

**Why:** Asked on 2026-12-22 whether the Misty Vale should use Godot too, Andreas answered that the Misty Vale map already uses Godot. Two map systems would mean two sets of models, lighting and Map tab code to keep working. This rules out a second, code-drawn renderer for the Misty Vale.

**Costs and risks:**
- The trial's Godot web build was about 24 MB gzipped against about 0.5 MB for three.js. Players download that before the map shows.
- The three.js map measured 40 to 50 frames a second on an iPhone 13. The Godot map has no phone measurement on record yet and needs one before it replaces the picture.
- The closed PR also held work that is not tied to three.js and may be worth lifting from its branch when the Godot map is put into the Map tab: the Map tab layout around the map (place names over the map, a places list as the keyboard route, full screen, the picture as the fallback), which passed the `ui-ux` check (D-132).

**Status:** accepted; partly superseded by D-234 (the phone measurement)
