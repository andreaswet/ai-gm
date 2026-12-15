# D-141 · Lands beyond the map, and setting packs that grow

**Date:** 2026-12-15

**Amends:** D-030 (no new regions on a mapped setting; places copied only at the start), D-129 (the party's map in journeys).

**Decision:**
- **The party may leave the map.** A setting's map shows the lands it covers, not the edge of the world. When the party travels past it, the journey runs as usual (D-097) and the story goes on in new lands the GM makes up.
- **Places beyond the map.** The extractor may create a place marked `beyond = true` when the party arrives somewhere off the map. Only such a place may be a new region in a mapped setting. Code keeps the two apart: a place beyond the map is never linked inside a pack place by gap filling, and a pack place is never inside it. A place created inside one is beyond the map too. Like any place, it is saved with its description and stays the same on every visit (golden rule 7).
- **The party's map does not help beyond it.** Journey rules that ask "does the party have a map?" (D-129) answer no while the party is beyond the map, unless the party has found another map item.
- **Map tab beyond the map.** While the party is beyond the map, the Map tab shows "Beyond the map": the places beyond it that the party has found, each with its name and description, the current one marked, and a link to the setting's map. No pin is drawn on the picture.
- **The pack may say what lies beyond.** A pack writes this in the hidden notes of its border regions (D-127), so the GM's improvised lands fit the setting. No new pack field.
- **One setting per campaign; the pack grows.** To add lands, the pack author adds region places to the same pack, each with a description and, if wanted, its own map (D-130 already allows a map on any place). When a campaign loads, code copies in any pack places it does not have yet, so new lands appear in running campaigns. Places already in the campaign, including ones made up beyond the map, are left as they are. A campaign does not combine several setting packs.

**Why:** Andreas wants the party to be able to travel off the map and to add more regions over time (2026-12-15). Before this, a party that left the Misty Vale was still treated as inside it: a far-off town was linked into a vale region, the Map tab pinned it there, and the vale's map still gave a journey boon. Growing one pack keeps one background, one goal and one set of place IDs, so nothing in the core has to merge packs. This rules out new regions inside a mapped setting's own lands, and campaigns built from several packs.

**Status:** accepted (Andreas chose to grow one pack, 2026-12-15)
