# D-056 · A turn holds one movement and one action, in any order

**Date:** 2026-12-08

**Builds on:** D-035, D-040, D-041, D-044, D-046. Changes how a player character's turn ends in d20 fights (issue #178).

**Decision:**
- **A turn spans several presses.** In a d20 fight, a player character's turn holds one movement and one action, in any order. The movement can be split around the action: move, attack, move. Each press (or typed order) is still one engine turn with its own narration, but the foes after that character act only when the turn is over. The panel stays on the same character until then.
- **When the turn ends.** Done (the old Hold back button, renamed once the turn has begun) ends it. So does the action when no movement is left, anything the rules don't cover (typed talk, or an order the intent model can't turn into an action), and the character falling, fleeing or spending their turn on a reaction. A refused button or typed action doesn't end it.
- **Movement is a budget.** Move closer goes up to the movement left (never past the foe); Move away uses all that is left. Closing in to attack uses up the meters it covers. Leaving melee takes the evade roll every time. Dash is the action: it doubles the movement and can't come after the action.
- **Code keeps what is used** in the fight's `turn` (`moved`, `action`, `dash`, `free`), written after each press and cleared when the turn ends or the round changes. The ruleset refuses a second action, a second free action of a kind, and Wait once the turn has begun. Actions that take the action slot are listed in one place (`ACTIONS`), so spells, abilities and items can join later without a new turn shape.
- **Free actions:** Crouch (drop prone) and Stand up, once each per turn, on the character's own turn. A prone character must stand before moving. A foe striking someone prone gets a boon and the pack's prone damage die, as the player does.
- **Help on attacks and topples:** the Attack, Topple and Find weak spot buttons also offer each target "helped by" another player character who still has a turn this round. The helper's turn is spent, as with help on a test.
- **Shove in any direction:** farther away, to the side (same distance) or closer, 2 m.
- **Movement per character:** a character's own `movement` replaces the pack's (code-only field for now; injuries and kin can set it later). A foe moves on each of its turns with its own movement.
- **Panel contract:** unchanged in shape. Buttons `crouch` and `stand` are new; `hold` keeps its id and shows "Done" once the turn has begun; the Attack and Topple options may be a JSON list `[target, damage type, helper]`.
- **Simple d6:** unchanged.

**Why:** The book gives each character movement plus one action, in any order, and lets the movement be split. Ending the turn on Move made attack-then-retreat impossible and wasted moves. Keeping the used parts in code (golden rule 7) makes every press replayable from its seed and keeps the core rules-agnostic: the pipeline only sees that the same character's turn comes again. The cost is one more press (Done) and one more narration when a character acts without moving. This rules out the player ordering a whole turn in one go, and the AI deciding when a turn ends.

**Status:** proposed; partly superseded by D-236 (one narration per press)
