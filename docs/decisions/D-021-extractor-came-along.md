# D-021 · Extractor reports who comes along on every turn

**Date:** 2026-12-01

**Decision:** Supersedes D-019 in part: how the pipeline decides who comes along when the player moves. The rest of D-019 stands.
- The extractor prompt `extractor.v3.md` is the new default. Its `scene` report has a **required** list `came_along`: the IDs of present characters who move with the player, or an empty list when nobody comes along or the player didn't move. `EXTRACTOR_SCHEMA` requires `scene`, and `came_along` inside it, so the model has to decide on every turn instead of remembering a side rule about `arrived`.
- On a move that applied, the pipeline keeps the player, everyone in `came_along`, and anyone present who is also listed in `arrived`. Everyone else present is left behind. Then `arrived` adds new people and `left` removes people, as in D-019. IDs in `came_along` that are not present are ignored (adding people is `arrived`'s job); the player is ignored.
- **Missing or invalid `came_along` on a move:** it is dropped and logged in `TurnResult.dropped` with the reason `scene 'came_along' missing or invalid on a move`, and the pipeline falls back to D-019's rule: present characters listed in `arrived` come along, everyone else is left behind. This keeps turns played with `extractor.v2` replaying to the same scene.
- Without a move, `came_along` changes nothing and is not checked.
- `extractor.v3` also asks for a short `name` on every new character or place, so they don't show only as an ID.

**Why:** In a play test on Haiku (#62) the barmaid went down to the cellar with the player in the story, but the scene dropped her: Haiku didn't follow v2's instruction to repeat companions in `arrived`. A required field makes "who comes along" an explicit answer every turn, so the cheaper model can track the scene. The fallback picks D-019's behaviour rather than "everyone stays", because a move with no answer is more often a walk away from a room's occupants than a walk with all of them, and it keeps old turns replayable. It rules out a move silently keeping or losing companions without a logged reason.
**Status:** proposed
