# D-108 · Solo abilities and starting choices

**Date:** 2026-12-10

**Builds on:** D-093 (abilities), D-055 (creation), D-106 (the last heroic abilities). Andreas's
calls on the solo rules (2026-12-06/07) and the alternative starting ability (2026-12-06).

**Decision:**
- **Alone** for an ability means no other player character and no living companion is in
  the scene with the user. An ability marked `when = "alone"` works only then.
- **Two cards** (`extra_card`): a player character it fits draws two initiative cards each
  round and takes a turn on each, as a monster with Ferocity does (D-062). Code checks the
  fit at the start of the fight and of each round. A parry or dodge uses the card in hand,
  so a lone hero who defends still has their other turn.
- **Push without a condition** (`free_push`): when it fits and the WP is there, the push
  offers the ability beside the conditions; picking it pays its WP and takes no condition.
- **Another starting ability** (pack `creation.any_ability`): the creator lists every
  heroic ability that isn't a kin's under the profession's own (requirements waived, D-093).
  Rolling the rest still picks from the profession's list. Mages get none, as before.
- **One more for a lone start** (pack `creation.solo_ability`): a campaign that starts with
  one player character gives them one more heroic ability at creation. The campaign tells the
  creator how many characters start (`party_size` in the draft).

**Why:** These rules were agreed but had no code. Keeping "alone" in code (golden rule 7)
means the AI never decides when the solo rules apply.

**Status:** accepted
