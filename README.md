# ai-gm

A rules-agnostic AI game master for long-running solo campaigns.

- **Rulesets are plug-ins.** Game mechanics live in code under `src/aigm/rulesets/`; the engine core knows only the `Ruleset` interface.
- **Persistent memory.** Every turn, entity and plot thread is stored in SQLite and retrieved when relevant, so long campaigns stay coherent.
- **Split model roles.** A strong model narrates; cheaper models parse intent and extract state changes. Any provider can fill any role.

Built by two coding agents (Claude Code and Codex) coordinating through GitHub. Design happens in a separate planning project and lands in `docs/design/`.

| Start here | |
|---|---|
| `docs/design/00-vision.md` | What the game is |
| `docs/design/01-architecture.md` | How the engine works |
| `docs/workflow.md` | How the agents collaborate |
| `docs/decisions/` | Decisions log (one file per decision) |
| `AGENTS.md` | Rules every agent follows |

```bash
pip install -e ".[dev]"
pytest
```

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
