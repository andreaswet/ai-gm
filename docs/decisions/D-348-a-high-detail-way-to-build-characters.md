# D-348 · A second, high-detail way to build 3D characters

**Date:** 2026-12-25

**Amends:** D-235's limits, for characters built this way only. Everything else in D-235 stays.

**Decision:**
- **Characters of a setting with painted surfaces and real light (D-320, D-322) are built the high-detail painted way** (`.claude/skills/character-3d/references/painted.md`). True shapes carry the light. Colour is laid on in brush strokes that follow the form.
- **Limits of this way:** up to 500,000 triangles close up, four materials and texture pages of 4096 on a desktop. Godot makes the lighter versions for distance itself.
- **Every such character also has a light copy for the browser** from the same recipe: at most 100,000 triangles and pages of 1024.
- **D-236's limit for a whole fight stays** (3 million triangles in a browser). Twenty light copies take 2.0 million at the usual distance of 27 metres and 4.3 million at 14 metres. So this way is for figures that are seen close up. Ordinary enemies share one body with other clothes and colours.
- **At most 100 bones, one skeleton and shared moves stay,** so that every move fits every character. Eyes, loose hair and sash ends get bones of their own within that number.
- **The older way stays** for settings that ask for drawn folds and cel shading, such as Dragonbane, with its limits of 30,000 triangles and one material.
- **The pirate captain is the example, not a character of the game.** His recipe stays in the skill to copy from.

**Why:** Andreas asked for the most detail we can reach ("Performance isn't an issue", 2026-12-24), approved the new way of building ("Yes, use it") and chose the painted sheet as the measure. The old limits made faces, hair and cloth look painted on. The game must still run in a browser, which is what the light copy is for. Speed on a real graphics card has not been measured yet. If it is too slow there, the light copy gets smaller before anything else does.

**Status:** accepted; amended by D-393 (not a browser project anymore)
