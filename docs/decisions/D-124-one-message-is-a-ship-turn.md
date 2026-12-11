# D-124 · A sea fight round is one player message: the ship's whole turn

**Date:** 2026-12-11

**Amends:** D-123 (sea fights), which said what a ship does on its turn but not how a turn maps to the player's messages.

**Decision:**
- **One message, one round.** In a sea fight each player message is the party ship's whole turn, as one `ship_turn` action: the captain's moves (ahead, turn to port, turn to starboard) and the crew's orders for the turn (fire broadsides, fire small arms, full sail, come about, repair, drop or weigh anchor; ram and boarding come with them later). Code checks the moves and orders against the book's limits (at least one hex, up to speed, two turns, one per hex, each order once, two orders when the PCs aboard give fewer) and refuses a turn that breaks them, saying why.
- **The rules start and run the fight.** The first `ship_turn` that names an enemy ship starts the sea fight: code makes the hex board from the pack's sizes and the GM's named environment, places the ships and keeps their hexes and facings in the fight. Initiative is rolled each round (d6 plus agility, the party's ship wins ties). The enemy ships move and fire by code in the same resolution, before or after the party's turn by initiative. The intent model never names a ship as a foe, so the turn pipeline's person-fight rules (D-033) stay as they are.
- **Players in a crew.** The acting player's character gives the orders. Another PC aboard adds their ability to one order when the turn names them for it (`by`), and each PC gives at most one order.

**Why:** The engine plays one message per round already (D-041), and a ship turn with separate messages for the move and each order would need a new turn order in the pipeline. Running the enemy ships in the ruleset keeps the core free of ships (golden rule 2) and keeps every move and shot in code (golden rule 7). This rules out the model picking enemy moves and a ship turn spread over several messages.

**Status:** accepted
