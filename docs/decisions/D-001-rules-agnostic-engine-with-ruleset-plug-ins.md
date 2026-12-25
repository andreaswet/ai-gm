# D-001 · Rules-agnostic engine with ruleset plug-ins

**Date:** 2026-11-30

**Decision:** Game mechanics live in `src/aigm/rulesets/<id>/` behind the `Ruleset` protocol. Core never imports a specific ruleset.
**Why:** Swap game systems without touching the engine; keep copyrighted systems out of the shared code.
**Status:** superseded by D-383
