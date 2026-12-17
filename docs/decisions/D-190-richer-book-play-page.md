# D-190 · The play page as a richer book

**Date:** 2026-12-17

**Decision:** Andreas picked the "richer book" direction from three mockups (bolder game, richer book, cleaner and simpler), with rectangular portraits. The play page now looks like an open book on a leather cover:
- The page around the book is leather; the top bar's tabs sit on it in gilt italic, the open tab between two flourishes.
- Pages have a faint paper grain and a gilt double rule. On wide screens (80rem and up) the book is two pages with a spine shadow: the left page holds the place (name, region and time, flourish), the scene's opening with its illuminated initial and the place description, then the people in the scene as a row of framed portraits (smaller, HP only, from five people); the right page is the story and the text box. In a fight the left page goes back to a narrow list of people with the place heading in the story, so the fight panel fits to the right of the book.
- The docked "Latest rolls" card of D-076 is gone: each turn's rolls already show as a gloss line in the story, and the Dice edge tab (D-065) still opens the full dice. This supersedes the docked card in D-076.
- Loot is one framed line ("On Cutpurse: Club, Leather") with its actions on one row on wide screens: Take all, or pick one and Take.
- The place name is red and centred, with the time as a quiet italic line and a flourish under it. The opening letter is an illuminated initial.
- The player's words are a red rubric with a pilcrow in the margin. A turn's rolls read as one gloss line under the words, not a boxed slip.
- Tool buttons under the story are red italic words; the text box is a ruled line with a quill; Send and other main buttons on this page are a round red seal.
- Party portraits are upright rectangles in a gilt double frame. On a phone a party card lies on its side: framed portrait, then name and bars.
- The palette is richer in both themes (deeper rubric red, gilt, lapis blue, verdigris green). In the dark theme the accent is a warm rubric red instead of gold, to match the chosen mockup.

Everything comes from tokens in `theme.css` (D-074); the grain and leather are tokens too. Mockups: `prototypes/redesign-2026-12-17/` in the project files.

**Why:** The first proposal kept the old look and was rejected. A book is what the game already is (D-028); the richer version makes that visible without moving any information, so the order and limits in `docs/ui-guide.md` still hold. Andreas first saw a version that only restyled the old layout and asked for it to match the mockup, so the place and portraits moved to the left page. Drawers, the roll card (D-155) and the dice tab (D-065) are unchanged.

**Status:** accepted
