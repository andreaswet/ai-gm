# D-036 · d20 ruleset: who may change harm, passive PCs, how foes choose

**Date:** 2026-12-07

**Adds to:** D-035 (nothing in it changes).

**Decision:**
- **Harm comes only from code.** For the d20 ruleset, the state extractor never writes damage, healing, death, fled or surrendered. Those come only from rolls, rests and the rules in code. The extractor still records who is present, names and relationships.
- **Player characters the player didn't command do nothing.** The narrator never adds an act, gesture, step or word for a PC beyond what the player wrote; quoted words are used exactly. With several PCs, the ones not named in the action stay present but passive. Reactions (parry, dodge) still come through the defence pause, as the player's choice.
- **Monsters with several attacks.** The AI as GM picks only the target; code picks and rolls the monster's attack from its attack table in the rules pack. The exact rules are settled when the monster chapter is worked through.
- **How foes choose, as guidance for the AI as GM** (not fixed rules; the GM still decides):
  - The PC the player is using is an ordinary target, not the default one.
  - Foes follow their leader's last order; a retreat called by the leader is followed by all.
  - Foes who came for something (loot, a prisoner) go for it; how many is the GM's call.
  - Each foe fights by its role. Roles are rules pack data per kind of foe, added with the monster chapter.
  This replaces, for these four points only, the earlier plan to give no tactics advice in the NPC-turn prompt.
- **Not adopted:** "a foe hit last round turns on its attacker" (makes foes predictable and easy to game), "no PC draws more than half the foes" (a limit the book doesn't have), and "bystanders never strike" (the AI as GM decides what any NPC does; a bystander who strikes joins the fight, D-035).

**Why:** Golden rules 4 and 7: the narrator and the extractor can't change state, and a model that reports harm in words must not move the numbers. The player plays every PC (D-035), so a PC acting on its own takes that control away. Monster attacks follow the book's tables, which code can roll. The foe guidance keeps foes consistent with their leader, their aim (D-035) and their kind, and stops the AI from sending every foe at the PC its prompt is centred on; it stays guidance because the book leaves foes' choices to the GM. The rules not adopted would be limits the book doesn't have, make foes easy to game, or contradict D-035.

**Status:** proposed
