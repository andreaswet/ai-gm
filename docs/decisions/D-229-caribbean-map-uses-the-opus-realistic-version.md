# D-229 · Caribbean map: build on the realistic Opus version

**Date:** 2026-12-23

**Decision:**
- **Which map.** Two makers (Claude Opus 5.6 and Astra 6.3) built the same corner of the Bahamas, New Providence and Nassau harbour, from one shared brief and one set of open data. We continue with the Opus version. The Astra version stops after its first round.
- **Look.** The Caribbean world map aims for a realistic look, close to an aerial photo: clear shallow banks, reefs with surf, pale limestone and plants placed by kind. This replaces the "Cozy" chart colours in D-212. The rest of D-212 stands: hexes stay hidden but are still counted, fog of war clears along the ship's wake, and sea fights keep their own hex board.
- **Kept from the trial.** The shared brief's rules carry on for later regions: a high-detail version that the iPhone opens first, a lighter phone version as the fallback, at most 512 MB of textures loaded at once, near and far terrain tiles swapped at 2,000 m, and only open data and our own models in the repo (golden rule 5). The test files stay out of the repo, in the project's files.

**Why:** Andreas compared the two versions on 2026-12-23. He found the Opus version "indistinguishable from a real aerial photo" and more practical to carry on with. It met every limit in the brief and fixed its review faults in one round. Astra's first round also met the limits, but it had land and sea only and still had faults to fix. Speed on the iPhone is not yet measured for either version, so it is no part of this choice. A slow phone result can change the detail settings, not the choice of version. This rules out the Cozy chart colours for the 3D map. A painted chart can still be used for the 2D Map tab.

**Status:** accepted; partly superseded by D-234 (the phone version is optional). Supersedes the look part of D-212.
