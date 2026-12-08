# D-054 · d20 foe sheets from the pack, and how monsters attack

**Date:** 2026-12-08

**Builds on:** D-033, D-036, D-046, D-049, D-052. Replaces the D-033 danger words once it lands.

**Decision:**
- **Foes come from the pack.** The private d20 pack lists foe kinds: typical NPCs, named NPCs, animals and monsters. Each has a sheet in our own wording with the numbers kept in the pack (golden rule 5). The intent AI names a kind, and code copies that kind's sheet onto the new foe, including a monster's own D6 attack table.
- **Reskins are allowed, inventions are not.** The AI may give a kind a new look and name: an "ice giant" uses the giant's sheet and table. It may not invent a foe with no counterpart in the pack, and there is no generic fallback for monsters. An ordinary person (guard, farmer, bandit) uses the nearest typical NPC sheet.
- **Creature words.** Goblins, orcs, skeletons and similar are NPCs; their sheet sets the creature word (D-049), not the AI. A separate `nature` list on the sheet (for example undead, demon) carries kinds that rules or abilities refer to.
- **Minions and bosses.** Minions of one kind share a card (D-046). Named bosses get willpower points and heroic abilities from their sheet.
- **Monster attacks.** Code rolls the D6 row on the monster's table and never uses the same row twice in a row. The AI as GM only picks the target (D-036). A monster attack hits without a roll; it can be dodged but not parried, unless the row says otherwise.
- **Built once, filled in one by one.** The table machinery is built once with shared effects: damage, knock down, push, condition, fear, poison and held. Monsters are then added to the pack one at a time. A row that needs a rule not built yet is narrated until that rule exists.
- **Monster defence.** A monster defends at a fixed value from its sheet, and each defence uses up a card. Ferocity gives a monster several cards per round. Resistances halve damage of that type; immunities block it.
- **Danger words go.** The D-033 danger words stay until foe sheets work, then they are removed.

**Why:** Andreas, 2026-12-08: the AI may reuse an existing monster's stats and table for a new look, but must not make up a monster with no mechanical counterpart. Copying sheets from the pack keeps every number in code (golden rules 1 and 7) and keeps book numbers off GitHub (rule 5). Never repeating a row and the hit-without-roll rule follow the book's monster rules. Building the shared effects once keeps each new monster to pack data instead of new code (rule 8).

**Status:** proposed
