# D-130 · Site maps on the Map tab, and fight boards cut from them

**Date:** 2026-12-15

**Amends:** D-030 (setting maps) and D-120 (fight boards). Agreed with Andreas on 2026-12-15.

**Decision:**
- **A place may have a site map.** A `[[places]]` entry in a setting pack may name a `map`: a picture in the pack folder, such as the player map of a dungeon or a village. Code refuses a pack whose map file is missing or not a picture, as for the pack's own picture.
- **The Map tab shows the site the party is at.** When the current place, or a place it is inside, has a site map, the Map tab shows the nearest one, with the site's name as the heading and a link to the setting's map. The setting's map links back. Without a site map the tab works as before.
- **Positions belong to the nearest map above.** A place's `position` is on the site map of the nearest place above it that has one, otherwise on the setting's map. So a site's areas can have dots on the site map, and the "you are here" pin works there too.
- **Use player maps only.** The player sees the whole site map, so the pack uses maps without room numbers, traps or secret doors. Secrets stay in the hidden place notes (D-127).
- **Fight boards come from the same maps.** A pack may cut a site map into `[[boards]]` for the rooms where fights happen, each with a text grid that follows the map's squares (D-120). The grid is still the rule and the picture is art. This needs no code.
- **Only the setting's map counts as the party's map** for journeys (D-129). A site map does not change travel rules.
- **Pack content only.** Site maps are published art, so they stay in the private pack under `AIGM_DATA_DIR`, never in the repo (golden rule 5).

**Why:** Andreas wants the adventure book's own maps in the campaign (2026-12-15). Andreas has player versions of all the site maps, with no secrets on them, so showing a whole site gives nothing away. The book draws them on 2 m squares, the same size as our fight boards, so one set of pictures serves both the Map tab and the fights. This rules out revealing a site room by room for now; that can come later if play needs it.

**Status:** accepted
