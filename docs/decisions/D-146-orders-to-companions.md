# D-146 · Plain-word orders to companions

**Date:** 2026-12-16

**Amends:** D-035 (the player can ask companions for things), D-067 (the reaction ladder).

**Decision:**
- **An order is a real action.** When the player's words order a present, living companion to do something the rules cover (use an item, cast, attack, help), the intent lists it in `also` with the companion as the actor. The ruleset resolves it as it would for a player character, so the companion's own items are used up and healing, spells and blows follow the rules.
- **Code settles refusals.** A companion on the ladder's "refuses to take part" step or later does not obey. A risky ask (`risky`) needs the ordering character to pass the ruleset's persuasion test first (`Orders.order_test`: d20 rolls the pack's persuasion skill, d20_dr a presence test), rolled with the turn's dice just before the order; a failed test drops the order. The narrator is told which orders were refused and why.
- **In a fight, at once and once a round.** Companions don't have turn cards of their own today, so an order in a fight is carried out right after the player's action, and each companion follows at most one order a round (code keeps the round as `order_round`). An order never takes the hero's place as the turn's lead: the foes still face the player character. When companions get their own turns, an order should move to that turn.
- **Anyone else is still dropped.** An `also` entry for someone who is neither a player character nor a present companion changes nothing.

**Why:** Andreas chose this on 2026-12-16 after seeing a similar feature in another AI game master. Today an order to a companion only happens in the story, so a potion drunk in the narration stays in the pack (golden rules 1 and 7). This rules out the narrator deciding whether a companion obeys.

**Status:** accepted
