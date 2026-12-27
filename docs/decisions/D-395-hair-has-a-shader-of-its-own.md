# D-395 · Hair has a shader of its own, and the whole game gets finer edges and shadows

**Date:** 2026-12-26

**Decision:** Andreas saw the heroine with the new hair shader beside the old one, by day, at dusk and by night, and chose "Yes, as in the pictures".
- **Long hair on the desktop renderer is drawn by `fight3d/light/hair.gdshader`.** It is used for a see-through material whose name ends in `_hair`. Light runs across the hair in bands and comes through thin hair from behind. The colours stay the painted ones, and the light is the game's own (D-323).
- **The model brings what the shader reads:** clean alpha, a surface picture with a roughness for each hair, and normals that point outward. `fight3d/README.md` lists it.
- **The whole game uses fourfold edge smoothing and shadow quality 4.** Before, it was twofold and 3. Thin hair needs the first, and the second takes away fine dots in the shadows on skin and hair.
- **The web build keeps its old values and the plainer hair** (D-393).

**Why:** The shader before treated hair like any other surface: no shine across it, loose hair about a third too full from a distance, and an olive tint by night. Fourfold smoothing also lets the edge of a hair be partly see-through, so don't lower it for speed without new pictures and Andreas's yes (D-385). What the two settings cost on a real graphics card hasn't been measured. If the target PC (D-384) can't carry them, that is a new question for Andreas.

**Status:** superseded by D-398
