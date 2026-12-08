# D-053 · d20 weapon and armor data

**Date:** 2026-12-08

**Decision:** Implement the gear fields from issue #200 in the private d20
pack. Read legacy single-die and single-type weapons alongside the new formats.
Use the existing button option for a target and damage type together. Keep the
type in the action and use it again on a Push or critical extra attack. Use the
first type in the pack for an automatic parry counterattack, which has no
separate attack declaration. Keep helmets in their own named pack table and
equip them in a separate sheet slot. Match gear banes to the skill rolled.

**Why:** Existing packs and the combat button interface can support the new
fields directly. Recording the chosen type keeps armor calculations consistent
when the attack is resumed or replayed. A separate helmet slot lets each piece
contribute its own protection and banes.

**Status:** accepted
