# D-412 · Players throw their own dice, and the turn waits for them

**Date:** 2026-12-28

**Decision:**
- **The turn stops before each roll of a player's hero**, defence rolls included, and goes on when a player throws. Rolls by foes, companions and the world are made by the rules at once and shown. The AI never rolls.
- **The rules say who rolls.** `Dice.roll(..., by=<entity id>)` names the character whose roll it is. The platform stops only when that is a hero of the party, so the rules can name a foe too. That is every roll that follows from what the hero does or from their own luck, on a die that exists: tests, damage, armor, healing, a light that may go out, how long a foe they hit bleeds. A pick from a list that no real die stands for, a card, a hidden roll, and the harm the world does to a hero (a foe's damage, a fall, poison, cold, hunger) have no `by`. For the party's ship, the hero whose action it is throws.
- **The number comes from the turn's seed, in the same order as before.** Throwing decides when a number is shown, not what it is, so a turn gives the same result with or without throwing, and still replays from its seed.
- **Only what went into the turn is saved**, in the table `waiting_turn`: the words or button, the seed, the AI's replies so far and which AI roles were on, the picks and the throws. After each step the turn is run again from its start up to the next stop, with the saved replies instead of new AI calls. No half-played state is stored, so there is none to restore. This covers the choices of D-038 too: a restart or a deploy no longer drops a waiting turn.
- **A stop is not an `Exception`** (`TurnStop` in `aigm.dice`), because the turn catches a ruleset's exceptions and plays on without its rolls.
- **If an update changed the turn while it waited**, a number already shown would no longer fit. This is checked before the turn is saved. The turn is then dropped, nothing from it is saved, and the players are told to play it again, with their words back in the box. Any failure to bring a turn back after a restart does the same, so that a waiting turn can never lock its campaign. A failed AI call keeps the turn waiting, so the same throw can be tried again. The owner can also drop a waiting turn (`undo` with `waiting`); that never runs it, and a late press never takes back a turn that was finished meanwhile.
- **Anyone seated in the campaign may make a throw.** The number is the same whoever does it, so a hero whose player has left doesn't stop the game. A choice after a roll still belongs to the hero's player or the owner (D-410).
- **A screen asks for it** with `"throws": true` when it starts a turn, and throws with `POST /api/v1/campaigns/{name}/throw` and the throw's `id`, new each time a turn is started, so a second or late press never makes another throw. Today's pages and the command line don't ask, and roll at once.

**Why:** Andreas wants players to throw their own 3D dice (D-402), and a wait can be long in a group. Storing the inputs and running the turn again reuses what replay already relies on, and took 7 ms in the middle case and 19 ms at most in a test fight. It rules out saving a half-played turn, drawing numbers on the player's device, and letting the AI or a timer throw for a hero.

**What it needs from the rules:** a turn run twice from the same inputs must make the same rolls. A rule must not use a clock, unseeded randomness or the order of a set.

**Not covered:** the rolls that make a new hero, which happen outside a turn.

**Status:** accepted. Changes D-038 (a waiting turn was kept in memory only) and, for screens that ask for throws, D-155 (the roll was made before the dice were drawn).
