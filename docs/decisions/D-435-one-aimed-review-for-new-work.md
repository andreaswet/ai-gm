# D-435 · One aimed review for new work

**Date:** 2026-12-29

**Supersedes D-401.**

**Decision:** Andreas asked whether the independent review runs more often than necessary, and agreed to this:
- **Full review, once:** new models, places, rules and code, before he sees them as finished.
- **After fixes:** the reviewer checks only what was wrong, once. Anything left is listed for Andreas.
- **No review:** small fixes he asked for, document updates, saved versions and drafts marked as drafts. Whoever made them checks them.
- **Pictures:** the reviewer compares them with his earlier feedback and the reference photos, not only with the task.
- **Kept from D-401:** the reviewer never made the work and only critiques; the agent that made it fixes it.
- **Other reviews stay:** Codex on every pull request (D-061) and `ui-ux` on every screen change (D-132).
- **The `review` check** wants a `Reviewer:` line that says how the change was reviewed, or why it needs no review. It no longer wants the latest commit, because that forced a new review for each small push.

Two points are Claude's reading, not his words: finished pictures, videos and maps count as new models or places, and a plan or research result gets a review only when he asks for one (D-401 reviewed them all).

`docs/workflow.md` has the steps.

**Why:** small changes got a review too, and bigger work often got two or three rounds. The rounds did not catch what mattered: two places passed with round bushes and flat water that Andreas saw at once. The cost: a small fault may reach him a little more often, and the check relies on the maker being honest about what needs a review.

**Status:** accepted
