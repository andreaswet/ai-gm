# D-168 · The character sheet's parts behind tabs

**Date:** 2026-12-16

**Decision:** The character sheet (D-157) shows one part at a time instead of one long page. The top band (portrait, name, line, bars, conditions) and the attribute boxes always show. Below them, a row of tabs holds the ruleset's sections (such as Skills, Abilities, Gear, About), then "Bonds" when the hero has any, then "Portrait". Bonds and the portrait upload are tabs now, not folds.

- The open tab is kept by name in the browser tab's session storage, so it stays the same across turns and when switching heroes. Players reopen the sheet often to look at the same part, and having to pick the tab again every turn would annoy them (ui-guide §3).
- Tabs follow the usual pattern: arrow keys move between them, and only the open tab is in the Tab order.
- Without scripts, the tab row stays hidden and every part shows, one after another, with its heading.
- d20 and d20_dr name their weapons section "Gear", so the tab row fits a phone.

**Why:** The human asked for panels or tabs instead of a long wall. A Dragonbane mage's sheet was about 2,700 px tall on a phone. With tabs, the most it shows at once is the band, the boxes and the skills. This supersedes only D-157's point 4 (Bonds and portrait as folds at the end); the rest of D-157 stands.

**Status:** accepted
