# D-030 · Setting maps, pre-made places, place descriptions, and no rooms

**Date:** 2026-12-03

**Amends:** D-029 (place scales and gap filling). Where they differ, D-030 wins.

**Decision:**
- **Setting pack.** A setting is one folder under `AIGM_DATA_DIR`. It holds the lore entries from D-014 and, optionally, a **map**: one picture and a list of places. Everything in the pack is read-only. The engine knows only the general format; no setting names or content appear in code or in the repo (golden rules 2 and 5). The repo gets the format guide and a small made-up sample pack for tests and the play-test button.
- **Campaigns choose a setting.** A campaign records which setting pack it uses, or none. Without a setting, the game works as it does today.
- **The pack stands for the whole map.** The pack's name (for example, the name of a valley) needs no place entry. Every place on the map is inside it.
- **No rooms (amends D-029).** Places have three scales: `region`, `location` and `area`. The smallest place is an area: a building, a ship, a clearing. Parts of an area (a cellar, a back room, a deck) are not places of their own. When the player goes into one, they stay in the area, and anything notable about the part is saved as a detail on the area. Code rejects the `room` scale and a new area inside another area; a move to a rejected place keeps the player in the area they were in. Rooms already saved in existing campaigns stay readable and are shown like areas.
- **Pre-made places.** Each place in the list has an ID, a name, a `scale`, an optional `inside` link (D-029 rules), a description (below), and an optional position on the picture (left-to-right and top-to-bottom, as percentages). When a campaign starts, code copies the places into the campaign as ordinary place entries. From then on they behave like any other place: the narrator and intent model see them in the place chain, and play can add notable details to them.
- **Every place has a brief description**, at most 60 words, that the player and the AI both read.
  - In a pack, every place needs a pre-written description: regions, locations and areas. Code refuses to load a pack where one is missing or too long.
  - When the extractor creates a new place during play, it must write a brief description from the narration. Code cuts it to 60 words. A new place without one is still saved, and the play-test report counts it.
  - The description doesn't change during play. Changes go into notable details (D-029), so the original stays as written.
  - **The AI** (narrator and intent model) gets the descriptions of the current place and the places it's inside. It doesn't get every place's description, to keep the cost down.
  - **The player** sees the current place's description on the play page, under the place heading, and can tap any marked place on the Map tab to read its name and description.
- **One start place.** The pack may name a start place. A new campaign begins there.
- **New places during play.** With a map, the extractor may still add locations and areas the story invents (a farm, an inn). It may not add regions: code rejects a new region in a campaign with a map, so every region on a mapped setting has its pre-written description. Without a map, D-029 applies, apart from rooms.
- **Gap filling (amends D-029).** A new place with no `inside` is linked to the smallest place in the chain of the place just left that is strictly larger than it. Example: leaving an inn for a new market (an area) links the market to the town, not to nothing.
- **Map tab.** The play page gets a Map tab that shows the picture, scaled to the screen, in the book theme (D-028). A marker shows where the player is: on the current place if it has a position, otherwise on the nearest place above it in the chain that has one. No marker if none has a position. The tab is hidden when the campaign has no map.
- **Play-tests.** A scenario may name a setting pack. The repo's scenarios use only the made-up sample pack. `places.toml` turn 3 ("down to the cellar") now checks that the player is still in the inn. Reports show the current place's description and count new places without one.
- **Milestone 1** gains point 9 (see `docs/milestones/01-playable-evening.md`). Image *generation* stays out of the milestone; a setting's own map picture is in.

**Why:** The human wants a map picture the player can look at, using a ready-made map for the setting they play, with a short pre-written description of every place that the player and the AI share. Pre-made places mean the game no longer has to invent the big picture, so names stay stable (Milestone 1, points 1 and 2) and the extractor saves less, which helps cost. A shared description keeps the narrator's picture of a place the same every visit. Settings are modular like rulesets, so another setting is a new pack, not new code. The human decided against rooms: they add a level the map never shows, more places to save each turn, and more chances to lose track of where the player is. This rules out AI-drawn maps, setting content in the repo, new regions invented during play on a mapped setting, rooms, and descriptions that drift during play.

**Not decided here (for later):** travel between places (time, routes, distance); showing discovered-but-unmapped places on the picture; whether lakes and rivers are places (decided per pack by whoever writes the place list).

**Status:** proposed
