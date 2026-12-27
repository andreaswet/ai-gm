# D-213 · Caribbean map: Godot for the map, Blender for the models

**Date:** 2026-12-22

**Decision:**
- **Engine.** The 3D Caribbean world map is built in Godot (version 4, web export, the Compatibility renderer), as in the Misty Vale Godot trial.
- **Models.** Terrain bakes, hero models and kits of parts are made in Blender, by our own scripts and by the outside modeller, and delivered as glTF files checked against a size and budget brief.
- **The map only draws.** As with any map, the game engine keeps positions and decides every outcome (golden rules 1, 4 and 7). The map client is told what to show and decides nothing.
- **Look and grid** follow D-212.
- **Not decided here:** how the Godot map sits inside the web app's Map tab, how regions load on demand, and whether the Misty Vale map also moves to Godot.

**Why:** Andreas chose Godot and Blender on 2026-12-22, after the Misty Vale trial built the same map in both Godot and three.js. The Misty Vale Godot map, its Blender bake scripts and the outside modeller's Blender workflow already exist, so the Caribbean map reuses them. This rules out drawing the Caribbean map's models by code in three.js.

**Conflicts and risks:**
- The three.js map in open PR #796 chose three.js with no model files and named Godot's heavy web export as the reason to rule it out. That still holds for the Misty Vale map in that PR. This decision applies to the Caribbean map only, until Andreas decides otherwise.
- In the trial, the Godot web build was about 24 MB gzipped against about 0.5 MB for three.js, and slower under software rendering. A map about eight times the Misty Vale's area therefore has to load in regions. Loading extra files in a Godot web export has mixed reports and must be tested before any region is built.

**Status:** accepted; D-398 keeps the Caribbean map as the only 3D work
