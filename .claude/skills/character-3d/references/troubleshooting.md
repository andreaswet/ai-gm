# When something looks wrong

## Shape

| You see | Usual cause | Fix |
|---|---|---|
| Hair like leaves, paper or feathers | Separate thin locks | Thick clumps, fused; fewer and bigger |
| Hair like a board from the side | Drawn outline blown up straight | Lean it back with distance from the middle: `depth` in `blown_up` |
| Hair over the forehead like the peak of a cap | The hair stands off the skin at the hairline | `rise` in `human.scalp`; make the drawn hair thinner near its edge (`rim`) |
| Head sunk into the shoulders | The base body's short neck under a cloak | `"Neck"` in `build`, 1.45 for the human |
| Spikes on boots or trousers | A ring measured where the body has few points | `dress.section` handles it; give the ring a path inside the body |
| Bill or muzzle flat | Depth guessed too small | Look from the side; ask for a side picture |
| Pink in `holes.jpg` | Open cloth edge, or too much skin left out under hair | `skin_cloth` closes itself; use `human.covered` with a larger `deep` |
| Something dark on the chin or cheek | The hollow of the mouth comes out through a short chin | handled in `human.head`; check `shape=` changes |
| Face right in front, wrong from the side | Depth hardly shows in one drawing | `UNSEEN` in `portrait.py` keeps it near average; adjust with `shape=` |

## Colour

| You see | Usual cause | Fix |
|---|---|---|
| Muddy, double shadows | Painted shadow left in the colour | List the shadow colours after the lit one in `PAINTS` |
| Smears along the sides | Picture read where the surface turns away | Limit by angle, let locks carry on by tone |
| A neighbour's colour at a border | Not told apart | Name it in `against`, or settle the spot with `force` |
| Dark band between hair and forehead | Base paint between locks is dark on top | `human.under_locks` |
| Specks along the lip line | Mouth lining read by nearness | `portrait.on_skin` reads it exactly |
| Folds vanish | Drawn as a tilt only | `Folds` marks them in the surface map; shader's `fold_shade` above 0 |
| Folds sharp on a still figure, blotchy once it has a skeleton | Godot's Compatibility renderer loses the tangents of meshes that move | `toon.gdshader` works them out itself; any other shader or material needs the same |
| Specks of a strange colour in small builds | Islands too close at 1024 | Judge colours on a full build |

## Moves

| You see | Usual cause | Fix |
|---|---|---|
| Sleeve tears when the arm lifts | Cloth follows the trunk by nearness | `bones=Follow(...)` or `me.limb(...)` |
| Spot of tunic on the cloak | Layers collide | Order of `curtains`: inner first. Then the cloak stays off by itself |
| Cloak like a tent when lying | Something pushes from below | `lay` in `cloth.py` spreads it out over the body as it ends; look what holds a joint up there |
| Someone who has fallen lies in an arch, or hovers | A knot, a buckle, a cuff or a fist carries the body | What gives way is said in `pressed` in `lying.py` |
| Feet slide in the game | Figure moved at another speed than the move was made for | Use `metres_per_second` |
| A move keeps the turn, bent toes or face of the one before | Tracks that stand still were left out | Import with `animation/remove_immutable_tracks` off; `godot_check.py` lists what is left unset |
| Figure swings back after a turn | The game didn't take over the turn | Use `turns`, see `moves.md` |
| Hand not on the weapon | Second hand can't reach | Smaller `two`, or bring the right hand closer |
| Arms through the belly | | `stance=dict(belly=0.06)` |

## Tools

| You see | Fix |
|---|---|
| "Godot took no picture" | `$GODOT` wrong, or `xvfb-run` missing. Run `setup.sh` again. |
| Even squares fail (`quads`) | The shape has holes or inner walls. `fuse` it first, or use `tris`. |
| A build changes although nothing changed | Look for randomness without a seed. All recipes give the same file each time. |
| Everything is slow | Two to four builds side by side at most; `--quick`; look at one sheet with a small script instead of the whole review |
| Python can't find `bpy` | Use `/opt/c3d/venv/bin/python` |
