# Modelling

Read the recipe you copy from next to this. The tools are in `scripts/c3d/`, each with a short explanation at the top.

## Space

x to the character's left, y backwards, z up, the ground at 0. For bodies from the shared base one unit is a metre. For characters built from full pictures, 1,000 picture points are one unit. The build scales to `HEIGHT` in metres at the end.

## A recipe

`HEIGHT`, `HELD` (the weapon in the hand), `STYLE` (its setting, a file in `config/styles/`), `WEAPON = "two_hand"` if needed, `ACCEPT` (checks it may fail, with a reason), `PAINTS`, traced points, and `build(folder)`, which returns a `Figure` with parts and a skeleton.

`fig.add(name, points, faces, paint, ...)` adds a part:

| Setting | Meaning |
|---|---|
| `tris=2000` | light version that keeps the outline: hair, boots, hands, buckles |
| `quads=800` | even squares: things that bend |
| `bones="body"`, `"Head"`, `["Head","Neck"]`, `Follow(...)`, `"Cloak"` | what it moves with |
| `density=1.3` | more or less of the texture than its size gives it; may be a function (faces get 3) |
| `mirror=True` | also make the other side |
| `soften=3` | smoother shading on sculpted fur |
| `sharp=20` | edges steeper than this stay hard: blades, buckles |
| `morphs`, `metal`, `rough` | face shapes, metal shine |

The heavy sculpted version of a part is kept only to give the light version its shading.

## Bodies

- **Human, elf, dwarf, halfling, orc:** `human.Human(MARKS, BODY, big, build)`. BODY mixes the base bodies (young, old, muscle, weight, female, male). `build` changes the length and thickness of each bone, so a dwarf is the same body with short legs and thick arms. `big` makes head and hands larger than life so they read from the fight camera (1.09 for the human, 1.30 for the dwarf's drawing). Compare the neck with the drawing: the base body's is short, and a cloak or a mane makes it look shorter (`"Neck"` in `build`).
- **Animal folk:** body and head from the pictures' outlines (`loft`, `spread`, `cutout`) and simple solids melted together (`smin`). See the mallard and the wolfkin. Hands can still come from the base body.

## Faces

Human faces: trace `MARKS`, and `portrait.Face` finds the head's turn and the mix of about 80 face shapes, then bends the last millimetres. `face_miss` under 4 (in 1/160 of the face height) is a good fit. Eyes are real balls with lids that close, the mouth opens onto a dark inside, and `EXPRESSIONS` come for free.

Animal faces: solids for skull, cheeks, brows, muzzle or bill. Keep the bill or muzzle as deep as the drawing suggests: a flat one looks right only from the front. Always look from the side and from 40 degrees.

## Hair, fur, feathers, beards

One method for all, in `clumps.py`. Thin separate strands and flat cards look like leaves or paper, which was the main fault of the first models.

1. A **base** hugging the skull (`human.scalp`). In front it grows out of the forehead and gets thicker upwards (`rise`). Seen from the side it must not stick out like the peak of a cap.
2. The **drawing's own outline**, blown up into a cushion (`pics.cutout`, `blown_up`). Lean its edges backwards so that from the side it doesn't look like a board.
3. **Clumps**, thick closed wedges with their roots sunk in: `shingles` for rows round the sides and back, `crown` for the top, `lay` for single locks along the surface, `Mass.braid` for plaits.
4. **Fuse** it all into one skin (`fuse`), keep the largest piece, make it light.

Aim for a few big shapes, some middle ones and a handful of small flicks at the outline. Vary lengths and directions, avoid mirror symmetry. Three tones, one per clump.

## Clothes

Work from the skin outward, one part per garment, and measure from the garment underneath.

| Need | Tool |
|---|---|
| Close-fitting shirt, tunic, jerkin | `skin_cloth`: the body's own surface moved outward. Its open edges turn in to the skin by themselves. |
| Sleeves, belts, cuffs, trouser legs, bracers | `wrap`: rings round a path, sized to the body |
| Skirts, coat tails | rings into a sheet, then `thicken` |
| Cloaks | `cloak`: laid over everything that is worn, with your hem line |
| Collars, hems, cords | `tube` |
| Boots | `human.boots`, `human.turndown`; trousers end inside the boots |
| Clasps, buttons, odd shapes | a distance field through `surface` |

- Cloth has thickness everywhere: a rolled edge, a hem or a turned-in opening. Never leave a bare edge.
- Make trims (gold edges, belts, cuffs) real shapes, a little thicker than life. They survive distance, thin painted lines don't.
- Big folds are shape. Small folds are painted with `Folds`, see `painting.md`.

## Topology

- Rows of squares round every joint, at least three rings at elbow, knee and wrist. `wrap`, `skin_cloth` and the base body give that.
- No row of long thin triangles across a bending place.
- Nothing hidden: skin under hair is left out with `human.covered`, skin under cloth stays out of the recipe. The gap check will tell you if you took too much.
