# Decisions

One file per decision, so agents working in parallel never edit the same file.

## Adding a decision
1. Pick the next free number. Check **both** this folder on `main` **and** open PRs (`docs/decisions/D-*` in their changed files) so two PRs don't take the same number.
2. Create `D-NNN-short-topic.md` (lowercase, hyphens) using the template below.
3. Don't edit or delete old decisions. To change one, add a new decision that says `Supersedes D-NNN`, and set the old one's status to `superseded by D-MMM`.

If two PRs still end up with the same number, the one merged second renumbers its file. Nothing else needs to change.

`tests/test_decision_numbers.py` fails CI when two files share a number, or when code or docs cite a `D-NNN` that has no file here.

## Template
```markdown
# D-NNN · Title

**Date:** YYYY-MM-DD

**Decision:** What we decided.
**Why:** The reason, and what it rules out.
**Status:** proposed | accepted | superseded by D-MMM
```

## Index
See the files in this folder. They sort by number.
