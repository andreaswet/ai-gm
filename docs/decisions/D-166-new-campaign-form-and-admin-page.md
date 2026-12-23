# D-166 · One Rules list, an admin page, and a quiet first screen

**Date:** 2026-12-16

**Decision:**
- **One Rules list on the new-campaign form.** Each ruleset that needs no rules pack is one option, by the ruleset's name. A ruleset that reads a rules pack is one option per pack that loads for it, by the pack's `name`. The option's value is `ruleset:pack`, so picking it picks the pack; the form has no separate Rules pack list. The server still takes `ruleset` and `rules` as two fields.
- **Packs and storage live on an admin page** (`/admin`), linked from the settings menu as "Packs and storage". The campaigns page shows no folder names, file sizes or storage figures; the storage warning links to the admin page.
- **A saved campaign shows "Last played <date>" and the party's place now**, or "Not started yet". The date is the file's last change; the place comes from the logged scene moves, read without the campaign lock or a replay.
- **No out-of-fight panel before turn 1.** A campaign with no turns shows no Rest panel; a start that opens in a fight (D-129) keeps its fight panel. A campaign begun without a ready-made start shows a short hint with example first moves until turn 1.

**Why:** Issue #452 (UX critique of 10 December): a non-technical player should not see code names, folder names or file sizes, nor have to match a rules pack to a ruleset by hand. Rules out: a rules pack picker with script that filters by ruleset (more code, same result).

**Status:** accepted
