# D-380 · Things keep where they came from

**Date:** 2026-12-25

**Builds on:** D-055 and D-209 (code keeps every item), D-291 (personal items), D-375 (nothing that matters is forgotten).

**Decision:** Part of the advice Andreas passed on (#1201, #1210) is that possessions should have a history.
- **Code writes it.** When a single thing goes from somebody with a name to a hero, or from a hero to somebody with a name, code notes who had it, where, when, whether it was taken from the beaten, and the turn's own line of what happened (D-194). It costs no model call.
- **The past goes along with the thing,** through a friend's pack, a chest or a drop, and is gone when the thing is. Between two heroes nothing is added.
- **What has no story:** coins, what was paid for, one more of what they already had, things from somebody without a name, and what ends the turn with whoever had it when the turn began: showing a ring to somebody who hands it back must not push out who once gave it.
- **The narrator gets at most six,** first those of somebody who is there, then the newest, with the last two hands each went through. They are there to be used when they matter to somebody, not to be told each turn.
- The Inventory page already shows the line of the story in which a thing was gained, so nothing changes there.

**Why:** a knife taken from a dead man should mean something when his brother sees it, and a model can't be trusted to remember it (golden rule 7). The item rows that code accepted say whose it was; without one, code compares who holds what before and after the turn, and doesn't guess between two people. So a gift told in the story and a button press leave the same trace. This rules out asking a model which things are special.

**Status:** accepted
