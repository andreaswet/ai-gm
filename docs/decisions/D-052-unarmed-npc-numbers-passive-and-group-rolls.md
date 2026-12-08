# D-052 · Unarmed attacks, NPC numbers, passive and group rolls

**Date:** 2026-12-08

**Builds on:** D-024, D-035, D-037, D-038, D-049.

**Decision:**
- **Unarmed.** `combat.unarmed` in the rules pack names a weapon entry (skill, damage die, type). A character with no weapon in hand attacks with it. It never parries: Parry still needs a weapon in hand. A natural 20 unarmed draws only mishaps that harm no weapon. A pack without the entry still refuses an attack with an empty hand.
- **NPC numbers live in an optional `[npc]` pack table.** When a non-player character rolls an attribute its sheet doesn't list: the HP attribute is its max HP, the WP attribute its max WP, a damage-bonus attribute comes from its `damage_bonus` die by the table `from_bonus` (no die on the sheet is no bonus), and anything else is `attribute`. A skill it lacks still uses `npc_skill` (D-037). Without the table, everything uses `npc_skill` as before.
- **Monsters.** A character tagged `monster` (D-049) keeps its feet against a topple on the fixed `npc.monster_evade`. A roll of the `npc.persuasion` skill against a monster is refused without dice, as a failure whose reason goes to the narrator, unless its sheet has `persuadable: true`. Only code may create `persuadable` (like `dead`), so a model can't talk a monster into it.
- **Passive rolls.** The d20 test takes `passive: true` when the GM calls for the roll (noticing a threat in time). It can't be pushed and takes no helper; each player character concerned rolls in their own action (`also`).
- **Group attempts.** The d20 test takes `group`, the other player characters who make the same attempt in one go (sneaking past together). Outside fights only, never in an open roll. Each rolls the skill with the scene's boons and banes and their own conditions; against an opponent, each must beat the opponent's one roll. One failure fails them all. Only the lead's own roll can be pushed; the others' rolls stand.
- **Engine contract.** `Resolution.details["acting"]` may list other characters who took part in the action. The pipeline then doesn't tell the narrator they did nothing (D-036). The engine doesn't know what a group is.
- **Prompts.** When no roll is due is judged in `intent.v9` (one roll per goal outside fights, hiding only when someone could notice, no roll for an unbelievable lie, an unreasonable request or a search of the right spot) and `narrator.v6` (a failure leaves a way forward, a knowledge roll gives a useful fact, and a no-roll retry, lie or unreasonable request fails). Game words, such as which skill persuades and that a costly request is resisted with the WP attribute, stay in the d20 action schema, not in the prompts.

**Why:** The rulebook check of 2026-12-08 (issue #201) found these small gaps between the code and the book. Numbers stay in the pack (golden rule 5); who sneaks together and when a roll is due are the GM's judgement, but code applies the result (golden rules 1 and 7). A `group` parameter keeps the all-or-nothing rule inside one resolution, so the core needs only the generic `acting` list. This rules out a sneaking rule in the core and combining separate `also` rolls after the fact.

**Status:** proposed
