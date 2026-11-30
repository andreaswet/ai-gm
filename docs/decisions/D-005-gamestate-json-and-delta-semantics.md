# D-005 · GameState JSON is the ruleset's `state`; delta semantics

**Date:** 2026-11-30

**Decision:** `GameState.to_json()` is exactly the `state` passed to `Ruleset.resolve`/`validate_delta`: `{"turn", "scene", "entities": {id: {"kind", ...attrs}}}`. Entity attributes are flat beside a reserved `kind` key, so rulesets read `state["entities"][id]["hp"]`. `apply_delta` is pure (returns a new state) and only checks structure; legality is `validate_delta`'s job. Ops on dotted paths: `set` (makes intermediate dicts), `add` (number += / list append / create if missing), `remove` (delete key, or a list element when `value` is given), `create` (fails if present). `path == ""` targets the whole entity; removing an entity also drops it from `scene.present`. `kind` changes only via a whole-entity `set`.
**Why:** One state format for storage and rulesets avoids a translation layer; pure deltas keep turns replayable.
**Status:** accepted
