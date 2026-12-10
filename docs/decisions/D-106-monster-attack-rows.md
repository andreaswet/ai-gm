# D-106 · The rest of a monster's attack table

**Date:** 2026-12-10

**Builds on:** D-054, D-062.

**Decision:**
- **Rows say more, still as pack data.** A row of a foe sheet's `attacks` table may also say: whom it aims at (`target`: the highest value of an attribute, or the most metal worn), how many it hits (`targets`, the GM names the rest, as with area rows), how many strikes it makes (`strikes`, each defended on its own), that only a shield parries it (`parry = "shield"`) or that it can't be dodged (`dodge = false`), that it hurls the victim (`thrown`: meters rolled, as much damage, lands prone), that it strikes with the monster's own weapon (`weapon`, `weapon_times`), extra dice on a prone victim (`prone_damage`), that the monster heals what it deals (`drain`), a bane on the fear roll (`fear_bane`), and a pack disease (`effect = "disease"`).
- **Code aims, not the GM, when the row says whom.** A `target` row goes to the highest value or the most metal among those in reach; a tie goes to the first. The GM still picks for every other row.
- **No weapon, no weapon row.** A monster without its weapon rolls again when it rolls a weapon row. A sheet must keep some rows that need no weapon.
- **A condition the victim has becomes another.** The book lets the player choose. To keep the fight moving, code gives the next condition the victim lacks, in the pack's order. With all six, the victim loses a die of WP instead, or a die of HP at 0 WP, using the pack's push dice. `condition = "any"` works the same way from the start of the list. This rule is only for monster rows.
- **Poison and disease need a wound.** From a row with damage dice, they take hold only when at least 1 damage gets through.

**Why:** Every bestiary monster in the book can now be written as pack data with no new code (golden rules 1 and 7). Code picking the condition replaces a small player choice with a fixed rule; if play shows players want the choice, a later decision can add a pause like the push choice.

**Status:** accepted
