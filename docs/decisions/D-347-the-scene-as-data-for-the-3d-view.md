# D-347 · Where the party is, sent as data for the 3D view

**Date:** 2026-12-25

**Builds on:** D-254 (the fight as data), D-236 (names, not looks), D-335 (day and night), D-285 and D-251 (the weather). For #1097, #1064 and the play screen of D-231.

**Decision:**
- **One request says where the party is, in a fight or not:** `GET /campaigns/<name>/scene`. The fight data carries the same `scene` block, so a fight can be drawn in its own place and hour.
- **`scene.places`** are the places the party is in, the smallest first. A view draws the first one it has a model for.
- **`scene.light`** is `day`, `dusk` or `night`. Dusk is an hour on either side of nightfall and of daybreak. A clock that doesn't tell day from night always gives `day`.
- **`scene.weather`** is the name of the weather outdoors, the same the narrator is told: one of `SKIES` or `SNOW` in `pipeline/skies.py`, or the ruleset's words for the day at sea in small letters. It is empty until the campaign has any. An unknown name is drawn as fair weather.
- **`people`** are exactly those the Play page lists, each with a name and whether they are in the party, a companion, a foe, or down.
- **Names only.** How a place, a person or a sky looks is for the setting's files and the view. The model of a room ignores the weather.
- **Nothing the player doesn't know is sent:** no hidden foe, no place still unheard of, no notes, no hour of a storm to come, and nothing about what else is nearby.

**Why:** the view drew every fight in daylight on a bare board, because the game never said where or when it was. Using the Play page's own list means there is one rule for who is seen, not two. This rules out a view that reads the saved game itself, and a second list of who is there.

**Not in it yet:** the ways on, what lies around the party, and what people are doing. They come when the play screen needs them, as new fields.

**Status:** superseded by D-398
