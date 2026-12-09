# D-090 · Each place keeps what people there say about the player

**Date:** 2026-12-09

**Decision:**
- A place may keep one `talk` line about the player, at most 25 words, written only by code.
- The extractor reports `place_talk` when the player did a big deed in a place or one became known there, or after a crime there (D-083): the place's ID, the whole new `line`, and why: a short `deed` (at most 15 words) or the number of a saved crime at that place. Code checks the place, the limits and the crime, and changes a place's line at most once a turn. A crime saved the same turn may be named.
- The narrator brief shows the line of the place the player is in and of the places it is inside. People there who have heard of the player (`knows_player`, D-070) act on it.
- Story only, no dice change.

**Why:** `heard` said someone had heard of the player, but not what (issue 311). Keeping one line per place in code makes fame and infamy last (golden rule 7) while keeping the brief short.

**Status:** accepted
