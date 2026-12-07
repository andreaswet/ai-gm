# D-043 · Fights narrate once per round, and everyone sees the round so far

**Date:** 2026-12-07

**Decision:**
- **Shared rounds.** Every player character and every foe draws its own initiative card. One round is everyone acting once, in card order; then everyone draws again. (Issue #161 builds this. It replaces D-041's "one turn is one round for the acting player character", and D-042's Wait follows the shared round.)
- **Show the result at once.** Each action's mechanical result (attack, parry, dodge, roll, damage, movement) appears as a short log line as soon as code has resolved it. The roll slip and HP bars stay as they are.
- **Narrate the round.** When the round ends, the narrator tells the round from the round log. How much it writes is the narrator's call as game master: as short or as long as the moment needs, with no fixed number of paragraphs or lines.
- **Big moments are narrated at once.** A dragon or demon roll, a character dropping to 0 HP, and a death are narrated right away, without waiting for the round to end, at whatever length the narrator judges right. The round's narration must not tell these again.
- **Everyone sees the round so far (required).** The round log (every action and result so far this round, in card order) is shown to the player whenever they decide, and is passed into the prompt whenever the AI chooses for an NPC or foe. It holds the mechanical results, not narration, so it is always complete. A decision made late in a round is never made blind. The log is kept in the ruleset's fight state, so a replay or reopened campaign sees the same log (golden rules 3 and 7).
- **Not changed:** the narrator still cannot change state (D-035, D-036), and PCs the player didn't command stay passive.

**Why:** Narrating after every action in a round of 6 characters and 4 foes means 10 narrator calls: slow, costly and choppy. A game master at the table calls out each result and then sums up the round, which is what this does. The log is built from code results, so the player sees what happened even before the narrator has written it, and the late deciders (for example someone asking for help after another character has acted) can't be surprised. This rules out narrating every action, and an AI choice that is given only the narration or only the state before the round started.

**Status:** proposed

**Relates to:** #161, D-035, D-036, D-041, D-042. D-041 and D-042 are not edited; once #161 lands, a follow-up decision should mark the parts it replaces as superseded.
