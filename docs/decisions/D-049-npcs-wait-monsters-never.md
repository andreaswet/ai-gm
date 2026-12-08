# D-049 · Creature tag: non-player characters may wait, monsters never

**Date:** 2026-12-08

**Builds on:** D-042, D-044, D-045, D-046, D-048.

**Decision:**
- **Three kinds of character in a fight.** Player characters (PCs) take orders from the player. Non-player characters (NPCs) are run by the AI as GM. A monster is an NPC tagged `monster`.
- **Creature tag.** Every NPC may carry `creature`: `humanoid`, `animal` or `monster` (`CREATURE_WORDS` in the ruleset contract). The intent model gives it with `danger` the first time a character fights (`prompts/intent.v8.md`); code checks the word and the ruleset writes it on the sheet, like `danger` (D-033). A character without one counts as `humanoid`. Only the Wait rule reads it for now; the other monster rules (several cards, no parry, no shove) come in their own issues.
- **NPCs may wait.** When an NPC's card comes up, the AI as GM may choose Wait instead of an attack, in the same call that picks its target (`prompts/foe.v2.md`, answer `wait:<id>`). Code checks the choice by the PC rules: a later card, hasn't acted, hasn't waited; a group sharing a card moves as one (D-046) and is asked once, before any of it has acted; waiting again is allowed (D-048). Anything else is an attack on the default target. A waited NPC is in the fight's `waited` list, so nobody can swap with it.
- **Before the PC's own action an NPC swaps only with other foes.** Swapping with a PC then would give a PC an earlier card in the middle of another PC's turn. After the action it may swap with any PC still to act; that PC's turn comes next.
- **Monsters never wait.** Code never offers Wait to a character tagged `monster` and ignores a wait pick for one.
- **Engine contract.** `Foe` gets `creature`; `FoeTurn` gets `waits`, the `(id, name)` pairs the foe may swap with; a pick in `resolution.details["targets"]` is `{"foe", "wait", "phase"}` when the foe waits. Simple d6 has no Wait and is unchanged.

**Why:** The book (p. 41) lets anyone in the fight wait, except monsters (Andreas, 2026-12-08). Common animals are NPCs here, not monsters: their stats (p. 99) have an attack skill and Evade, with no Ferocity or monster attack table. Whether an NPC waits is a judgement, so the AI makes it, but code keeps the cards and checks the swap (golden rules 1 and 7). Folding the choice into the existing target call keeps the cost to one short call per NPC that has a choice (about $0.0002); an NPC with a later card now always has one. This rules out a fixed code rule for when NPCs wait, and a separate call for waiting.

**Status:** proposed
