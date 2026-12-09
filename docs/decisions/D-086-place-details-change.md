# D-086 · A place's details change after a lasting change

**Date:** 2026-12-09

**Amends:** D-030 ("the description doesn't change during play").

**Decision:**
- The extractor may `set` a place's `description`, or one of its existing text details, when a lasting change makes it untrue: a lock picked open, a door broken, an inn burned, a lair cleared out. It writes how the place is now, instead of adding a second detail that contradicts the first. A passing state (a fire lit, a crowd gathered) is not a lasting change.
- Code keeps the limits: the description stays at most 60 words, and only an existing text detail can be rewritten. A place's `scale`, `inside`, `name` and `label` never change this way, and fields kept by code (such as `crimes`) stay code-only.
- A setting pack's own files stay read-only; only the campaign's copy of the place changes.

**Why:** "The cellar door is locked" and "the cellar door is open" sat side by side, and a destroyed building kept its old description (issue 308). D-030 kept descriptions fixed so they wouldn't drift; allowing a rewrite only after a lasting change keeps that aim while letting the world stay true.

**Status:** accepted
