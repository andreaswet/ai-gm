# D-208 · Hidden start foes, a battle shout, and foes who break with their leader

**Date:** 2026-12-21

**Decision:**
- **A start foe may join later.** A setting's `[[starts.foes]]` entry may give `joins` (1 to 5, default 1): the fight round the foe joins in. Until then it waits hidden (in the fight's `joining` list, with no card). In its round it takes the lowest card free, so it strikes first, by surprise. The narration says it bursts from hiding at the end of the round before. It is hidden only in its first fight.
- **A new breaking point, `leader`.** Beside `first_blood`, `half` and `never` (D-198), a start foe may give `breaks = "leader"`: it flees at its turn once a foe marked `leader` on its side is down. Code applies it, and the AI's morale pick is not asked.
- **A new monster row effect, `rally`.** Until the monster's next turn, the attacks of the others on its side get a boon. Like a fear row, nobody defends against it.
- **Pack data, not code:** the Dragonbane pack's goblin commander on a worg and the Misty Vale opening ambush that uses all three live in the private packs (golden rule 5).

**Why:** The adventure book's opening ambush has a goblin commander on a worg who hides, strikes by surprise in round 2 with the first card, can shout to give the archers a boon, and whose death makes the goblins flee. The game left the rider out. Andreas chose that the game follow the book's text (2026-12-21). All three rules are general, so other settings can use them.

**Status:** accepted
