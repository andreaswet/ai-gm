# D-132 · A UI guide and a UI/UX agent check every screen change

**Date:** 2026-12-15

**Decision:** `docs/ui-guide.md` holds the rules for how the game shows things to the player: story first, a fixed order (what happened, what I can do, reference), what is shown and what is folded, length limits for panels, player words only, phone and desktop, light and dark, contrast and tap sizes. A Claude Code subagent, `ui-ux` in `.claude/agents/ui-ux.md`, runs on Fable as Andreas asked. Claude runs it in plan mode before building a new or changed screen, and in check mode before opening any PR that changes `src/aigm/web/` or text a ruleset shows the player. Check mode takes screenshots at phone and desktop size in light and dark, and the PR says its verdict. A PR does not open while the verdict is FIX FIRST. Codex reviews screen changes against the same guide. The agent only plans and checks; Claude still writes all code (D-061).

**Why:** Screens grew fast and two critiques found the same kinds of faults: panels running off the phone screen, the story squeezed to a few lines, internal codes shown to the player, choices that don't explain themselves. The latest case is the fight panel's action list running off the screen. Fixing each case after a play-test is slow; one written standard checked on every change stops new cases. The guide only writes down what D-028, D-065, D-074, D-076 and the critiques already settled, so it adds no new design. This rules out screen changes merged without screenshots in both sizes and both themes.

**Status:** accepted; partly superseded by D-234 (the phone gets a quick look, not the full check)
