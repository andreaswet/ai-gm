# D-174 · A quicker character creator: no names on the campaign form, fewer and clearer steps

**Date:** 2026-12-16

**Decision:** From the human's playtest of the creator on a phone:
- **Campaign form:** a **Heroes** count (1 to 6) replaces the names field. Each hero is named in creation's Name step (picked, typed or rolled). Without step-by-step creation, heroes start as "Hero", "Hero 2" and so on. The server still takes comma-separated names in `character` for scripts and tests; a typed name fills the Name step as before (#564).
- **Gender:** the d20 default list is Female, Male and Non-binary, with **no typed option**. A rules pack can still list its own.
- **Age:** a rules pack may set `default_age` in `[creation]` (one of its ages). A new character starts at that age, so the Age step needs no pick; the player can still change or roll it. The Dragonbane pack uses "adult".
- **Attributes:** **no swap of two scores.** This amends D-055 (the book allows one optional swap; the human chose to drop it). The step shows the scores after age changes once; the hero card shows only what follows from them (HP, WP, movement, damage bonus).
- **Trained skills:** the step shows counts as "5/10 chosen", and the group heads show profession picks and free picks as "3/6" and "2/4". Profession picks count first; any past the profession's number are free.
- **Heroic abilities:** every ability card opens its description. With the any-ability rule, the profession's own abilities show first; all others are folded into groups by what they do, opened only when the player taps a group. A pack ability may set `group` (free text, such as "attacking" or "defending"); groups are shown in alphabetical order, ungrouped ones under "other". Rules ship from the private Dragonbane pack with seven groups.
- **One tap picks.** Tapping a card chooses it and shows its description beside (desktop) or below (phone) the list; there is no separate Choose button except for a card that groups several variants (D-126).
- **Memento and appearance are typed**, with no list on screen. Roll the rest still draws them from the pack's lists.
- **Gear and its choices share one page.** Options that are sentences (weaknesses, kits, mementos) show as a one-column list instead of narrow cards.
- **No instruction sentences under step titles**, only a tally such as "5/8" where a step takes more than one pick. After a pick the page lands on the next open choice of the same page, else on the description, else on the picked card.
- **The title is "Character Creation"**, with Roll the rest (a die) and Start over (a redo arrow) as icon buttons beside it. "Picked so far" is compact: two short picks to a row, steps of one page on one row, lists as tags.

**Why:** Each item was one more thing to read or tap before play. Rules out: names typed before creation, typed genders, the attribute swap, and a single long list of every ability.

**Status:** accepted
