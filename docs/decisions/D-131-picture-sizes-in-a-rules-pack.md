# D-131 · Picture sizes in a rules pack

**Date:** 2026-12-15

**Decision:**
- A rules pack's `pictures` folder may hold `sizes.toml`: one line per picture name, with a size from 0.25 to 4, for example `halfling = 0.8` and `wolfkin = 1.1`. A picture not listed has size 1.
- On the creator's cards, each picture is scaled by its size compared with the largest size among the pictures on the page. The largest fills its frame; the others are drawn smaller, still whole and standing on the frame's bottom. The large picture on the detail page is not scaled.
- Uploading a rules pack refuses a `sizes.toml` that isn't valid TOML, names something that isn't a picture name, or gives a size outside 0.25 to 4. An installed file that can't be read is ignored.
- Sizes are pack content, matched by picture name like the pictures (D-121). Nothing is added to `rules.toml`, `CreationOption` or the `Ruleset` protocol, and no kin name is written in code.

**Why:** Andreas wants the kin in the grid to show their different heights: small halflings and mallards, tall elves and wolfkin (issue #551). The heights belong to the setting, so they live in the pack beside the pictures. Scaling against the largest keeps every picture inside its frame.

**Status:** accepted
