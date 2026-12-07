# D-036 · d20 ruleset: who may change harm, passive PCs, monster attacks

**Date:** 2026-12-07

**Adds to:** D-035 (nothing in it changes).

**Decision:**
- **Harm comes only from code.** For the d20 ruleset, the state extractor never writes damage, healing, death, fled or surrendered. Those come only from rolls, rests and the rules in code. The extractor still records who is present, names and relationships.
- **Player characters the player didn't command do nothing.** The narrator never adds an act, gesture, step or word for a PC beyond what the player wrote; quoted words are used exactly. With several PCs, the ones not named in the action stay present but passive. Reactions (parry, dodge) still come through the defence pause, as the player's choice.
- **Monsters with several attacks.** The AI as GM picks only the target; code picks and rolls the monster's attack from its attack table in the rules pack. The exact rules are settled when the monster chapter is worked through.
- **Not adopted:** target-picking advice for foes (no tactics advice in the NPC-turn prompt unless play shows foes behaving oddly), and "bystanders never strike" (the AI as GM decides what any NPC does; a bystander who strikes joins the fight, D-035).

**Why:** Golden rules 4 and 7: the narrator and the extractor can't change state, and a model that reports harm in words must not move the numbers. The player plays every PC (D-035), so a PC acting on its own takes that control away. Monster attacks follow the book's tables, which code can roll. The two rules not adopted would be tactics the book doesn't give, or would contradict D-035.

**Status:** proposed
