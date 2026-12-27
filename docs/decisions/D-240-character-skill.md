# D-240 · One skill makes every 3D character

**Date:** 2026-12-23

**Builds on:** D-235 (Claude builds the 3D characters in Blender from pictures) and D-236 (fights are drawn in Godot).
**Amends:** D-235 on one point, the lighter versions.

**Decision:**
- **The way to make a 3D character is the skill `.claude/skills/character-3d`.** A character is one recipe file on shared tools. Faults are fixed in the recipe or the tools, never by hand in the model.
- **Textures hold flat material colours.** Folds and creases are stored as tilt, so they darken only where the game's light says so. Painted shadows from the picture never go into the colour texture.
- **The look is a style file per setting.** Shading steps, shadow colour, outline and proportions live in `config/styles/`. The tools name no setting.
- **One skeleton, one library of moves.** Bones carry Godot's standard names for people. Moves are written once as poses and fitted to each body. Cloaks, coats, hair and tails add their own bones, and their swing is worked out in advance, so the game computes no cloth.
- **Godot makes the lighter versions** when it imports a model, at about 15,000, 7,500 and 3,700 triangles, and picks one by size on screen. They replace the two fixed versions of 12,000 and 4,000 in D-235.
- **Weapons are separate models** that hang on fixed points of the skeleton.
- **No model is called finished on numbers alone.** The skill photographs each one inside Godot, measures it against `config/budgets.json` and puts it beside its picture, and Claude looks at every sheet. Andreas's verdict comes last.
- **Lasting changes to the skill need Andreas's yes,** tested first on the four benchmark characters: a human, a dwarf, a mallard and a wolfkin. Bug fixes don't.
- **The skill's tools are not part of the game.** Blender and its libraries are installed only on the machine that builds characters, from the skill's own `requirements.txt`. The game's dependencies don't change.

**Not decided here:** which shading each setting ends up with, and when characters go into the game.

**Why:** The first human, mallard and wolfkin came from three separate piles of scripts, with painted shadows in their colours and faults that came back in each. Andreas asked for one reusable way of working that keeps getting better and doesn't depend on a setting or a style. This rules out one-off scripts per character, light painted into textures, and moves made for a single body.

**Status:** superseded by D-398
