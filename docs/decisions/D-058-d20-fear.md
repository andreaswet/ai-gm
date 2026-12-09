# D-058 · d20 fear attacks

**Date:** 2026-12-09

**Decision:** Fear is a GM-called test of the pack's WP attribute. The optional
`[fear]` table supplies eight ordered consequences, including any condition,
WP dice and special effect. Each character tests once per fear attack, including
when a scream spreads it. A PC can push before the D8 is drawn. The turn loop
offers optional ruleset hooks for a declined choice and a compelled turn.

Code stores rage, paralysis and panic on the sheet until the relevant turn.
Rage uses the source's entity ID when it can be attacked. Fear shares the fight's
relative distances and treats scene presence as sight and hearing where the engine
has no finer information. Party IDs and present characters flagged `companion`
identify who can be affected by the group consequences. Only player-controlled
characters can push.

**Why:** The GM judges the sight, while the pack and seeded dice determine the
consequences. The same fear entry point can serve a monster attack in a later
issue. Keeping compelled reactions on the sheet preserves them across turns and
across a save.

**Status:** accepted
