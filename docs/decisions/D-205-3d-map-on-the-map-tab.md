# D-205 · A 3D map on the Map tab, drawn by code from the pack's hex layout

**Date:** 2026-12-20

**Decision:**
- **A setting pack may add `terrain.json` beside its picture.** It holds the map as a hex grid: a terrain letter per hex, river and road lines, and features (a model name and a spot, optionally a place ID). The loader checks the grid; the format is in `docs/settings.md`. The layout of a published map is published material, so it stays in the pack (golden rule 5). The repo holds only the made-up sample.
- **The Map tab draws it in 3D** with three.js, vendored under `src/aigm/web/static/map3d/` (no build step, no CDN). Land, water, trees and buildings are all made by code from the layout and a seed: there are no model or texture files. The look is a painted miniature on a table. A landmark fits in one hex and is at most twice a tree's height.
- **The picture stays as the fallback.** The page always carries the picture and dots. The script hides them only after the 3D map has drawn, so a browser without WebGL2, a broken layout or a script error leaves today's map. Site maps (D-130) and "Beyond the map" (D-141) are unchanged.
- **The renderer knows no setting and no ruleset.** It gets place IDs, names and positions from the page. Models are generic kinds ("tower", "cave"). Its four lights are named morning, afternoon, evening and night; the page passes the clock's named part of the day (D-204) and the map uses it only when it is one of those four, otherwise afternoon. No game rule reads the map.
- **What the player can do:** move, zoom and turn the map, choose a place name to read about the place, reset the view, hide the names, open it full screen, and switch between less and more detail. Every device starts with more detail (an iPhone 13 measured 40 to 50 frames a second in it), and slow frames lower tree detail and then resolution by themselves; the player's choice is kept on the device. A "Places" list under the map is the keyboard route. Open jobs show a ring, the party's place a marker, as on the picture.
- **Built but not yet used by the game:** fog of war (`setExplored`) and the hex grid layer. The game does not yet record which hexes the party has seen, so the whole map shows, as the picture does.

**Why:** The human asked for a setting map to be rebuilt in 3D with whatever gives the best result, after turning down a low-poly attempt with oversized models. The map must run inside the web app on a laptop and a phone, which rules out Godot (a heavy web export beside our pages) and Unreal (does not run in a browser). Drawing everything by code keeps the download small and lets any pack have a 3D map by writing one small file.

**Status:** accepted
