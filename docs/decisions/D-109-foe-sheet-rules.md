# D-109 · Foe sheet rules beyond the attack table

**Date:** 2026-12-10

**Builds on:** D-054, D-058, D-062, D-107.

**Decision:**
- **Fear and persuasion are on the sheet.** `fearless = true` keeps any foe, not only a monster, from being scared (the undead). `persuadable = false` stops anyone being persuaded. `persuadable = "bane"` lets a monster be persuaded with a bane.
- **Regeneration.** `regenerate = [dice, sides]` heals a foe on each of its turns in a fight, up to its max HP.
- **Flocks.** `flock = N` makes a swarm of N, each with the sheet's `hp`. It is one foe on the board. Its Ferocity is the members still up, counted again each round. One blow fells one member at most. `cowardly = true` makes a foe flee on its turn once it is down to half its HP, which for a flock means half its members. The GM isn't asked.
- **Sunlight.** The GM calls `sunlight` (in or out) for characters in direct sunlight, as with water. A sheet with `sunlight = "bane"` gets a bane on every roll there and takes the pack's sunlight damage each stretch. One with `sunlight = "stone"` takes it each round of a fight, and turns to stone if that brings it to 0 HP.
- **Damage words.** `immune = ["all"]` and `resist = ["weapons"]` stand for every damage type and every non-magic weapon. `harmed_by` lists the types, or `magic` (a spell's damage), that get past them.
- **Not built:** the GM making a monster fiercer or weaker during play. The pack can hold a tougher or weaker sheet of the same creature for the GM to name.

**Why:** These are the bestiary's special rules that every game needs (ghosts, wights, skeletons, trolls, goblins, orcs, harpies, bats). They work as pack data and code applies them (golden rules 1 and 7). A changeable Ferocity during play would let the GM change numbers. A second sheet keeps every number in the pack.

**Status:** accepted
