# D-354 · The pirate game gets two play screens: The Binnacle and Black Ink

**Date:** 2026-12-25

**Supersedes:** D-231 (Lookout, and waiting with the interface until the 3D view runs in Play). Where other decisions name Lookout or D-231 as the play screen, they now mean this one.

**Amends:** D-322, for the play screen only: its cloth panels and its lettering. D-262, which put work on the interface in step 9.

**Decision:** Both mockups go into the game, each with its own look and its own layout as drawn, and the player switches between them in the settings. The Binnacle comes first and is the default once it is finished.
- **What both share.** The world fills the screen and the story stands over its right side, about 29% wide, with the typing field at its foot. The story folds away; the typing field and the latest sentence stay. The same arrangement serves exploring, land fights and sea fights. Red means harm and foes in both.
- **The Binnacle:** dark glass and thin brass lines with the marks of a ship's instrument, oval portraits, Bellefair for names and large numbers, Spectral for the story. The party is bottom left, the actions are beside it, and the turn order is at the top. The ring around End turn shows what is left of the turn and what the chosen action will use.
- **Black Ink:** a torn black sheet, blackletter, brush strokes and a pale field to write in. It keeps its own sea fight.
- **The screen stays quiet.** Reach, chance to hit and lines of fire show only for the chosen action. There are no suggested actions and no instructions. Things that can be touched light up when pointed at, or all at once with the lantern button. A tap can do all that a mouse can. In a close view of a blow only the die, the damage and the target's health show.
- **One page underneath.** Both are the same page with the same parts from the server; only the arrangement and the style differ. A new button or panel is made once.
- **The world is the best picture the game has.** That is the 3D board in a land fight, the hexes in a sea fight and the map elsewhere, until the 3D view can show finished places (#1097). Then the place takes the same spot, and the page around it stays as it is.
- **The ruleset names its screens** (`PlayScreens` in `ruleset.py`), and the pick is one choice per browser, like testing mode (D-020). A game that names none has the book alone.
- **Today's screen keeps working.** The leather book (D-190) stays the default until The Binnacle can do all it does, and stays the screen of the other settings.

**Mockups:** project files, `prototypes/pirate-ui-alternates-2026-12-23/proposals-3/`, the pictures named `binnacle-*` and `black-ink-*`. They are a direction, not a spec: the build gets its own plan from the `ui-ux` agent (D-132). Their action icons are stand-ins for the chosen set (D-322).

**Still open:**
- Whether the other pirate pages, such as Inventory, follow these looks or keep D-322's cloth and lettering.
- The light theme of both. Only the dark one is drawn.
- The sea fight's buttons. The mockups have an action, movement and End turn; in the game each of the six buttons is a whole round (D-295). The game's rules win: the screen shows those six, and no End turn or ring at sea.

**Why:** Andreas compared three proposals (The Slate, The Binnacle and Black Ink) and was shown one that joined the last two. On 25 December 2026 Andreas wrote "I think I like The Binnacle as is, actually.", then "I want you to add both The Binnacle and Black Ink." and "Old Black Ink." That the player picks between them in the settings, that The Binnacle is the default, and what fills the world until then is Claude's reading, and easy to change. This rules out Lookout's compass and tags, the joined version ("The Black Binnacle"), and two pages that are kept up apart.

**Status:** accepted; amended by D-361; amended by D-398 (no 3D view)
