#!/usr/bin/env bash
# One-time setup: creates labels and the first issues. Requires `gh auth login`.
# Usage: scripts/bootstrap_github.sh owner/repo
set -euo pipefail
REPO="${1:?usage: $0 owner/repo}"

label() { gh label create "$1" --repo "$REPO" --color "$2" --description "$3" --force; }
label "agent:claude" "d97757" "Task for Claude Code"
label "agent:codex"  "10a37f" "Task for Codex"
label "agent:any"    "cccccc" "Either agent — claim before starting"
label "needs:human"  "b60205" "Blocked on a human decision"
label "design"       "5319e7" "Vision/architecture change"
label "blocked"      "fbca04" "Waiting on another issue"

python3 - "$REPO" <<'PY'
import json, subprocess, sys
repo = sys.argv[1]
for issue in json.load(open("scripts/seed_issues.json")):
    cmd = ["gh", "issue", "create", "--repo", repo, "--title", issue["title"], "--body", issue["body"]]
    for l in issue["labels"]:
        cmd += ["--label", l]
    subprocess.run(cmd, check=True)
PY
echo "Done."
