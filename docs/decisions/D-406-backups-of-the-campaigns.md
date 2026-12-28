# D-406 · The game copies every changed campaign, and restores as a new one

**Date:** 2026-12-28

**Decision:** Two kinds of backup, for two kinds of loss (#1298, before the server work in D-402).
- **The game's own copies guard against mistakes in our code.** The server copies each campaign file that changed since its last copy, every time it starts and once a day while it runs. Every merge restarts the server, so changed campaigns are copied before new code opens a save. A damaged or empty file is refused.
- **How long:** the five newest copies of each campaign, and the last copy from each of the 14 latest days with changes. At most 19 copies, or fewer when storage runs short.
- **Where:** `backups/<campaign>/` on the server's own disk. Copies never use the space above the storage warning (80% used), so they can't pause play (D-016). When room runs short, the oldest copies of all campaigns make way, but never a campaign's only copy. If that isn't enough, the copy is skipped, and **Packs and storage** and the log say so.
- **Restoring adds a new campaign** named after the old one and the copy's time. It never writes to an existing campaign. It is a button on **Packs and storage**, because Andreas is not a programmer.
- **Deleting a campaign deletes its copies**, so the delete page's "permanently" stays true. A campaign that disappears any other way keeps its copies.
- **Fly's daily disk copies guard against losing the disk.** They are on by default and kept 5 days. They hold everything, packs and portraits included.

**Cost:** nothing now. The game's copies use the volume we already pay for. Fly charges $0.08 per GB a month for its copies, with the first 10 GB free, and our disk is 1 GB.

**What can still be lost:** up to a day of play, if the disk breaks or a mistake in our code strikes between two copies. Fly also advises having another method beside its daily copies. A copy with a second company would cover that, but needs a new account, so it waits until people other than Andreas play. That is a guess about what is worth it now.

**Not tested:** restoring from Fly's disk copy. It needs Andreas's Fly login. The game's own restore is tested.

**Why:** Daily disk copies alone can't bring back one campaign, need a terminal, and miss everything played since the last one. This rules out a restore that overwrites, and copies made only on a timer.

**Status:** accepted
