---
name: process-devnotes
description: Use when Andreas asks to "process new notes" (or developer notes, in-game notes, F1 notes) for ai-gm. Reads new notes from the private andreaswet/ai-gm-devnotes repo and fixes each one in its own PR.
---

# Process new developer notes (D-188)

Notes come from the F1 note window in the game. Each is `notes/<id>.json` with a picture `notes/<id>.jpg` in the private repo `andreaswet/ai-gm-devnotes`.

## Steps
1. Attach and clone `andreaswet/ai-gm-devnotes` (push access) if it isn't in the session. Pull its `main`.
2. List notes whose JSON has `"status": "new"`, oldest first (file names sort by time). If there are none, say so and stop.
3. For each note, one at a time:
   1. Read the JSON and look at the picture with the Read tool. Use `page`, `campaign`, `turn`, `place`, `last_action`, `last_outcome`, `server_errors` and `browser_errors` to find the code.
   2. If it is a bug or a small change with one clear fix, open an `agent:claude` issue in `andreaswet/ai-gm` with the note's words and what you found. **Never put the picture, place names or story text in the issue or PR**: the game repo is public and those come from published settings (golden rule 5). Say "see note `<id>` in the notes repo" instead.
   3. Fix it on its own branch following AGENTS.md (tests, ruff, `ui-ux` for screen changes). Commit message: a one-line summary, then a blank line, then `Note <id>:` and the note text quoted. Open one PR per note with `Closes #N`, and merge it with Squash and merge once the merge checklist in `docs/workflow.md` passes. One squash commit per note on `main` means Andreas can undo a fix in one step.
   4. If the note asks for a design choice, is unclear, or the fix would go outside one small PR, don't build it: set the status to `"needs-andreas"` and write the question in `summary`.
   5. Update the note's JSON in the notes repo: `"status": "processed"` (or `"needs-andreas"`), `"summary"` (two lines, plain words, what changed), `"issue"`, `"pr"` and `"processed_at"`. Commit and push to the notes repo's `main` with message `Processed note <id>`. A note whose status is not `"new"` is never handled again.
4. Reply with one line per note: what changed and the PR link, or the question for Andreas.
