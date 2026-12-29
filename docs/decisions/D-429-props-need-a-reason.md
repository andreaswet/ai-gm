# D-429 · Props on the map need a reason to be there

**Date:** 2026-12-29

**Decision:** This holds for every town and place on the 3D Caribbean map.

**Decided by Andreas (28 December 2026):**

- As a rule of thumb, scattered props need a reason to be there. Use better props or fewer of them.
- When an important object, plant, animal or anything else is missing, tell Andreas and wait for a yes before making it.
- New models must be reusable. A flamingo, for example, can be placed anywhere on the map.

**Follows from that (easy to change):**

- A loose object stands somewhere only because someone would have put it there: barrels at a door or on a pier, tables at a tavern, firewood by a wall. Plants and animals stand where they would naturally live. There is no number of props per house to reach.
- The same group is not repeated close by. Firewood, rain barrels and lamps may recur along a street. Something that catches the eye, such as a treasure chest, appears once in a town and not lying open outdoors.
- Making an existing model better is a small fix and needs no question.
- A new model is made on its own, at real size, with a few variations, and goes into the shared kit. The map does the enlarging (D-405).
- A town's plan is checked by code before the town is built: roads meet gates, bridges and piers, yards are closed except at their gates, and nothing overlaps or stands in the sea.

**Why:** Nassau first had two or three things per building, placed partly by chance. That gave tables on the grass and the same loot pile again and again. A number to reach invites clutter; a reason does not.

**Where things are:** the list of models with pictures is in the project files, `caribbean-map/building-kit/live/kit.json`. Look there before making something new.

**Status:** accepted
