# D-419 · A shared front end, built beside today's pages

**Date:** 2026-12-28

**Decision:** The new screens (D-402) live in `front/`, written in TypeScript with Preact and built with Vite. `front/shared/` holds what the browser version and the desktop app both use: the requests to the game's interface, the live connection, signing in and the list of campaigns. `front/browser/` holds the browser's own screens, and the app gets a folder of its own beside it (#1338).
- **The server hands out the built files at `/play`,** beside today's pages, which stay until the new ones can do everything. The built files are not in git: `npm run build` makes them, the Docker image builds them itself, and the rest of the server works without them.
- **Each game brings its own look,** in the folder `look/` of its package: `look.css` with its fonts. The shared screens name parts and never a game. Anyone can fetch these files, so nothing private goes there.
- **The page holds no campaign data,** so it is the same for everybody. Everything comes from `/api/v1`, which checks who is asking (D-410).
- **Only the server's own files may run or load** on these pages, since they show words from the AI. 3D and physics may need one more permission, which #1337 adds if so.
- **The platform's own look has a light and a dark version** (D-074). A game's look may be dark on every device, as Pirate Borg's draft is.
- **A page that is older than the server says so** and offers a reload, never by itself, so nobody loses what they were writing.

**Why:** Today's pages are drawn by the server and have no part an app could share. Plain JavaScript without a build was considered, but type checks catch a changed interface before a player does, and the 3D code needs a bundler anyway. Preact does what React does at a fraction of the size.

**Not here yet:** the story, party and plain layout (#1336), the 3D table (#1337) and the app (#1338). Pirate Borg's look here is a draft; it gets the look of the ship's wheel, the concept Andreas chose on 28 December (#1299).

**Status:** accepted
