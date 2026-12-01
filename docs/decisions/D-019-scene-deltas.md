# D-019 · Scene deltas: location and who is present persist across turns

**Date:** 2026-12-01

**Decision:**
- `scene.location` and `scene.present` change only through **scene deltas**: `StateDelta`s whose `target` is the reserved ID `@scene` (`aigm.core.SCENE_TARGET`). Three forms: `set @scene location <entity ID | None>`, `add @scene present <entity ID>`, `remove @scene present <entity ID>`. `apply_delta` requires the entity to exist (for `set`/`add`), not already be present (`add`), or be present (`remove`); anything else on `@scene` is a `DeltaError`. Entity IDs starting with `@` are reserved and cannot be created. Removing an entity also clears it as the location. This extends D-005.
- The extractor (prompt `extractor.v2.md`, now the default) returns a `scene` report beside `deltas`: `location` (only if the player moved), `arrived`, `left`. The pipeline, not the model, turns it into scene deltas, after the extractor's entity `create`s so a new place or character exists first:
  1. A move to a different location is applied first.
  2. **People stay until they leave.** Only if the move applied, everyone present except the player and those in `arrived` is removed (left behind). Anyone in `left` is removed. Anyone in `arrived` who is not yet present is added.
  3. The player is never added or removed. A missing or empty report changes nothing.
- Every scene delta goes through `ruleset.validate_delta` and `apply_delta` like any other delta. A rejected one is dropped, logged and returned in `TurnResult.dropped` (D-008). Applied ones are logged in `Event.extracted`, so replay and `CampaignSession` catch-up rebuild the same scene. This widens D-008's "the extractor may only propose `create`" to also cover scene changes; it still cannot change entity attributes.
- Removed characters keep their entity record; they are just no longer sent to the narrator as present.

**Why:** Play tests showed the narrator only saw an NPC when the player's words matched her by search, and lost the player's location whenever the input didn't name it (#49). Nothing ever updated the scene. Reporting changes (rather than the full list of who is present) makes staying the default, so a turn whose narration names no one keeps the scene. Deriving "left behind" in code keeps the rule consistent instead of trusting the model to list everyone. It rules out the narrator changing the scene directly (D-003) and scene changes that skip validation.
**Status:** superseded in part by D-021 (who comes along on a move)
