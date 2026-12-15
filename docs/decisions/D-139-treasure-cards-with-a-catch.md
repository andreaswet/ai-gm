# D-139 · Treasure cards with a catch: traps, unknown contents, rolled grimoires

**Date:** 2026-12-15

**Amends:** D-134 (a card may say what to roll). Issue #593.

**Decision:** A plain treasure card in a rules pack may carry one of three catches, all rolled by code with the turn's dice (golden rule 3).
- **A trap.** `trap = { skill, damage }` or `trap = { skill, poisons }`. It springs on the first player character at the place, on the turn the cards are drawn there, before the narration: they roll the skill; on a failure they take the damage dice (armor never helps) or a poison rolled among the card's list. A trap card with no item or table lays nothing (a rusty nail, a rat). The narrator is told what happened and adds no harm of its own.
- **Unknown contents.** `hidden = { name, skill }` on a card with a table. The rolled item lies as "unknown <name>" and code keeps the true contents. The "identify" action rolls the skill: a success shows what it is, renaming the item. A failure gives the GM's secret roll on the card's table: the character takes it for that, and may not roll again. Using it shows what it truly is, then uses it as that.
- **A rolled grimoire.** `grimoire = { ranks, spells }` on a card with an item. Code rolls the school among the pack's schools and general magic, the rank among `ranks` (0 is tricks) and the number of spells, then picks that many of the pack's spells. The book is laid as "<item> of <school>", the narrator is told its spells, and learning from a found grimoire only allows spells in one the character carries.

**Why:** The core box's poison dagger, rusty nail, rat, bottle and grimoire cards (issue #593) were stand-ins. Springing a trap when the treasure is found keeps it before the narration, so the story tells what code rolled. Rules out: the AI deciding a trap's harm, a bottle's contents or a grimoire's spells.
**Status:** accepted
