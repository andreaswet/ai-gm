# D-190 · The play page as a richer book

**Date:** 2026-12-17

**Decision:** Andreas picked the "richer book" direction from three mockups (bolder game, richer book, cleaner and simpler), with rectangular portraits. The play page now looks like an open book on a leather cover:
- The page around the book is leather; the top bar's tabs sit on it in gilt italic, the open tab between two flourishes.
- Pages have a faint paper grain and a gilt double rule. On wide screens (the docked layout of D-076) the people in the scene are the left page and the story the right page, with a spine shadow between them. The fight panel and the docked rolls stay as cards on the right.
- The place name is red and centred, with the time as a quiet italic line and a flourish under it. The opening letter is an illuminated initial.
- The player's words are a red rubric with a pilcrow in the margin. A turn's rolls read as one gloss line under the words, not a boxed slip.
- Tool buttons under the story are red italic words; the text box is a ruled line with a quill; Send and other main buttons on this page are a round red seal.
- Party portraits are upright rectangles in a gilt double frame. On a phone a party card lies on its side: framed portrait, then name and bars.
- The palette is richer in both themes (deeper rubric red, gilt, lapis blue, verdigris green). In the dark theme the accent is a warm rubric red instead of gold, to match the chosen mockup.

Everything comes from tokens in `theme.css` (D-074); the grain and leather are tokens too. Mockups: `prototypes/redesign-2026-12-17/` in the project files.

**Why:** The first proposal kept the old look and was rejected. A book is what the game already is (D-028); the richer version makes that visible without moving any information, so the order and limits in `docs/ui-guide.md` still hold. Layout, drawers, the roll card (D-155) and the dice tab (D-065) are unchanged, which keeps this a restyle rather than a new screen.

**Status:** accepted
