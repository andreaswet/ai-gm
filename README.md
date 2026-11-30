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
| `docs/decisions.md` | Decisions log |
| `AGENTS.md` | Rules every agent follows |

```bash
pip install -e ".[dev]"
pytest
```
