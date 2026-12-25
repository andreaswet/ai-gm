# 01 — Architecture

## Layout
```
src/aigm/
  ruleset.py        # Ruleset protocol + shared data types (the plug-in contract)
  dice.py           # seeded, logged dice
  registry.py       # discover/load rulesets by id
  core/             # GameState, entities, events (ruleset-agnostic)
  memory/           # SQLite store + retrieval
  llm/              # provider interface, adapters, fake provider
  pipeline/         # the turn loop
  session/          # game API for front ends: open/create, play turns, history (D-012)
  cli/              # terminal front end over session/
  rulesets/<id>/    # the home of one game: its rules, world systems and prompts (D-383)
prompts/            # the engine's versioned prompt templates; a game keeps its own in its folder
```

Dependency direction: a game may import the engine, and the engine never imports or names a game; it goes through `registry` and `ruleset.py`. Games never import each other (D-383).
The engine still holds a little that only the pirate game uses: the interfaces a campaign needs for the party's ship (`Sails`, `CargoHolds`), the nations in `core/standing.py`, the attribute names the extractor must not see, and the pirate screens in `web/`. It moves when work touches it anyway. Add no more of it; `tests/test_world.py` fails when the engine's Python, the web screens aside, imports or names a game.
A game may act at a few fixed moments of the turn, through the `World` it offers (`pipeline/world.py`): the pirate game's is `rulesets/d20_dr/world/turns.py`. Add a moment only when a game needs it. Fields that only one game reads in a setting pack are listed in that game's `PACK_FIELDS`.
Front ends (`cli/`, later the web app) depend on `session/` and hold no game logic; `session/` never imports a front end.

## The turn pipeline
```
player text
  │
  ▼
1. Intent parser (cheap model) ── outputs JSON matching ruleset.action_schema()
  │                                (or "freeform" if no mechanics apply),
  │                                plus the foes fighting the player (D-033)
  ▼
2. Ruleset.resolve(action, state, dice) ── deterministic, seeded
  │      returns Resolution: outcome facts + StateDeltas + roll log
  │   a waiting roll: if Ruleset.choices(...) offers any for the player's roll,
  │   the turn pauses until the player picks (Ruleset.choose) or continues (D-038)
  │   then, if anyone fights the player:
  │   Ruleset.upkeep(state, dice) ── rules that run every turn (death rolls)
  │   Ruleset.resolve_attacks(action, resolution, state, dice) ── the foes' attacks
  ▼
3. Apply deltas → GameState; write Event to memory
  ▼
4. Retrieve memory relevant to this scene (entities present, FTS hits)
  ▼
5. Narrator (strong model) ── gets resolution facts + retrieved memory + scene;
  │                           writes prose. Cannot change state.
  ▼
6. State extractor (cheap model) ── reads narration, proposes new facts
                                    (new NPC, location detail); validated by
                                    ruleset.validate_delta() before storing
```

## The ruleset contract (`src/aigm/ruleset.py`)
A ruleset provides:
- `id`, `name`, `version`
- `character_schema()` / `new_character(spec)` — what a character sheet is
- `action_schema()` — JSON schema of actions the intent parser may emit
- `resolve(action, state, dice) -> Resolution` — the mechanics
- `choices(action, resolution, state) -> list[Choice]` — what the player may do after
  their roll, such as push; empty means no pause (D-038)
- `choose(action, resolution, pick, state, dice) -> Resolution` — apply the player's pick
- `resolve_attacks(action, resolution, state, dice) -> Resolution` — the foes in
  `action.foes` attack the actor after its action; returns the whole turn's resolution
- `upkeep(state, dice) -> Resolution | None` — rules that run once a turn whatever the
  player does, after their action and before the foes' attacks, such as death rolls
- `campaign_over(state, pcs) -> bool` — no player character is left; the story stays
  readable but no turn can be played
- `health(character) -> (hp, max_hp) | None` — for display and play-test checks
- `validate_delta(delta, state)` — reject impossible state changes
- `narration_brief(resolution) -> str` — plain-language facts for the narrator

`tests/test_ruleset_contract.py` runs against every registered ruleset.

## Memory
SQLite, one file per campaign.
- `events` — every turn: input, action, resolution, narration, seed, tokens, cost
- `entities` — characters, places and items; JSON attributes; last-seen turn
- `campaign` — ruleset, seed, player, starting state and setting
- FTS5 index over event narration and entity names, labels and descriptions, with word forms ("goblins" finds "goblin"); embeddings can be added later behind the same `retrieve()` interface.
- One current schema, no upgrade steps: a save from another schema version is refused with a clear message (D-034).

## Model roles
Configured in `aigm.toml`, any provider per role:
```toml
[models]
narrator  = "openai:<strong-model>"
intent    = "anthropic:<cheap-model>"
extractor = "anthropic:<cheap-model>"
```
