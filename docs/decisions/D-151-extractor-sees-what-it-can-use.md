# D-151 · The extractor sees only what it can use

**Date:** 2026-12-16

**Decision:** The extractor's list of existing entities keeps the D-032 shape (full records for
the scene, the place chain and memory search hits; one line for everyone else) but leaves out
what it cannot use:
- Map positions of places.
- Most of a person's sheet. It gets only `wants` and `secret`, the two sheet fields its prompt
  refers to. The public fields are already in `description`; the rest are for the narrator.
- Lines for places outside the broadest region around the player. Memory search still finds such
  a place in full when the turn names it. People always keep their line, so a returning person
  is recognized (D-032 says recognition comes first).

**Why:** Sheets made a present person's record several hundred tokens long, paid on every turn,
and the list of map places grew with the setting, not with the scene. This rules out sending the
extractor whole sheets again; if it needs another sheet field, add that field to
`EXTRACTOR_SHEET`.

**Status:** accepted
