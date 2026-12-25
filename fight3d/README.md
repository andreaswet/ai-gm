# The 3D fight view

The Godot 4.6 project that draws a fight in the browser (issue #918; why it is built this way
is in `docs/decisions/D-259-the-3d-fight-page.md`).

- **It only draws.** The page around it, `src/aigm/web/templates/fight.html` with
  `static/fight3d.js`, holds every word and button, gives the view the fight data and sends
  what was clicked. The view asks for nothing by itself.
- **The talk between the two:** the page calls `window.fightView` (`settle`, `play`, `skip`,
  `hurry`, `mark`, `fit`) and the view calls `window.fightHost` (`ready`, `point`, `press`,
  `act`, `shot`, `landed`, `done`, `rate`). Whole things cross as JSON text.
  `tests/fights3d.py` has a stand-in for the view with the same calls.
- **Where the party is** comes with the fight data as `scene`: the places, the light and the
  weather, by name. `GET /campaigns/<name>/scene` gives the same outside a fight, with who is
  there (D-347). The view draws the light: day, dusk or night. It doesn't draw the place or the
  weather yet.
- **Scripts:** `main.gd` the talk, the mouse and fingers, and acting out; `ground.gd` the board and where its
  squares are; `shapes.gd` the look of each name on the map; `figure.gd` the stand-in fighters;
  `marks.gd` rings, ways and squares in reach; `camera.gd`; `builder.gd` puts shapes together.
- **Light** is in `light/` (D-323): `light.gdshaderinc` works out all light on a surface, in both
  renderers alike, and every shader includes it. `painted.gdshader` draws whatever stands on the
  board, `sky.gdshader` the air behind it. `day.tres`, `dusk.tres` and `night.tres` hold the
  numbers, and `light.gd` puts one of them in place. `before.gd` and `ground_before.gdshader` are
  the look from before the overhaul, kept to compare with until it is done.
- **Models** go in `models/<setting>/<name>.glb`, or `models/shared/<name>.glb`, with the name
  from the map or the kind it counts as. A missing one falls back as `shapes.gd` says. They are
  never committed.

## Building it

```bash
python fight3d/build.py
```

It fetches Godot 4.6.3 and its web template, checks both against known fingerprints, and writes
the packed files to `src/aigm/web/fight3d/`, which git ignores. Without them the app runs as
before and shows the flat board only. CI builds it for the browser tests, and the Dockerfile
builds it for the app on Fly.

Andreas has said yes to fetching and running this version in every thread (24 December 2026).
Another version, or any other downloaded program, needs his yes first.

`/fight3d/test` in the running app plays a made-up fight of 20 figures and shows the frames a
second, for measuring a computer or a phone. "Packs and storage" links to it.
Add `?light=dusk`, `?light=night` or `?light=before` to see it in another light.
