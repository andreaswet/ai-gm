# D-198 · A setting's foes have a purpose and a breaking point

**Date:** 2026-12-18

**Amends:** D-129 (start foes), D-180 (foes waiting at a place), D-035 (foes who give up). Issue #759.

**Decision:** A foe row in a setting pack (a start's or a place's) may say two more things.
- `purpose`: one line of at most 20 words on what the foes are there for. Code keeps it on each foe. While they are in the scene the narrator is told it, so they act toward it. On the turn a foe's fight ends, the narrator is told to say plainly how that purpose stands and to let that foe fight no more, and code then takes the purpose off it, so a beaten or yielded foe still in the scene is not told to press on. Code counts a foe's fight as ended when it died this turn, when it left the scene while the party stayed, or when the ruleset's fight record that named it is gone. A foe that took no part keeps its purpose. The dead are never listed. A ruleset that keeps no fight record gets only the first two.
- `breaks`: when they give up the fight, one of `first_blood`, `half` or `never`. The ruleset applies it. In the d20 rules a foe flees at its turn once it has lost any HP (`first_blood`) or half (`half`), by the same code as a cowardly monster; `never` fights to the end. A foe with a breaking point is not put to the AI's morale pick.
- Foes without these fields behave as before. Only code writes the two fields.

Left for later: more foes arriving in the middle of a fight, and ending a fight from the purpose itself (the thing they guard is taken). Both need state the game does not keep yet.

**Why:** The research on how human game masters run fights found that a good fight is about something and stops when that is settled; ours ran until one side was down, or fizzled. Golden rule 7: when a foe gives up is decided by code from a field, not by a sentence in a prompt. Setting content stays in packs (golden rules 2 and 5). This rules out the narrator deciding that a fight is over.

**Status:** accepted
