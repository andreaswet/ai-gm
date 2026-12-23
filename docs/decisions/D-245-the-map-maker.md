# D-245 · The map maker: one file per kind of place

**Date:** 2026-12-23

**Builds on:** D-236 (one map maker, fields from fixed lists), D-239 (the map format). The file format is described at the top of `aigm/core/mapmaker.py` and in `docs/settings.md`.

**Decision:**
- **One TOML file is one kind of place.** It lies beside `setting.toml`, which lists it under `place_kinds`, as world maps are listed under `maps`. It holds layouts with slots, the pieces for the slots, and what is strewn on which ground.
- **`fits` says where a kind is offered:** place IDs, place types, land types of the world map, or `coast`. Code compares it with where the party is. The GM picks from what is left, or `other`.
- **The GM's fields:** kind of ground, how the fight starts (the sides meet, one side ambushes, one side holds a spot), who stands higher, up to two features, and one reason. A value that is not on the list, or that no layout can give, is dropped and logged. The rest still counts.
- **The surprise decides who ambushes.** When someone strikes by surprise, the map is that side's ambush, whatever the GM wrote, so the map and the rules can't tell two stories.
- **Code finds the start squares itself.** Authors draw no start areas. Code tries pairs of open spots at the right distance and height, and checks the whole map with the ruleset's own walking and sight.
- **Fair distances:** 3 to 7 squares between the nearest two in an ambush, 8 to 14 otherwise. An ambushing or holding side starts with at least half its people hidden or partly hidden.
- **One logged roll makes the whole map.** Its number seeds the map's own dice, so the log and the dice panel aren't flooded, and a replay gives the same map.
- **Time, weather and light are not saved on the map.** They belong to the moment, and a place may be fought in again at another hour (#903). They go out with the fight data (#905), read from the game's state then. The land type is in the world map and is read the same way.
- **Start squares may be listed** (`starts`) instead of marked with `P` and `F`, so the ground there keeps its name.

**Why:** In the trial, hand-drawn start areas were the weak point: town ambushes passed first time in only 28% of tries. Searching for spots needs no care from the author and gives more variety. This rules out start areas in layouts, a map maker per place, and rules lists in core.

**Status:** accepted
