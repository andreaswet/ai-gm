# D-399 · One platform with separate games on top

**Date:** 2026-12-28

**Amends:** D-001, D-024 and D-122: a game's own systems needn't be general or driven by pack data.

**Decision:** Andreas asked on 2026-12-27 to split AI GM up so that Pirate Borg and Dragonbane share no code, "and just keep AIGM as the underlying platform. And then you load the game on top."
- **One platform, two games.** The platform is everything in `src/aigm`. A game's home is its own package in `games/<id>/`. This is not two copies of the whole program.
- **One way only.** A game may use the platform. The platform never imports or names a game, and games never import each other. `tests/test_layering.py` checks this.
- **A game is more than its rules.** World systems, prompts and screens that only one game needs belong to that game, written for it, without a general version.
- **Share late.** Something moves to the platform only when both games need the same thing and the move makes both simpler.
- **Both games stay playable.** Neither is put to sleep by this decision.
- **Ruleset IDs stay `d20` and `d20_dr`.** Saves and rules packs name them. After each step both games play as before, and saves that opened before it still open.
- **The packs stay as they are.** Published names, rules and text stay off GitHub (golden rule 5).

**How we get there,** in small pull requests:
1. This decision and its check.
2. The platform's tests need no real game, and each game's tests pass without the other game.
3. Parts that serve one game move out of the platform, one at a time. On this date 16 of the 26 interfaces in `ruleset.py` serve only `d20` and one serves only `d20_dr`. Treasure, traps, setting-pack fields, the hex board and kin moved out. The interfaces that stay are only questions the platform asks, with the game's answer in the game. The square board also stays: any game on a tabletop platform may use it.
4. A game gets its own screens and prompts where it differs.
5. Each game becomes a package that the platform loads. Done: the platform finds installed games through the `aigm.games` entry point group, the standard way for Python plug-ins. The practice game `simple_d6` stays inside the platform.

**Earlier version:** Andreas chose much the same plan on 2026-12-25 (decision 383). D-398 took it back with the rest of that week. It is in the history at `7eb18b3e`. What still fits may be reused for this split.

**Why:** the two games already share no rules code, so systems written for any game cost work and bought little. This rules out new general systems for games that don't exist, one game importing another, and a rewrite in one go. The cost: a feature built for one game doesn't appear in the other by itself.

**Status:** accepted
