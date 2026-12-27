# D-353 · One set of moves for every 3D character, chosen by its setting

**Date:** 2026-12-25

**Decision:**
- **Every new 3D character gets the shared moves of skill version 1.3.0:** first and last steps, turns, drawing and putting up, parrying, being hit, falling dead, and the tools behind them.
- **The setting chooses between two sets,** in its style file (`"moves"` in `.claude/skills/character-3d/config/styles/`). *Grounded* is for grim settings such as the pirates: short practised cuts, a heavy blow with the whole weight, a slow fall. *Lively* is for cheerful ones such as Dragonbane.
- **A character that players see often may have ways of its own,** in a `moves.py` beside its recipe.
- **The game plays the moves with `godot/actor.gd` and `godot/pose.gd`.** They keep feet on the ground, mix one move into the next and bring everyone back to the middle of their own square.

**Why:** Andreas said "Yes, for every new character" on 25 December 2026, after a duel film with the test captain and two rounds with independent critics. Earlier he had found the lively moves too cartoonish for the pirates, which is why there are two sets.

**Still open:** the grounded set has no shot and no spell of its own and nothing for two-handed weapons, so those moves stay lively. How the hand closes round a leaning sword has to be looked at on the first character of the real game.

**Status:** superseded by D-398
