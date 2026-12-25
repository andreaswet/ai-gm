# D-361 · The Book goes, and the game is dark only

**Date:** 2026-12-25

**Amends:** D-354 (the Book is no longer the default, nor the other settings' screen; the light theme is no longer open), D-074 (one set of colours instead of two), D-190 (the leather book goes once nothing needs it), D-250 (one wall, one sail) and D-322 (tarred canvas only, no sailcloth in light).

**Decision:**
- **Every page is dark.** The light colours and the switch between light and dark are gone, for every game and every page. The dark values that were there stay as they are. Colours still come only from the tokens at the top of `theme.css` and of each play screen's own file.
- **The Binnacle is the pirate game's screen from now on.** Nothing has to be picked. The menu offers a choice of screens only when there is more than one, which is when Black Ink arrives.
- **The Book goes in steps, so that every campaign can be played all the time.** The Play page falls back to it only for what The Binnacle cannot show yet: land fights, sea fights, the few panels that dock beside the story, and the campaigns of the other games. Each of these moves over in a pull request of its own (#1152), and the last one deletes the Book's layout, its leather and its paper.
- **The other games get The Binnacle too,** until one of them gets a screen of its own. Then there is one Play page for every game.

**Not decided here:** how the other pages look (campaigns, character creation, Inventory, Map, Story, People). They keep their dark colours until they are rebuilt.

**Why:** Andreas wrote on 25 December 2026: "Please remove the book and dark book layouts, make Binnacle dark mode only." That the light colours go from every page, and that the other games move to The Binnacle, is Claude's reading: a switch that changes every page but the one you play on would be odd, and a game whose only screen is deleted cannot be played. This rules out a light version of Black Ink, and keeping the Book for one game.

**Status:** accepted
