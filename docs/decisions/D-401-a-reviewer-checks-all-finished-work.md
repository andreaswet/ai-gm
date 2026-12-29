# D-401 · A reviewer checks all finished work

**Date:** 2026-12-28

**Decision:** Andreas asked for "a mandatory reviewer agent that critiques everything before it goes through", and that the work is then "sent back to the original agent".
- **What it covers:** all finished work, whether it is code, a rule from the book, a plan, research, a document, a picture, a video, a 3D model or a map. Drafts shown along the way are marked as drafts and don't need it.
- **Who reviews:** the `reviewer` agent in `.claude/agents/reviewer.md`, never the agent that made the work. It only critiques.
- **Hand-back:** the maker gets the critique and makes the fixes. The reviewer then checks the fixes before the work goes through.
- **Pull requests:** the text has a line `Reviewer: PASS at <commit>`. The `review` check fails when the line is missing or names an older commit.
- **Other reviews stay:** Codex on every pull request (D-061) and `ui-ux` on every screen change (D-132).

`docs/workflow.md` has the steps.

**Why:** work was corrected after Andreas saw it. A reader who didn't make the work finds faults its maker overlooks, and plans, pictures and models had no reviewer at all. The cost is one or more extra agent runs, and some minutes, for each piece of work. The check proves that a verdict was written for that commit, not that the review was good; it stops a forgotten review, not a false one.

**Status:** superseded by D-435
