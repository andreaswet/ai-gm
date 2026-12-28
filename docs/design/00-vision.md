# 00 — Vision

> Owned by the human and the planning project. Agents: read, don't edit, except to fix typos. Propose changes in an issue labelled `design`.

## Pitch
A virtual tabletop run by an AI game master, for one player or a group. It runs a campaign over hundreds or thousands of turns without losing track of who's who, what happened, or what the rules say.

## Pillars
1. **Faithful rules.** Mechanics are resolved exactly as the chosen ruleset defines them. The AI never fudges a roll.
2. **Long-term coherence.** NPCs remember the player, threads get paid off, consequences stick.
3. **Any system.** Swapping the ruleset swaps the game; the engine stays the same.
4. **Cheap to run.** Target: under ~$0.03 per turn on default models (tracked per turn).

## Player experience (MVP)
- Start a campaign: pick a ruleset and a setting pack, create a character.
- Each turn: player types what they do → engine resolves any mechanics → narrator describes the result. In combat a ruleset can also offer buttons; the text box stays open (D-035).
- Rolls and their results are always visible on request (`/rolls`).
- Save, quit, resume later with full continuity.

## Two versions (D-402)
Planned: a browser version, phones included, and a desktop app. They will share the server, the campaigns and the 3D table, and each will have its own screens. Both will offer a 3D table and a plain layout. Players will throw their own dice; the AI never rolls for them.

Today's pages (D-012) stay until the new screens replace them.

## Out of scope for MVP
- Image generation and voice.

Playing in a group and battles on a map were out of scope for the MVP and are now planned (D-402, D-400).

## Open questions (for the planning project)
- First "real" ruleset after the reference `simple_d6`?
- Setting packs: format and how much lore the narrator gets per turn?
- How much player-facing mechanical detail by default?
