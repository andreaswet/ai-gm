# D-074 · The web app's look: one set of theme tokens, light and dark

**Date:** 2026-12-09

**Decision:** The web app has one look in two versions, "illuminated book" (light) and "candlelight" (dark), which Andreas picked from mockups. Every colour, corner and shadow comes from the tokens at the top of `theme.css`; the dark version only swaps tokens under `[data-theme="dark"]`, so no rule elsewhere names a colour. `theme.js` loads in the head and sets the theme from the choice saved on the device, or from the device's own setting when nothing is saved. The Settings menu in the top bar is on every signed-in page and holds the light/dark switch and Sign out; a page can add its own entries (the play page adds Testing mode). The campaign's views (Play, People, Map, Story) are tabs in the top bar. On the play page the people in the scene are a strip above the story, and a side card on wide screens. Static files carry a version in their address, because browsers keep them for a day.

**Why:** A hard-coded colour in a new rule would look right in one version and wrong in the other, so new styles must use the tokens. The theme is kept on the device, not on the server, because it is a display choice like Testing mode (D-020) and must never touch a campaign's state. The fight panel still docks without covering the story (D-035, D-040) and the dice stay on the right-edge tab (D-065).

**Status:** accepted; amended by D-361
