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
  web/              # today's pages, and the data interface for the new screens (D-408)
  rulesets/simple_d6/  # the practice game, part of the platform
prompts/            # versioned prompt templates
front/              # the new screens: shared/ for both versions, browser/ for the browser (D-419)
games/<id>/         # one game: its package file, code (aigm_<id>/), look, prompts and tests
```

The platform is `src/aigm`; each folder in `games/` is a package loaded on top of it (D-399). A game names its ruleset in the `aigm.games` entry point group of its `pyproject.toml`, and `registry` finds the games that are installed. After a new game or a changed `pyproject.toml`, install it again.
Dependency direction: `games → ruleset.py ← core/memory/llm/pipeline`. Nothing in the platform imports or names a specific ruleset; it goes through `registry`. Games never import each other. `tests/test_layering.py` checks both.
Tests that need one game are in `games/<id>/tests/`; the rest must pass without `d20` and `d20_dr`. CI runs the platform with both deleted, and each game with the other deleted.
Front ends (`cli/`, `web/`) depend on `session/` and hold no game logic; `session/` never imports a front end.
The browser and desktop screens (D-402) get everything as JSON from `web/api.py`, under `/api/v1`: signing in, campaigns, a campaign's state, its story, and playing a turn. `web/screen_data.py` builds the state, `web/journal.py` finds earlier turns by their words, and `web/turns.py` plays turns for both the pages and the interface (D-408). `web/players.py` keeps who is invited and which heroes they control; `web/api.py` checks every action against it (D-410). `web/live.py` tells every open screen when to ask for the state again (D-411). `session/held.py` keeps what went into a turn that waits for a choice or a throw, and runs it again up to the next stop (D-412). `front/` is built into `web/front/` and handed out at `/play` by `web/front.py`; each game's own look is in its package's `look/` (D-419).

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
  │   the turn pauses until the player picks (Ruleset.choose) or continues (D-038);
  │   on a screen that throws, it also stops before each roll of a hero (D-412)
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

A game may have systems of its own, such as a treasure deck or a sea chart. They act through
`OwnSystems` (`src/aigm/pipeline/own.py`): a few moments of the turn at which the platform
asks the game, without knowing what the systems are (D-399). The fields such a system adds to
a setting pack are the game's too: it lists them in `PACK_FIELDS`, each with its check, and
the platform only calls the check (`registry.pack_fields`).

`tests/test_ruleset_contract.py` runs against every registered ruleset.

## Memory
SQLite, one file per campaign.
- `events` — every turn: input, action, resolution, narration, seed, tokens, cost
- `entities` — characters, places and items; JSON attributes; last-seen turn
- `campaign` — ruleset, seed, player, starting state and setting
- FTS5 index over event narration and entity names, labels and descriptions, with word forms ("goblins" finds "goblin"); embeddings can be added later behind the same `retrieve()` interface.
- One current schema. Versions 8 and 9 are upgraded when opened (D-410); any other is refused with a clear message (D-034).

## Model roles
Configured in `aigm.toml`, any provider per role:
```toml
[models]
narrator  = "openai:<strong-model>"
intent    = "anthropic:<cheap-model>"
extractor = "anthropic:<cheap-model>"
```
