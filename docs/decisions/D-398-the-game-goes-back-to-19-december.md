# D-398 · The game goes back to 19 December 2026

**Date:** 2026-12-27

**Decision:** Andreas said on 2026-12-27: "I want the game to return to the state it was about a week ago", and to delete everything done since. The repository goes back to commit `7cc18976cb`, the last one on `main` before 20 December, in one ordinary commit.
- **Everything goes back together:** code, tests, prompts, design documents, these decisions, the agents' rules and the skills. Dragonbane stays, as it was then.
- **Nothing is lost on GitHub.** The version before this change is commit `7eb18b3e`. Reverting this change's commit brings all of it back.
- **Decision numbers 205 to 397 stay used.** They belong to decisions taken between the two dates and are only in the history. New decisions start at 399, so that an old number never means two things.
- **The 3D map of the Caribbean stays.** It was never in the repository. Its files, and copies of the decisions about it, are in `caribbean-map/` in the project files.
- **Campaigns opened since 22 December can't be opened** by this version, because their save format is newer. Their files are left alone, and the message tells the player to keep them.

**Why:** Andreas wants to go on from the earlier game. An ordinary commit instead of a rewritten history keeps today's version within reach. This rules out bringing back work from the week in between without Andreas asking for it.

**Status:** accepted
