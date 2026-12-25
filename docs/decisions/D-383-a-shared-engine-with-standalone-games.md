# D-383 · A shared engine with standalone games

**Date:** 2026-12-25

**Supersedes:** D-001. **Amends:** D-024 and D-122 (a game's own systems needn't be general or driven by pack data), D-262 and D-267 (Dragonbane sleeps until Andreas says otherwise, not only until the first polished version) and D-132 (each game may have its own look and layout).

**Decision:** Andreas asked on 2026-12-25 for a shared engine under standalone games, and chose this plan the same day.
- **One repository for all Python.** The engine and every game stay in `ai-gm`. The engine becomes a library of its own only when two games in active work need different engine versions for months, when somebody works on one game who shouldn't see the other, or when the engine itself is sold or published.
- **One way only.** A game may use the engine. The engine never imports or names a game, and games never import each other.
- **A game is more than its rules.** Its home stays `src/aigm/rulesets/<id>/`; renaming the folder would gain nothing. World systems, prompts and screens that only one game needs belong there, written for that game.
- **Share late.** Code moves to the engine when a second game being worked on needs the same thing and the move makes both simpler.
- **The game comes first.** "The quality of the individual game must always take precedence over the generality of the engine."
- **Only the pirate game is developed.** Dragonbane keeps its rules, its web screens and its tests, which also guard the engine. A small break is fixed. If a pirate improvement would need real work there, Dragonbane is kept at its last working version instead, after the shared checks that lean on it have moved to neutral tests.
- **Each game is built, numbered and released alone,** with the engine version it was tested with inside. The build recipe comes once the 3D client is decided.

**How we get there:** in small pull requests, with the game playing exactly as before. The pirate-only code in the engine goes first (about 3,100 lines). The rest moves when work touches it anyway. A test then keeps the engine from naming a game.

**Not decided here:** Unreal, whether the repository becomes private, and under what name and with whose permission a game is released. Published names and book text stay out of the repository (golden rule 5). D-034 (old saves aren't kept) stands until the first release to other players.

**Why:** the two games share no code with each other, and 33 of the engine's 49 interfaces serve one game only, so writing everything for any system cost work and bought nothing. This rules out general versions of pirate systems for games that don't exist, and a rewrite in one go.

**Status:** accepted
