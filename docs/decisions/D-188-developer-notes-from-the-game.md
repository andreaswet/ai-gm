# D-188 · Developer notes from inside the game

**Date:** 2026-12-17

**Decision:** While play-testing, the owner presses F1 (or **Write a note** in the settings menu) on any signed-in page. The page takes a JPEG picture of what is on screen first, then opens a note window. **Send note** stores the note in a separate **private** GitHub repository (`notes/<id>.json` plus `notes/<id>.jpg`) through the contents API. The record holds the note, the page, the campaign, turn, ruleset, place, the last action and its outcome, the server's last warnings and errors, and the page's last script errors. A Claude Code session runs the `process-devnotes` skill when asked ("process new notes"): one issue and one PR per note, and the note's record is marked processed with a summary.

The feature is on only when the server has both `AIGM_DEVNOTES_REPO` and `AIGM_DEVNOTES_TOKEN`. Without them, pages carry no note markup or scripts. The picture is taken with `modern-screenshot` (MIT), copied into `static/` because a browser can't capture a page by itself without a permission prompt each time.

**Why:** No supported way exists for a web app to post into a Claude project chat. A folder on the server can't reach a cloud Claude session, so the notes go to GitHub. The game repository is public and pictures of play show published setting content (golden rule 5), so notes never go into this repository or its issues: only into the private notes repository. The issue opened for each note carries the note's words, not the picture. One PR per note lands on `main` as one squash commit, so a fix can be undone in one step.

**Status:** accepted
