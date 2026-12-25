# D-354 · The pirate game's play screen is The Binnacle

**Date:** 2026-12-25

**Supersedes:** D-231 (Lookout). What still holds from it is repeated here. Where other decisions name Lookout or D-231 as the play screen, they now mean this one.

**Amends, for the play screen only:** D-322's cloth panels and its lettering.

**Decision:** The play screen follows the mockup called "The Binnacle", its look and its layout, as drawn.
- **One layout for exploring, land fights and sea fights.** The 3D world fills the screen. The story stands in a pane at the right, about 29% wide, with the typing field at its foot. The party is bottom left, the actions are beside it with End turn after them, and the turn order is at the top.
- **The story folds away.** The typing field and the latest sentence stay.
- **The look.** Dark glass, thin brass lines with the marks of a ship's instrument, oval portraits. Bellefair for names and large numbers, Spectral for the story. Red still means only harm and foes.
- **The ring around End turn** shows what is left of the turn, and what the chosen action will use.
- **The screen stays quiet.** Reach, chance to hit and lines of fire show only for the chosen action. There are no suggested actions and no instructions. Things that can be touched light up when pointed at, or all at once with the lantern button. A tap can do all that a mouse can.
- **The action bar leaves while an enemy moves.** In the close view of a blow only the die, the damage and the target's health show.
- **Not built yet.** Andreas put building the interface off until later. It is then built in one go, with the 3D client inside Play. Until then Play keeps the leather book (D-190), and nobody restyles it piece by piece.

**Mockups:** project files, `prototypes/pirate-ui-alternates-2026-12-23/proposals-3/`, the pictures named `binnacle-*`. They are a direction, not a spec: the build gets its own plan from the `ui-ux` agent (D-132). Their action icons are stand-ins for the chosen set (D-322).

**To settle before it is built:**
- Whether the other pirate pages, such as Inventory, follow this look or keep D-322's cloth and lettering.
- A light theme. Only the dark one is drawn.
- The sea fight's buttons. The mockup has an action, movement and End turn; in the game each of the six buttons is a whole round (D-295).

**Why:** Andreas compared three proposals (The Slate, The Binnacle and Black Ink), asked for one that joined Black Ink's look with The Binnacle's layout, was shown it, and wrote on 25 December 2026: "I think I like The Binnacle as is, actually." This rules out Lookout's compass and tags, the joined version ("The Black Binnacle") and Black Ink's torn sheets and blackletter for this screen.

**Status:** accepted
