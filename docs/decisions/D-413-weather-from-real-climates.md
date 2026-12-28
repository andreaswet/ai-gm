# D-413 · Weather by region, from real climate records

**Date:** 2026-12-28

**Decided by Andreas (2026-12-28):**
- Every region has weather of its own, at the same time as the others, and it changes gradually.
- **The climates are the real ones of the places on the map,** taken from real climate data. They replace five general climates (tropical, temperate, arid, Mediterranean, cold) from the first brief.
- **One weather for the picture and the rules.** Pirate Borg keeps the book's effects of fog, calm, strong wind and storm, but how often each comes follows the region and the month, not the book's 2d6 table. This part is built separately.

**Follows from that** (easy to change):
- **Code works out the weather** from the campaign's seed, the place and the game clock, with `aigm.dice.Dice`. Nothing is saved, so undo and replay need nothing. The narrator is told the weather and the screens draw it, so the story and the picture agree. The 3D never makes up weather.
- **A pack brings its climates** in `climates.toml`: for each kind of weather the share of the hours in every month, how long a spell lasts and when in the day it begins, and the usual wind. A place names its climate, and the places inside it share its weather. A pack without climates has no weather. No climate is in the code (golden rule 2).
- **The records** for the Caribbean are hourly airport reports from 2005 to 2024 (NOAA's Integrated Surface Database), grouped into eleven climates. Weather around 1716 can only be estimated from them: that time was a little cooler, and nobody kept such records there.
- **Neighbouring regions are blended where they are drawn,** by distance.
- **A day begins in the morning, at 6:00,** in every game, which gives the screens an hour for the light.

**Why:** a designer's table of odds would have to be guessed for every place, while the records give it, seasons included. Playing back one real year hour by hour was the other choice. It would keep storms that cross several regions, but nobody could adjust it or reuse it for an invented place. This rules out weather made by a model or by the 3D code.

**Not here:** hurricanes as events of their own, a storm that travels from one region to the next, and magic that commands the weather, outside a sea fight.

**Status:** accepted
