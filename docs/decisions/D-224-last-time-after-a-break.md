# D-224 · "Last time" after a break

**Date:** 2026-12-22

**Decision:**
- When the player comes back to a campaign after six hours or more, the play page shows a "Last time" card above the turn where play stopped: the story so far (D-085), then up to three accepted jobs (the pinned one first, with its next step), then a "Play on" button. Issue #868.
- The break is measured in the browser, not on the server: the page always renders the card hidden, and a script compares the last visit time it keeps in local storage. It stays through a reload until a turn is played or "Play on" is pressed.
- No model call: the text is the stored story so far. A campaign with no story so far yet, or one that has ended, shows no card.

**Why:** A human GM opens each session with a recap (D-221). The story so far was written every five turns but only the narrator read it. Keeping the break test in the browser needs no change to the save file, so it must not be "fixed" into a server timestamp without a reason. It also means another device shows the card on its first visit, which is harmless.

**Status:** accepted
