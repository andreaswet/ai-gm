# Technical standard

Measured in Godot 4.6.3 (Compatibility renderer) in December 2026 with the benchmark characters.

## Budgets

| | Limit | Benchmark characters |
|---|---|---|
| Triangles, nearest level | 30,000 | 29,970 to 29,990 |
| Farther levels | made by Godot on import | about 15,000, 7,500, 3,700, then fewer, differing per figure |
| Bones | 100 | 59 to 86 |
| Bones per point | 4 | 4 |
| Meshes, materials, draws per figure | 1, 1, 1 (+1 for its shadow, +1 with outline, +2 for a weapon) | |
| Textures | three of 2048: colour, normal, surface | 5 to 6 MB per file |
| Face shapes | 9 | 9 for humans and dwarves, 7 for the animal folk |

Where the numbers come from: D-235 (30,000 / 12,000 / 4,000) and D-236 (3 million triangles, 1,000 draws, 20 figures, 100 MB download per fight). Twenty of these figures with shadows take 59 draws and 1.8 million triangles at 14 metres, 51 draws and 0.8 million at 27 metres. The four characters together use 119 MB of texture memory. There is no graphics card in the cloud machine, so frame rate has **not** been measured. Do that on a real desktop before raising any limit.

**The high-detail painted way** has limits of its own (`painted.md`, D-348). What it costs is in the table there.

Smaller enemies seen only from the fight camera can take 1024 textures (`--quick` uses them) and look the same at 27 metres.

## The file

One `.glb`: mesh, skeleton, three textures, twelve moves (eleven with a two-handed weapon) at 30 frames per second with needless keys removed, face shapes. Metres, feet at 0, facing +Z in Godot. `NAME.json` beside it holds facts for the game: seconds, moment of contact and speed of each move, height, weapon.

## Texture sheet

Hard edges and hidden places cut the surface into islands. Faces get about three times the density, soles and linings less. Borders between colours are drawn at twice the size and scaled down, so they stay clean.

## Into Godot

Copy into the project: `godot/toon.gdshader`, `outline.gdshader` (for the painted way `painted.gdshader` and `light.gdshaderinc`), `look.gd`, `character_import.gd`, and the setting's style file as `res://style.json`. Copy `[importer_defaults]` from our `project.godot` too: it names the import script and keeps every track. Then every `.glb` gets on import:

- the setting's shader in place of the standard material,
- looping idle, guard, walk and run,
- places to hang things: `RightHeld`, `LeftHeld`, `HeadWorn`, `BackWorn`, `BeltWorn`,
- `Body/Shape`, a capsule for clicking. It isn't for physics: figures stand on squares.

Godot makes the farther levels itself and picks one by size on screen.

Moves can be shared between figures in Godot by its retargeting, as the bones have the standard names. We store them in each file instead, because cloth and tails swing differently on each body. That costs about 1 MB per figure.

**Weapons and gear** are own files. `weapons.py OUT` makes the plain sword, short sword, axe, spear, bow and arrow. `weapons.py OUT cutlass pistol boarding_axe knife` makes the painted ones of pirates and sailors (`c3d/arms.py`), with `--light` for browsers: 3,000 to 10,000 triangles and pages of 512 in place of 7,000 to 22,000 and 2048. A bow has a slider `drawn`, the pistol a slider `fired`: 0 is cocked, 1 is after the shot. For hats, bags and shields use the hanging places. Armour that bends with the body has to be a part of the recipe.

## Known traps in Godot

- The Compatibility renderer washes out light when ambient light and a shadowed sun are added. The shader therefore ignores ambient light and makes shadows a tint.
- Loops are lost in glTF. The import script sets them.
- `BoneAttachment3D` can lag one frame behind when a paused move is set by script. In films, place things by hand.
