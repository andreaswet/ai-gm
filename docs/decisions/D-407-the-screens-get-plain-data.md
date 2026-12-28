# D-407 · The new screens get plain data from the server

**Date:** 2026-12-28

**Decision:** The browser and desktop versions (D-402) read the game as JSON under `/api/v1`, and draw it themselves (#1294).
- **One state for the whole play screen.** `GET /api/v1/campaigns/{name}` gives the play screen in one go, and every turn, button, choice and undo answers with the new state. A screen never has to work out what changed.
- **Words and numbers, never HTML.** Narration comes as paragraphs with who speaks, and runs of bold or italic text. A fight's board comes as cells and pieces, for square and hex boards alike. A game with its own kind of board gives that data beside its picture.
- **Version 1 only grows.** Apps already out read these names. Names may be added. Renaming or removing one, or changing what it means, needs a `/api/v2`. The names are listed in `tests/test_api.py`, and every ruleset is checked against them.
- **`/api/version` is public**, so an old app can ask its player to update it before signing in.
- **The same sign-in cookie as the pages.** A request that changes something must be sent as `application/json`. Another website can't send that without the server's leave, which we never give, so no form token is needed. **An app must therefore load from the server or send its requests outside the web page**; don't open the server to other sites to make one work.
- **While a roll waits, only choosing works.** The other buttons in the data are for afterwards, and a press is refused with a line that says so.
- **Hidden notes stay on the server:** raw sheets, what the narrator is told, rejected facts and costs are not in the data.

**Not here yet:** making heroes, playing on after every hero died, the map, the people list and their last known places, and changing bonds, pins and portraits. The new screens add them as they need them. Until then the state only says which hero is being made. Logins for each player are #1295.

**Why:** Two front ends that each read HTML made for today's pages would break on every change to a page, and an installed app can't be changed at the same moment as the server. Today's pages keep working, and share the code that plays a turn. This rules out sending ready-made pictures or HTML to the new screens, and game rules in them.

**Status:** accepted
