# D-169 · Search rows are found by rowid

**Date:** 2026-12-16

**Decision:**
- **Each row of the campaign search index has a rowid taken from its source row.** An event's search row uses its turn. An entity's search row uses minus the rowid of its row in `entities`. The triggers that update or delete a search row find it by that rowid.
- **The `entities` table is never VACUUMed, rebuilt or copied in a way that changes its rowids**, and it stays a rowid table. If one of those is ever needed, the search index is rebuilt in the same step.
- **Version 8 save files are upgraded, not refused** (issue #12 asked for it; D-034 allows compatibility code when the issue asks). The upgrade rebuilds only the search index. Other old versions are still refused.

**Why:** Finding a search row by its `kind` and `source_id` columns scanned the whole index on every change: with 4,000 events each change took about 0.5 ms more than it needed, and the cost grew with the campaign. A rowid lookup costs the same at any size. Keeping both kinds in one index keeps ranked search across events and entities. Rules out: a separate index per kind (ranks would no longer compare) and a side table that maps rows (more code for the same result).

**Status:** accepted
