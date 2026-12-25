# D-190 · The play page as a richer book

**Date:** 2026-12-17

**Decision:** Andreas picked the "richer book" direction from three mockups (bolder game, richer book, cleaner and simpler), with rectangular portraits. The play page now looks like an open book on a leather cover:
- The page around the book is leather; the top bar's tabs sit on it in gilt italic, the open tab between two flourishes.
- Pages have a faint paper grain and a gilt double rule. On wide screens (80rem and up) the book is two pages with a spine shadow: the left page holds the place (name, region and time, flourish), the scene's opening with its illuminated initial and the place description, then the people in the scene as a row of framed portraits that fill the page: the fewer people, the bigger the frames (each also shrinks to fit a smaller window), with HP and the ruleset's first other bar under each (smaller frames and HP only from five people); the right page is the story and the text box. In a fight the left page goes back to a narrow list of people with the place heading in the story, so the fight panel fits to the right of the book.
- The docked "Latest rolls" card of D-076 is gone: each turn's rolls already show as a slip in the story, and the Dice button in the tool row opens the full dice. This supersedes the docked card in D-076.
- Loot is a line of the story ("On Cutpurse: Club, Leather") with Take all and one "Take …" button per thing; from the sixth on they sit behind "More things (N)". No picker, no box.
- The place name is red and centred, with the time as a quiet italic line and a flourish under it. The opening letter is an illuminated initial.
- Three kinds of text look different in the story: the player's words are a red italic rubric with a pilcrow (the only italic besides the place description); what the dice decided is an upright slip with a gilt edge on a tinted ground; narration is plain body text.
- The tool row, the text box and Send are one framed control. Every button on the page has the same corner (slightly rounded, D-200) and a red edge; the main one is filled. Dice is a button in the tool row on every screen, and in the tool row shown when no text box is (a waiting roll, the end); the right-edge Dice tab of D-065 and D-074 is gone.
- Party portraits are upright rectangles in a gilt double frame. On a phone a party card lies on its side: framed portrait, then name and bars.
- The palette is richer in both themes (deeper rubric red, gilt, lapis blue, verdigris green). In the dark theme the accent is a warm rubric red instead of gold, to match the chosen mockup.

Everything comes from tokens in `theme.css` (D-074); the grain and leather are tokens too. Mockups: `prototypes/redesign-2026-12-17/` in the project files.

**Why:** The first proposal kept the old look and was rejected. A book is what the game already is (D-028); the richer version makes that visible without moving any information, so the order and limits in `docs/ui-guide.md` still hold. Andreas first saw a version that only restyled the old layout and asked for it to match the mockup, so the place and portraits moved to the left page. Drawers and the roll card (D-155) are unchanged.

**Status:** accepted; for the pirate game amended by D-322; amended by D-361
