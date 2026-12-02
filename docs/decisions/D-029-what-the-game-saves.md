# D-029 · What the game saves: entries, places within places, notable details

**Date:** 2026-12-02

**Decision:**
- **Own entries only for four kinds:** `character` (people and creatures), `faction`, `place`, and `item` (something the player could pick up, carry or use). Code rejects new entries of any other kind. Existing entries are untouched.
- **Places within places.** Every place has a `scale`:
  - `region`: a large stretch of land (a kingdom, a forest, a valley)
  - `location`: a single settlement or site (a city, a village, a dungeon, a lone tower)
  - `area`: a building or district inside a location (a tavern, a castle, a market)
  - `room`: a room or chamber inside an area (a cellar, a throne room, a crypt)
  
  A place may have one `inside` link to a place of a **strictly larger** scale. Levels may be skipped (a dungeon can contain a crypt directly), and rooms contain no places. Code checks that the link points to an existing place, that the scale order holds, and that there are no loops. The narration's wording decides borderline cases: a castle in a city is an area, and a castle alone on a hill is a location.
- **Code fills gaps (golden rule 7).** A new place with no `inside` is linked to the place the player just left, if that place's scale is larger. A new place with no `scale` gets one level below its parent, or `location` if it has no parent. Regions are saved only when the story names one, never invented to fill a level.
- **Only notable details are saved,** on the entry they belong to, and only if they're likely to matter again:
  - the player interacted with it or asked about it
  - it's unusual or could matter to the story (locked, hidden, broken, magical, written on, guarded)
  - it identifies a place (a sign, a landmark, a name)
  
  Ordinary scenery and passing atmosphere (fires, smells, weather, furniture, plain doors and walls) are not saved. Play-test reports count the facts saved per turn. If the count stays high, a limit in code follows.
- **Part of Milestone 1,** because it supports point 1 ("the game always knows where I am").

**Why:** In live play on 2026-12-02, "the tower's front door" was saved as its own entry and kept appearing in memory. Every saved entry fills the narrator's input and memory searches. A game master thinks in regions, settlements, buildings and rooms, and remembers what matters. This rules out entries for scenery, fixed two-level place hierarchies, and invented regions.

**Status:** proposed
