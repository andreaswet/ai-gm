# D-411 · An open connection tells each screen when to look again

**Date:** 2026-12-28

**Decision:** Everyone at the table sees a change without reloading (#1296). `GET /api/v1/campaigns/{name}/live` stays open and sends the event `changed` (server-sent events, which browsers and the desktop app both have built in).
- **It never says what changed.** The screen then asks for the state (D-408), which already holds only what that player may see (D-410). So nothing can leak through the live connection.
- **A screen that was away catches up by itself.** The first `changed` comes as soon as a screen connects. A screen connects first and asks for the state on every `changed`, the first one included. A browser connects again on its own after a lost connection, but gives up for good after any answer that isn't 200, such as a 502 while the server restarts. **So the screen must open a new connection itself when the browser has given up** (`readyState` is `CLOSED`), waiting a little longer each time. When it gives up, it asks for the state: a 401 or 404 there means it should stop.
- **It also says when a turn is being told,** with the event `telling` (1, then 0 when it is done), since that can take a minute. It doesn't say whose turn it is. While it lasts, asking for the state waits until the turn is done.
- **Every request that may change a campaign counts,** from today's pages and from the interface, in one place (the web middleware). One change too many only makes the screens look again.
- **It ends when the player may not watch any more:** a replaced key, a lost seat or a deleted campaign. That is noticed at the next change, or within 15 seconds. Signing out doesn't end a connection already open on that device, so the screen closes it.
- **The count is in memory,** since one process serves every screen. Playing the same save file from the command line while the server runs isn't noticed. More than one server process would need something shared between them.
- **Stopping the server doesn't wait for open screens.** It gives a request 4 seconds to finish; Fly ends the process after 5.

**Not here yet:** today's pages still need a reload. It doesn't show another player's dice as they fall.

**Why:** WebSockets carry messages both ways, but actions already have their own requests with their own checks, and a second way in would need those checks again. Sending the changes themselves would mean working out what each player may see twice. Asking for the whole state every few seconds would be slower to show and more work for a small server.

**Status:** accepted
