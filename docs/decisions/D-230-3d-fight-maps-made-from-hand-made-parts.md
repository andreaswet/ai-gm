# D-230 · 3D fight maps: code assembles hand-made parts, and places stay as left

**Date:** 2026-12-23

**Amends:** D-040 and D-120 (code never generates a land board; the board is dropped when the fight ends), D-123 (sea boards from the GM's named environment). Where they differ, D-230 wins. D-120's square grid, squares as meters and line of sight, and D-123's hex rules for ships, still hold.

**Decision:**
- **The aim.** Turn-based fights on a 3D board seen from above at an angle, like a modern tactics game, for both land and sea. Fights run on the rules that exist; this decision changes where boards come from and how they are shown.
- **Boards made by code from hand-made parts.** A library of hand-made 3D parts (ground, cliffs, walls, half walls, trees, rocks, huts, crates, barrels, docks, decks) is assembled by code into a fight board. Inputs: the map hex and its land type (D-217), the region's plants, buildings and rock, the weather, light and time of day from the world state, and the GM's fields below. Code uses `aigm.dice.Dice`, so the same seed gives the same board (golden rule 3). The text grid stays the rule and the 3D scene is its picture (D-120). Board makers check each board: a path between the sides, some cover for each side, start squares a fair distance apart.
- **Hand-made maps where it matters.** Major cities and their landmarks, important forts and story places, and complex interiors get hand-made boards in the setting pack. A hand-made board for the place wins over a made one (D-040's order).
- **The GM fills set fields, never geometry.** When a fight starts, the AI as GM fills fixed fields with a reason: the kind of spot from a fixed list, who holds the high ground, surprise or ambush, and where each side stands relative to the other. Code refuses a value not on the list. The AI never draws, edits or describes geometry (D-030).
- **Height, obstacles and objects on the board.** The board format gains a height level per square and objects. Core reads them for paths and line of sight and knows them only by name (golden rule 2). The ruleset says what they do.
- **Destructible objects.** An object may have HP. A broken object stops blocking and stops giving cover. The numbers live in the rules pack, since the book gives none.
- **Places stay as left.** A made place keeps its seed and a list of lasting changes (broken walls, burnt buildings, dropped items, the fallen) and is rebuilt the same when the party returns. This replaces D-040's rule that the board is dropped when the fight ends; positions of the living are still dropped.
- **Sea fights.** The hex board takes reefs, shoals and shore from the map hexes around the ship's position, and wind, sea and weather from the world state. Ships use models matched to each vessel type in the pack. Boarding switches to a deck board made by code from both ships' decks, and a fight may span several decks.
- **The 3D view only draws.** The fight view is built in Godot, the same engine as the world map (D-213). The server sends the board and each resolved event as data; the view draws them and decides nothing (golden rules 4 and 7). The flat board stays as the fallback. The same Godot client also serves the Lookout play screen's deck view outside fights (a low camera on the world map at the party's spot), so Play holds one 3D client for both.

**Recommendations taken while Andreas decides** (easy to change):
- **Tap to move.** A tap on a square or a foe becomes the same proposed action the fight buttons send; code checks it and applies or refuses it. Typing still works.
- **Book rules only for cover and height.** A half wall on the line gives the existing "partly hidden" bane; climbing a level costs movement. No new cover, high-ground or overwatch rules.
- **The grid shows** faintly in a fight, brighter on the squares the current character can reach.
- **Character art** is a kit: one shared body and rig, with swappable heads, outfits and weapons, so one set of animations serves every figure.

**Why:** Andreas wants fight maps for any spot in an open world, matching the place, weather and situation, with the freedom that hand-made boards alone can't give (2026-12-23). Assembling hand-made parts keeps the look high while code keeps every position, path and outcome (golden rules 1, 4, 7). Seeded dice keep fights replayable. Hand-made maps for key places keep what D-040 valued. Places that stay make the world remember what the players did. This rules out the AI producing 3D geometry and boards that change on a second visit.

**Gate:** before art is ordered, a phone test of one Godot fight scene (a 16 by 16 board with height and eight animated stand-in figures) must reach 30 frames a second on Andreas's iPhone and add under 15 MB to the download.

**Status:** accepted; partly superseded by D-234 (the gate's phone limits)
