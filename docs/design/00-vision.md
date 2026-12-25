# 00 — Vision

> Owned by the human and the planning project. Agents: read, don't edit, except to fix typos. Propose changes in an issue labelled `design`.

## Pitch
An AI game master that runs a campaign for one player over hundreds or thousands of turns without losing track of who's who, what happened, or what the rules say.

A shared engine carries standalone games, each with its own rules, world and look (D-383). The game being built on it now is **Pirate Borg**: you captain a pirate crew in a cursed Caribbean, sail where you like, say or click what you do, and live with what follows. The AI tells the story and plays the people. Code keeps the map, the rules and the dice.

## Pillars of the game (D-267)
1. **A game master, not a script.** The player can try anything. The game runs a campaign as closely as it can to how a skilled human game master would: it decides what is true before it tells it, says no with a reason and another way, keeps the world moving when the player doesn't, and lets the player's choices and the dice decide what happens (D-221).
2. **Story and map weigh the same.** The player sees where they are and what is near, and can still type whatever they like. Fights are tactical and seen from above (D-236, D-354).
3. **The book's rules, fairly rolled.** Mechanics are resolved exactly as the chosen ruleset defines them. The AI never fudges a roll, and death follows the book (D-122).
4. **A world that remembers.** People remember the player, threads get paid off, places stay as they were left, and nations hold grudges (D-249, D-256).
5. **Adventure first, told straight.** Most scenes are plain adventure in the book's own world. Horror and humour are both used sparingly, so each still lands. Humour comes from characters and bad luck, never from the GM winking at the player, and a death the player cares about is not joked about. Slavery is shown as a wrong, never traded and never a joke (D-260).

## What the engine keeps to
- **The game first.** The quality of the game comes before how general the engine is. Something moves into the engine only when a second game being worked on needs it (D-383).
- **Cheap to run.** About $0.03 per turn on default models (tracked per turn). Sailing calls no model.

## One round of play
1. Hear of something in port: a rumour, a job, a piece of a map.
2. Set a course and sail until something turns up.
3. Meet it: talk, chase, flee or fight, at sea or ashore.
4. Take what was won: cargo, silver, a ship, a secret.
5. Return to port to sell, repair, pay the crew and hear what changed.

## The first polished version (step 5 of D-262)
One island, its one town, one ship of the player's own, and the setting pack's existing adventure from start to finish, with finished art and sound. The place is chosen in D-262.

## Limits
- One player, playing alone.
- Designed for a computer first, in the browser, against a password-protected, cloud-hosted server (D-012, D-234). Whether the 3D view stays in the browser or becomes a desktop app is still open (D-236).
- Rolls and their results are always visible on request. Save, quit and resume later with full continuity.

## Out of scope
- Multiplayer and voice.
- New features for Dragonbane until Andreas says otherwise. It keeps working and gets bug fixes (D-383).

## Build order
Ten steps, one at a time (D-262). Andreas plays after step 2 and after step 5, and the work goes on only if it is fun.
