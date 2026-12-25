# ai-gm

An AI game master for long-running solo campaigns: one shared engine, and standalone games built on it.

- **Each game is its own.** Its rules and world live in code under `src/aigm/rulesets/<id>/`. A game uses the engine; the engine never knows a game (D-383).
- **Persistent memory.** Every turn and entity is stored in SQLite and retrieved when relevant, so long campaigns stay coherent.
- **Split model roles.** A strong model narrates; cheaper models parse intent and extract state changes. Any provider can fill any role.

Built by two coding agents (Claude Code and Codex) coordinating through GitHub. Design happens in a separate planning project and lands in `docs/design/`.

| Start here | |
|---|---|
| `docs/design/00-vision.md` | What the game is |
| `docs/design/01-architecture.md` | How the engine works |
| `docs/workflow.md` | How the agents collaborate |
| [docs/playtests.md](docs/playtests.md) | How to run scripted play-tests |
| `docs/decisions/` | Decisions log (one file per decision) |
| `AGENTS.md` | Rules every agent follows |

```bash
pip install -e ".[dev]"
pytest
```

## Play a campaign

```bash
aigm new --ruleset simple_d6
aigm play campaign.sqlite3 --fake
```

Pass a file path to `aigm new` to choose a different campaign file.
You can also set the character's `--name` and the campaign's `--seed`.

In offline mode, enter prose for a scripted response or paste an action as JSON
to try the ruleset. For example, Simple d6 accepts
`{"kind":"test","params":{"attribute":"body","odds":"harder"}}`.

The `d20` ruleset reads a rules pack; see [docs/rules-packs.md](docs/rules-packs.md).

Each completed turn displays its estimated USD cost and is saved automatically.
Use `/rolls` to see the latest turn's dice, `/save` to confirm the save, and
`/quit` to leave. Run `aigm play` with the same file to resume.

## LLM providers

Install the extras for the providers you use with
`pip install -e ".[openai,anthropic]"`. The SDKs read `OPENAI_API_KEY`
and `ANTHROPIC_API_KEY` from the environment.

Create an `aigm.toml` with your chosen model IDs.

```toml
[models]
narrator = "openai:<strong-model>"
intent = "anthropic:<cheap-model>"
extractor = "anthropic:<cheap-model>"
```

Call `aigm.llm.load_models()["narrator"].create_provider(pricing)` with
a `Pricing` value containing that model's USD rates per million input and
output tokens. Each completion includes the vendor's token counts and an
estimated USD cost at those rates. Pass `json_schema` to request a JSON
object as completion text and validate it before using it to propose state changes.

To play with live providers, use `aigm play campaign.sqlite3`. It loads
`aigm.toml` from the current directory unless you pass `--config PATH`.
Add `[pricing.intent]`, `[pricing.narrator]`, and `[pricing.extractor]` tables
to that file, each with `input_per_million` and `output_per_million` set to
the configured model's USD rates per million tokens. Anthropic roles cache their
fixed prompt for an hour; set `cache_read_per_million` and
`cache_write_per_million` (the one-hour rate) too so cached tokens are priced
right (they default to the input rate). Five-minute writes are priced in code.
