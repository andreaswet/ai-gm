# D-111 · Monster attacks that hold, carry, possess, freeze, blind or chill

**Date:** 2026-12-10

**Builds on:** D-054, D-101 (holds), D-107.

**Decision:**
- **Held is a hold, as a spell's is.** A `held` row puts a hold on its victim, kept with the running spells. The victim can't move. Breaking free is an action: a roll of the row's `escape` attribute or skill (`escape_bane` adds a bane), and a helper gives a boon. A failed try takes the row's `hold_damage`. An `avoid` roll (not an action) lets the victim slip aside first, as with a web.
- **Carry.** A `carry` row lifts its victim `lift` meters. On the monster's next turn it drops them instead of attacking, and the falling rules apply. `drop_now` drops them at once. A carried victim can't move or attack.
- **Let go.** When the monster is down, dead or gone, its holds end and anyone it carries falls.
- **Possess.** The victim rolls the WP attribute with a bane. On a failure the GM narrates one move and one action of the monster's choosing, with no WP spent, and the victim loses their next turn. That is the same lost turn a control spell gives. Code doesn't play the forced action.
- **Frozen.** Each round in a fight, the victim rolls the pack's evade skill. A success ends it. On a failure they can't act that round.
- **Blind.** For a stretch the victim fights as in darkness. They can't dash or hit with a shot, and before each melee attack they roll the pack's `awareness_skill`. A failure wastes the attack.
- **Chill.** A `chill` row stops HP and WP healing until the GM's cold call says the victim is warm again.

**Why:** These are the bestiary's grips, webs, lifts and curses of the body (troll, spider, griffon, harpy, demon, wight, ghost). Reusing the spell hold, the falling rules, the control spell's lost turn and the cold call keeps the new code small (golden rule 8). Code applies every roll and number (rules 1 and 7). The possessed victim's forced action stays with the GM, because code can't sensibly choose it.

**Status:** accepted
