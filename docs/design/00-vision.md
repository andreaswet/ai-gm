# 00 — Vision

> Owned by the human and the planning project. Agents: read, don't edit, except to fix typos. Propose changes in an issue labelled `design`.

## Pitch
A text-first AI game master that runs a campaign for one player over hundreds or thousands of turns without losing track of who's who, what happened, or what the rules say.

## Pillars
1. **Faithful rules.** Mechanics are resolved exactly as the chosen ruleset defines them. The AI never fudges a roll.
2. **Long-term coherence.** NPCs remember the player, threads get paid off, consequences stick.
3. **Any system.** Swapping the ruleset swaps the game; the engine stays the same.
4. **Cheap to run.** Target: under ~$0.03 per turn on default models (tracked per turn).
5. **Plays like a human GM.** The game runs a campaign as closely as it can to how a skilled human game master would: it decides what is true before it tells it, says no with a reason and another way, keeps the world moving when the player doesn't, and lets the player's choices and the dice decide what happens (D-221).

## Player experience (MVP)
- Start a campaign: pick a ruleset and a setting pack, create a character.
- Each turn: player types what they do → engine resolves any mechanics → narrator describes the result. In combat a ruleset can also offer buttons; the text box stays open (D-035).
- Rolls and their results are always visible on request (`/rolls`).
- Save, quit, resume later with full continuity.

## Web play (milestone 2)
Play from a browser, designed for desktop first (D-234), against a password-protected, cloud-hosted server. See D-012.

## Out of scope for MVP
- Image generation, voice, multiplayer.
- Combat maps / grid tactics.

## Open questions (for the planning project)
- First "real" ruleset after the reference `simple_d6`?
- Setting packs: format and how much lore the narrator gets per turn?
- How much player-facing mechanical detail by default?
