# D-207 · The extractor drops far-away people

**Date:** 2026-12-21

**Supersedes:** D-151's line "People always keep their line", for people at far places.

**Decision:**
- The extractor's list of existing entities leaves out the one-line entry of a character whose last known place is outside the broadest region around the player and around each lead's place: the same places D-151 already leaves out. A character never seen anywhere is judged by their home instead.
- Everyone else keeps D-032's and D-151's shape: full records for the scene, the place chain, leads, memory search hits and the rest of D-151's list; one line for each other person, including anyone with no known place.
- Memory search still finds a far-away person by name, so when the narration or the player names them they come back in full, and the extractor reuses their record instead of making a new one.
- When the player is in no region, nothing is left out, as for places.

**Why:** The list grew with every person ever met. A synthetic world of 5,000 people sent the extractor about 190,000 characters of short lines every turn (issue #807). Andreas chose to drop people in far regions (2026-12-21), because places already work this way and name search finds the rest. This rules out sending lines for every person again; if a far person is missed in play, widen memory search before adding them back.

**Status:** accepted
