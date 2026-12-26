# The 3D fight view

The Godot 4.6 project that draws a fight in the browser (issue #918; why it is built this way
is in `docs/decisions/D-259-the-3d-fight-page.md`). It is also what the desktop game grows from:
the same project makes a Windows program, whose screens move into Godot one at a time (D-394, #1261).

- **It only draws.** The page around it, `src/aigm/web/templates/fight.html` with
  `static/fight3d.js`, holds every word and button, gives the view the fight data and sends
  what was clicked. The view asks for nothing by itself.
- **The talk between the two:** the page calls `window.fightView` (`settle`, `play`, `skip`,
  `hurry`, `mark`, `fit`, `over`) and the view calls `window.fightHost` (`ready`, `point`, `press`,
  `act`, `shot`, `landed`, `done`, `rate`). Whole things cross as JSON text.
  `tests/fights3d.py` has a stand-in for the view with the same calls.
- **Where the party is** comes with the fight data as `scene`: the places, the light and the
  weather, by name. `GET /campaigns/<name>/scene` gives the same outside a fight, with who is
  there (D-347). The view draws the light: day, dusk or night, and the place when the
  setting has a finished one (below). It doesn't draw the weather yet.
- **In the program** (D-394) `program/program.gd` starts instead of the view, and puts the view into
  its own screens as `host`. It shows the screen the server names: `server.gd` asks for the same
  addresses and posts the same forms as a browser, and gets what the page would have shown as
  JSON (`src/aigm/web/program.py`). It decides nothing itself. `look.gd` is The Binnacle's colours
  and shapes, `column.gd` what the plain screens share, and `elsewhere.gd` stands in for what still
  has no screen: it opens today's page. `play.gd` is the play screen outside a fight: the world and
  the pane, with `story.gd` for the turns, `say_box.gd` for the field, `person.gd` for a portrait
  and `over.gd` for the menu and what asks first. `speed_test.gd` plays the made-up fight of
  `/fight3d/test`, with the speed and the graphics card in a corner; with `-- picture=FILE` it saves what
  it shows and stops.
- **Scripts:** `main.gd` the talk, the mouse and fingers, and acting out; `ground.gd` the board and where its
  squares are; `shapes.gd` the look of each name on the map; `figure.gd` the stand-in fighters;
  `marks.gd` rings, ways and squares in reach; `camera.gd`; `builder.gd` puts shapes together;
  `place.gd` a finished place, drawn with the shaders in `surfaces/`.
- **Water** is drawn by `surfaces/water.gdshader`, on a map's own water squares as in a finished
  place: the depth gives the colour, and the waves and the foam come from
  `waves.webp` and `foam.webp`, two repeating pictures that our own scripts made. It reads what is
  already drawn, so it is drawn after everything solid. `ground.gd` makes it deeper
  the further it is from the shore. Water beside sand or a ship's deck is the sea, other water a
  river. Who stands in it sinks in as far as it is deep, at most to the chest. How deep a map's
  water is, is only looks: the rules know nothing of it.
- **The net of light on the bottom** comes from the same waves (D-389). `net.gd` draws it in two
  small pictures of its own before the water: `net_rays.gdshader` says where each patch of the
  surface sends the sun, and `net.gdshader` adds up at each spot of the bottom what lands there.
  Both read the waves from `waves.gdshaderinc`, as the water does, so change them there. It covers
  only what the camera sees. A finished place's water still has a picture that repeats.
- **Sand** comes from `surfaces/beach.gdshaderinc`: loose and rippled sand, shells, dry sea grass,
  and beside the sea the waves that run up it, their foam and the wet sand they leave. How the sand
  lies is in `sand.webp`, made from two real scans ("Sand 03" and "Aerial Beach 01" by Poly Haven,
  CC0). `ground.gd` tells it how much of the ground is sand and how far it is to the water's edge.
  `tracks.gd` presses the footprints: a few old trails, and those of whoever walks. They are only
  looks: the rules know nothing of them, and somebody who isn't shown leaves none.
- **Less motion:** for a player whose system asks for it, water and cloud shadows stand still.
  Shaders read `NOW` from `light.gdshaderinc` for that, never `TIME`.
- **Light** is in `light/` (D-323): `light.gdshaderinc` works out all light on a surface, in both
  renderers alike, and every shader includes it. `painted.gdshader` draws whatever stands on the
  board, `hair.gdshader` its hair, and `sky.gdshader` the air behind it. `day.tres`,
  `dusk.tres` and `night.tres` hold the numbers, and `light.gd` puts one of them in place. In a
  fight the place steps back a little and people don't, most of all by night (D-377): "In a fight"
  in `mood.gd` holds how much, and a surface with some `rim` counts as a person. Close to the
  camera people keep the colours they were painted with (D-392). `before.gd` and
  `ground_before.gdshader` are the look from before the overhaul, kept to compare with until it is
  done.
- **Models** go in `models/<setting>/<name>.glb`, or `models/shared/<name>.glb`, with the name
  from the map or the kind it counts as. A missing one falls back as `shapes.gd` says. They are
  never committed. A material whose name ends in `_skin` lets light in, as skin does.
- **Hair** is a see-through material whose name ends in `_hair`: strips that hold a picture of many
  hairs. `hair.gdshader` lets the light run in bands across it. It reads these from the model:
  - In the pictures the roots are below and the tips above, and the mesh has tangents.
  - The colour picture's alpha is how much of a point is hair, 0 between the hairs. Anything else
    there, such as a distance to the edge, draws as veils.
  - The surface picture: red is how open a hair lies between its neighbours, green how rough it is,
    around 0.5 and a little different for each hair, blue is 0.
  - Colours in the corners are the shade under other hair. No strand's normals point inward.

  It needs the desktop renderer (D-393). In the browser, hair and whatever else is see-through is
  drawn by `painted_hair.gdshader`, which is plainer.

## The hair test scene

`hair_test.tscn` shows five heads with black, brown, red, blond and white hair made of textured
strips, drawn by `hair_cards.gdshader` (#1256). It is there to judge the hair shader before it goes
on a character. No character uses it, and the exported view leaves it out. The heads and the shape
of their hair are stand-ins that the scene makes up, not an asset: no photograph or scan was used
for them, so don't copy or judge the shape. Hair for a character starts from real references
(D-386). Take a picture with

```bash
godot --path fight3d --rendering-method forward_plus res://hair_test.tscn -- --shot=/tmp/hair.png
```

and add `--close` for a close-up or `--back` for light from behind only. It needs the desktop
renderer: the browser's has no `textureQueryLod`, so there the shader doesn't compile and the hair
is white slabs. It also has lights of its own, while everything in the game is lit through
`light.gdshaderinc` (D-323).

## A finished place

`places3d/<setting>/<place>.zip` in the app's data folder (D-359). It lies over this project's
own files, so everything in it is under `place/`:

| File | What it is |
| --- | --- |
| `place.json` | `looks`: for each look its `kind`, the shader in `surfaces/` that draws it (`solid` when left out), and that shader's settings by name. `flame`, `lamp_glass` and `window` give light or let it out, and `water` is water. A colour is `"#rrggbb"` or `[r, g, b]`, and `picture` and `turf` are names of pictures. `boards`: for each board of the setting `at`, where the corner of its square A1 lies, as `[x, z]` in metres. `lamps`: for each lamp `at` as `[x, y, z]`, `strength` and `colour`. |
| `shapes/<look>.<anything>.res` | A Godot mesh with that look, in the place's own metres, Y up, with the marks below. |
| `pictures/<name>.webp`, `<name>_slopes.webp` | A picture that repeats, and how its surface leans. |
| `boards/<board>.heights` | How high the ground lies under the board: 32-bit floats from north-west to south-east, four to a square's side and one at the end, with 5 more squares on every side. |

The board's rules stay in the setting. Only its squares' lines are drawn over a place.

Every corner of a shape carries marks (D-362). They are bytes, and three of them travel in each
number of `CUSTOM0` (`a + 256 b + 65536 c`), because the browser's renderer hands on only whole
floats:

| Where | What it says |
| --- | --- |
| `CUSTOM0.x` | How much of the sky it sees; its tint, 128 for none; how worn it is, or how old a leaf is. |
| `CUSTOM0.y`, `.z` | The light from around by day and by night: the square root of red, green and blue, where 255 stands for 2 by day and 1 by night. |
| `CUSTOM0.w` | The light of all lamps, the same way, where 255 stands for 16. |
| `UV2.x` | How dirty it is, 0 to 1. Add 2 for every row that it lies down in the gap between two boards. |
| `UV2.y` | For a `window`: a number for the room behind it, 0 to 1. From 0.42 up somebody has a candle there at night. |

`water` has marks of its own: `UV2.x` is how deep it is there, in metres, and `UV2.y` how far it is
to a post or a hull, up to 1.5, for the foam round it. Its surface lies at height 0, so ground under
a board that lies below 0 is under water. The bottom has to go on until it lies 7 m down, where
nothing can be told apart any more.

## Building it

```bash
python fight3d/build.py
```

It fetches Godot 4.6.3 and its web template, checks both against known fingerprints, and writes
the packed files to `src/aigm/web/fight3d/`, which git ignores. Without them the app runs as
before and shows the flat board only. CI builds it for the browser tests, and the Dockerfile
builds it for the app on Fly.

```bash
python fight3d/build.py --windows
```

makes the Windows program, `dist/ai-gm.exe`, in one file. This one needs the app installed, for the
made-up fight. CI builds it, starts it on a Windows machine and keeps a picture of what it shows.

`tests/test_program.py` plays the program without a screen against the real app with the fake
models. To run the project from Godot, copy it with `build.copy(folder, program=True)` first: the
fonts and the made-up fight are put in there.

Andreas has said yes to fetching and running this version in every thread (24 December 2026).
Another version, or any other downloaded program, needs his yes first.

`/fight3d/test` in the running app plays a made-up fight of 20 figures and shows the frames a
second, for measuring a computer or a phone. "Packs and storage" links to it.
Add `?light=dusk`, `?light=night` or `?light=before` to see it in another light.
