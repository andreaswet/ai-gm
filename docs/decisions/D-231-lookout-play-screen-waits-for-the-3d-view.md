# D-231 · Play screen: Lookout is the direction, built once the 3D view runs in Play

**Date:** 2026-12-23

**Decision:**
- **Direction.** The play screen will follow the "Lookout" concept: you see the world from where your character stands, on the 3D world map, with a compass along the top and tappable tags on what you can see that ask the GM about it ("?" questions, D-223). In a fight the view tilts down over the 3D board (D-230). Its flat parts are a dark night look and a light fog-day look, Eczar, Literata and Barlow Semi Condensed type, a crew plate of round portraits with an HP ring, and a place header of a name plus one quiet line.
- **When.** Lookout is built in one go once the Godot client runs inside Play (D-230). Until then the play page keeps the leather book of D-190, and nobody restyles it toward Lookout piece by piece.
- **Mockups.** Round two of the concepts, row "Lookout", in the project files under `prototypes/pirate-ui-round2-2026-12-23/` (pictures, and the mockup sources under `source/`). They are a direction, not a spec: the build gets its own plan from the `ui-ux` agent (D-132).

**Why:** Andreas compared three map-led concepts on 2026-12-23 and said Lookout "captures the visual direction I'm aiming for", a tactics game in 3D seen from above. Asked whether Lookout's look should replace the book now, he chose to wait for the 3D view: the look without its 3D view would be half the screen. This rules out the Chart Table and Dead Reckoning layouts and a restyle of Play before the 3D client is in it. D-190 stays accepted until the Lookout build supersedes it.

**Status:** accepted; when it is built amended by D-262, its type and colours by D-322
