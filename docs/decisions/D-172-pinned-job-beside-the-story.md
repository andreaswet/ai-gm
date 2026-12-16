# D-172 · A pinned job is kept beside the story, and a job may name its place

**Date:** 2026-12-16

**Decision:**
- **The player pins at most one accepted job** in the Jobs drawer (issue #585). The pin is kept in the campaign file in a small table of its own, not in game state and not as a turn. Pinning plays no turn, calls no model and is allowed while a roll waits. Nothing in a turn reads it.
- **Code decides what the pin shows.** A pinned job shows on top only while it is accepted. When it is done, failed, dropped or undone, the pin is ignored; the player can pin another. Pinning anything but an accepted job is refused.
- **A job may lead to a saved place.** The extractor may give a job offer a `place` ID (extractor v23). Code keeps it only when it names a saved place; otherwise the job has no place. The Map marks the most specific place of that place's chain that the map plots, with the word "Job", and the Jobs drawer links to it. Map positions come from the setting pack, so a place made in play shows on the map through the pack place it lies in.

**Why:** The pin is a choice of what to show, like a fold, so it must not change replay, undo or what the narrator reads, and it should not spend a turn or put a line in the story. Keeping it in the campaign file, not a browser cookie, lets it survive reloads and other devices. Rules out: a `pinned` field on the job (it would need a recorded turn to change) and a pin the narrator follows.

**Status:** accepted
