# D-040 · Generated fight boards: a square grid made by code, shown to the player

**Date:** 2026-12-07

**Amends:** D-035 ("Positions without a map"). Where they differ, D-040 wins.

**Decision:**
- **Each fight gets a board.** When a fight starts, code generates a square grid for it. The board belongs to the fight: it is saved with the fight state and dropped when the fight ends. Places do not keep boards between fights.
- **Code makes the board, from the fight's seed.** The generator uses `aigm.dice.Dice`, so the same seed gives the same board and a fight replays exactly (golden rule 3). The AI does not draw or edit the board (D-030 still rules out AI-drawn maps).
- **Layout type.** The generator takes a layout type (for example open ground, woods, street, hall, cave) and a size. The AI as GM picks the layout type from the list the code offers, with a reason, based on the current place and its description. Code refuses a type not on the list. The list of types and how each is built is general code, with no setting names or content (golden rules 2 and 5).
- **What a square can hold.** Each square is open floor or blocked (wall, rock, deep water). Edges or squares can carry a door or an ascent (stairs, ledge). A square can carry terrain tags. The engine knows tags only as names; it does not know what they do.
- **What core does with the grid** (general): it stores the board and positions, finds paths around blocked squares, and counts steps between squares. Code places both sides at the start, the party on one edge and foes according to how the fight began (ambush, meeting, chase). Core does not decide who may share or pass a square.
- **The ruleset gives the meaning and the movement rules.** The ruleset says how many meters a square is, how distance is counted (for example, a diagonal step counts as one square), whether creatures may share a square, whether a creature may pass allies or foes, when a diagonal step is allowed, how far each kind of move goes, which terrain tags it uses, and what each tag does to rolls and movement. Numbers come from the private rules pack (D-024). A ruleset without boards returns none, and fights work as before.
- **d20.** Square size and terrain effects come from the rules pack. Distances in meters (D-035, #151) are now measured on the board instead of stored per foe, so movement, reach, range and leaving melee use board positions. Blocking and cover come from the board where it can tell (a wall in the line between two squares); the AI still judges the rest, with a reason.
- **The AI proposes moves as squares.** The intent model proposes a move as a target square (or "toward / away from" a named creature, which code turns into a square). Code checks the path, the movement limit and the rules above, then applies it or refuses it with a reason. The narrator sees a short text summary of the board (who is where, nearby walls and terrain) and describes it; it never changes positions (golden rule 4).
- **The player sees the board.** The play page shows the board during a fight, in the book theme (D-028): squares, walls, doors, terrain, and a marker for each creature, with the current actor highlighted. It is a picture of the state, not an editor; the player still acts by typing or the fight panel buttons.
- **Play-tests.** A scenario can fix the seed so a test fight always gets the same board. Reports include the board as text.

**Why:** The human wants real tactics in fights and a board on screen, not only distances in the AI's words. A board made by code keeps positions in game state (golden rule 7) and replayable (golden rule 3), and the AI only picks a layout type and narrates, so it cannot misplace anyone. Splitting board storage and geometry (core) from what squares, terrain and movement mean (ruleset) keeps the engine rules-agnostic: another ruleset can use the same board with its own square size and terrain. Rulebooks commonly use a grid of about this kind, so the design fits the game the human plays without copying its text. This rules out AI-drawn or AI-edited boards, hex grids for now, boards kept per place between fights, exploration maps outside fights, and the player moving markers by hand.

**Not decided here (for later):** hand-made boards in a setting pack for important places; hex grids; boards for exploration or dungeons; letting the player tap a square to move.

**Status:** proposed
