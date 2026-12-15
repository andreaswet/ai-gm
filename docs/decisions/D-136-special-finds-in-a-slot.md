# D-136 · A special weapon or armor sits in its slot as the pack's own item

**Date:** 2026-12-15

**Amends:** D-134 and D-135 (special finds), D-053 (weapons and armor are the ruleset's own fields). Issue #589.

**Decision:** A named special weapon or armor is wielded or worn as its base item, and code remembers which find it is.
- **The slot keeps the pack's key.** Wielding "Varga's Thorn" (a longsword with +1 damage) puts the pack's "Longsword" in the `weapon` slot; a mastercrafted find goes in as the pack's mastercrafted weapon. Every rule that reads the slot (reach, strength, parrying, breaking, metal and magic) keeps working unchanged.
- **The character keeps a small map.** `finds_in_use` maps the slot to the find's name, the key in the slot and its effect. A row counts only while the slot still holds that key, so a disarmed weapon picked up again is the same find again.
- **Leaving the slot gives the name back.** Putting the weapon away, dropping it in a fight or taking the armor off puts the find back as itself, by its name, never as a plain longsword. A special weapon is not kept "at hand": putting it away puts it in the pack.
- **A disarmed find stays with the dropped weapon.** If another weapon (plain or special) is taken up meanwhile, the find's row moves to wait with the dropped weapon and gives nothing; picking the dropped weapon up again makes it the find again. Swapping to a weapon at hand puts the find in the pack.
- **A special shield** (armor that is a shield) goes in the shield slot, beside a one-handed weapon, and is dropped by its name.
- **Looting a beaten wearer** offers the find by its name, and takes it as itself.
- **Bonuses come from the map.** +1 damage adds 1 to the wielded weapon's damage; +1 armor adds 1 to the wearer's armor (a shield too, while in the shield hand).
- **Mastercrafted is for weapons and shields only**, as in the book (p. 74): code refuses a mastercrafted helmet or body armor.
- The sheet shows the slot by the find's name, with the same Special fold as the Items list (kind, base item, effect, history).

**Why:** The pack's weapon and armor tables stay the one source of numbers, so no rule needs to learn about finds. Rules out: adding named items to the pack's tables at run time, and a find losing its name when it changes slot.
**Status:** accepted
