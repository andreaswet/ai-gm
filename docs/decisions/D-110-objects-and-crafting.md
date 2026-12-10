# D-110 · Objects and crafting

**Date:** 2026-12-10

**Builds on:** D-093 (abilities), D-092 (prices), D-106 (the last heroic abilities).

**Decision:**
- **Striking an object** (`strike_object`): the GM names the object and either a pack
  `[objects]` kind or its armor and HP with a reason. The blow hits without a roll. A tool
  item with `object_damage` deals those dice; otherwise the weapon's damage and bonus. Armor
  is taken off. The damage is kept on the place, by the object's name, until the object
  breaks. In a fight it takes the action.
- **Smashing** (`smash_object`, or a crafting ability's `smash` dice): its dice per WP the
  player spends, armor ignored.
- **Crafting** (`craft`, with a `craft` table on the ability): its tools must be carried.
  - *Make*: a listed item, or any metal weapon or armor with `metal = true`. A shift of work
    pays as much of the cost as the maker's WP allows; the cost is the item's pack price in
    the ability's coin, rounded up, or the GM's number for an item without a price. The
    material is used up when the work starts; the sheet keeps the work until it is paid.
  - *Sharpen*: a stretch and the ability's WP. Until the end of a fight in which the weapon
    attacked or parried, its target's armor counts `sharpen` points lower. A pack number,
    because "one step" depends on the pack's armor.
  - *Tan*: a dead animal or monster with natural armor gives the pack armor for half that,
    rounded up and at least 1 (`tanned` maps the rating to a pack armor), for that much WP
    and a shift. A hide is used once.

**Why:** The three master crafts and the object rules had no code. Keeping prices, armor,
tools and the armor made as pack data keeps the book's numbers private (golden rule 5) and
the rules in code (golden rule 1).

**Status:** accepted
