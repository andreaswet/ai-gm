# D-236 · 3D fights: one map maker, finished maps saved, clicks settled at once

**Date:** 2026-12-23

**Supersedes:** D-230. What it still gets right is repeated here, so read this file instead. Where D-231 and D-234 point to D-230, they now mean this decision.

**Amends:** D-040 and D-120 (code never makes a land board; one flat level; the board is dropped when the fight ends), D-123 (sea boards from the GM's named environment, one deck board per boarding), D-056 (every press gets its own narration). Where they differ, D-236 wins.

**The aim (unchanged).** Turn-based fights on a 3D board seen from above at an angle, on land and at sea, in any place the party can reach. Rules, dice and positions stay in code; the 3D view only draws (golden rules 1, 3, 4 and 7).

**Decision:**

*Rules first*
- **Pirate Borg fights on land get the square grid.** Today they have no grid, no movement and no range check, so no 3D map could be played. This comes before its 3D view: squares, movement, reach, weapon range and line of sight, by its own book.
- **Each game follows its own book.** Cover, climbing, hard ground and hitting objects are what that game's book says. A half wall gives a penalty in Dragonbane and nothing in Pirate Borg, whose book has no cover rule. No house rules for cover, high ground or overwatch (Andreas, 2026-12-23: "Just book rules for now").

*The fight map*
- **A saved fight map holds names, not looks.** Squares, heights, floors, edges and objects carry names such as "sand" or "low wall". The setting pack says how each name looks. Any art, tool or renderer can then be replaced without touching a saved game.
- **Several floors, and things on the lines between squares.** A map can hold a deck above a hold, a balcony or a bridge. Walls, half walls, rails and doors may sit between two squares. Core knows them only by name (golden rule 2); the ruleset says what they do. Old boards load unchanged. The largest side goes from 26 to 40 squares.
- **One map maker for every kind of place.** A place is a set of files in the setting pack: a few hand-drawn layouts with empty slots, and the pieces that fit them. Code picks a layout, fills the slots, scatters plants and rocks, and checks the result, all with `aigm.dice.Dice`. A new place or a new setting needs new files, not new code.
- **Every made map is checked** before use: the sides can reach each other, they start a fair distance apart, each has something to hide behind, the map is neither bare nor cramped, and the high ground is where the GM put it. A map that fails is made again. If the tries run out, code uses a hand-made board, else the fight runs without one.
- **Hand-made maps** for major cities, forts, story places and complex interiors use the same format with no slots. They win over a made one (D-040's order).
- **The GM fills set fields, never geometry:** kind of place, how the fight started, who has the high ground, and up to two features, each from a fixed list and with a reason. Code offers only what fits the spot and refuses anything else. Code adds the land type, time, weather, light, who is there and what they want.
- **The finished map is saved, not only its seed.** A place keeps the map itself (about 3 KB) and a list of what changed: broken, burnt, opened, dropped, fallen. Rebuilding from a seed would change old places each time the map maker improves. Positions of the living are still dropped when the fight ends.

*Playing*
- **Clicks are settled at once.** A button or a click on the board goes straight to code, and the figures act it out with no wait for a model. The GM tells the round in one passage when it ends, and speaks at once for something big, such as a death or a surrender. A typed action still goes to the GM first and is told as today (D-226).
- **Foes follow simple aims in code:** close in, keep their distance, hold a spot, protect someone, run. The aim comes from the foe's purpose where it has one (D-198).
- **Chances come from the rules.** The ruleset sends the chance to hit and its reasons with the fight data. The view never works them out, and never shows a foe the party has not noticed.
- **Breakable objects.** Dragonbane reuses its object rules (D-110). Pirate Borg has no general rule, so only objects the pack gives HP can be broken there.

*Sea fights*
- **The rules on the hex board stay** (D-123). One hex of the world map is 25 miles wide, far larger than a whole sea fight, so reefs and shore are not read from world hexes. Where a region has fine map data, code cuts the sea board from it. Elsewhere code makes a sea that fits the hex. Wind, sea and weather come from the world state.
- **Ships** have one model per type. The view may draw hexes larger than life so that ships do not overlap; the rules do not change.
- **Boarding** lays the two ships' hand-drawn deck plans side by side, with planks between, on every deck, and carries over damage and crew.
- **The look to aim for** is the sea fight in the new Lookout mockups (project files, `prototypes/lookout-redo-2026-12-23/pictures/sea_desk.jpg`).

*The 3D view*
- **Godot, one client** for fights and for Lookout's deck view (D-213, D-231), built in the browser first. Godot's best lighting does not run in a browser, so once one beach and one sea view are finished, Andreas compares them in the browser and as an installed desktop app, and picks. Maps, rules and models are the same for both.
- **The flat board stays** as the fallback, and is what a phone shows (D-234).
- **Scenery is standard glTF** built to one square size, 1.5 m, in every setting. Pieces are made before play, never during it. A missing model falls back to the setting's general one, then a shared one, then a plain shape. Characters follow D-235.

**Gate, in place of D-230's:** before a full art set is paid for,
1. a whole fight with 20 figures, opened from the world map, holds 60 frames a second on Andreas's computer; and
2. Andreas likes one finished beach and one sea view.

Starting limits for one fight: 3 million triangles, 1,000 draws a frame, 20 figures in view, 100 MB of added download. They are estimates, not measurements, and the speed test corrects them.

**Order:** map format (#900), the Pirate Borg grid, the map maker and lasting places (#901, #903), clicks and round telling, fight data (#905), first 3D fight in plain shapes, the finished beach and sea view, sea maps (#902), boarding, breakable objects (#904), more places. Everything up to the plain 3D fight can be built before Andreas is back at his computer; only the speed test and the comparison wait for it.

**Why:** Andreas asked for the plan to be redone (2026-12-23), compared it with D-230 and chose this one. D-230 assumed a grid that only Dragonbane has, one height per square, a new maker in code for each kind of place, and world hexes fine enough for a sea fight. Checking the code and both books showed none of these hold. A throwaway map maker built to this plan made 9,000 maps for three places and three situations, and all passed the checks, after remaking the ones that failed. This rules out saving only the seed, one maker per kind of place, cover rules a book does not have, geometry made by a model, and art bought before the gate.

**Status:** accepted; order of work amended by D-262; its speed limits amended by D-322 for the pirate game; browser and desktop both chosen in D-323; amended by D-384 (an affordable PC); amended by D-393 (not a browser project anymore); its 3D view superseded by D-398
