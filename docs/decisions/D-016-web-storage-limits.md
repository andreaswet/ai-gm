# D-016 · Storage limits for web play

**Date:** 2026-12-01

**Decision:** The web app reads the filesystem containing `AIGM_DATA_DIR` when it renders a signed-in page or receives a turn submission. The optional `[storage]` table in `AIGM_CONFIG` sets `storage_warn_percent` (80 by default) and `storage_min_free_percent` (5 by default). Percentages use the space already used plus the space available to the app, excluding filesystem reservations. The app logs one warning per observed crossing above the warning threshold, including when its first reading is already above the threshold. A reading at or below the threshold re-arms the warning. Before opening a campaign for a turn, the app checks that it can read the volume and that enough space is free.

**Why:** The volume can run low as campaigns and lore packs grow. Checking the filesystem works on Fly.io and other hosts, and the turn check gives the player a chance to increase capacity before the next write.

**Status:** accepted
