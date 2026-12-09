# D-094 · d20 poison and disease

**Date:** 2026-12-09

**Builds on:** D-057 (time and harm outside fights), D-058 (GM-called fear).

**Decision:**
- Poison and disease are GM calls, like fear: the AI as GM names who is exposed and to which
  poison or disease from the rules pack. It never picks a number. Code runs the open opposed
  roll (potency or virulence against the pack's HP attribute) and keeps every effect on the
  sheet (`poisoned`, `asleep`, `sick`), which only code writes.
- An NPC rolls against a poison with its max HP, less the pack's step for each copy of the
  pack's robust ability. Monsters are never poisoned.
- A lethal poison hurts on each later turn (each round in a fight) until 0 HP or an antidote;
  resisted, it hurts once. A paralysing or sleeping poison gives its condition; at full
  effect the character also rolls each turn for a stretch, and a failure freezes them for
  that turn or puts them to sleep for a shift. A blow or an antidote wakes them. The book
  gives no length for the sleeping poison's rolls, so they last a stretch like paralysis.
- A disease sets in a day after a lost roll: its condition and damage, then a roll each day.
  One win cures it. A carer can spend the day and roll the pack's healing skill instead,
  with a boon from the pack's herb item. While ill a character heals no HP, WP or conditions
  in rests. At 0 HP from a disease there are no death rolls: they die a day later unless
  cured first.
- A monster attack row can give a pack poison, and an item can be a dose of one, used up
  when the GM calls the poison with `dose`.

**Why:** Golden rules 1 and 7: the GM judges the story, code rolls and keeps the state.

**Status:** accepted
