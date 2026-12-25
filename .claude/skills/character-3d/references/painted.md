# The high-detail painted way

Andreas approved this way of building on 24 December 2026 ("Yes, use it"), for every new character of a setting whose look is *true shapes, painted surfaces, real light* (D-320, D-322). The pirate captain in `characters/captain/` is its example: copy from him. The older way with drawn folds and a cel shader stays for settings that ask for it (see `painting.md`).

## What is different

| | Older way | Painted way |
|---|---|---|
| Light | Partly drawn into the surface | Only from the shapes: `fig.lit = "real"` |
| Colour | One flat tone per material | Brush strokes in a ramp of close tones: `strokes.Painted` |
| Close up | Colour only | Weave, seams, cracks, old brass, pores: `wear.py` as `grain` |
| Triangles | 30,000 | up to 500,000 on a desktop, and a light copy for browsers from the same recipe |
| Texture pages | One | Up to four: cloth, skin, hair, gear (`sheet=`) |
| Eyes, hair | Fixed to the head | Eyeballs and loose hair have their own bones |

## Order of work

1. **Body and head from the pictures.** `human.Human` with `traced=`, then `portrait` and `likeness` for the face: the front picture gives the pattern of the skin, the side picture the profile, `sculpt` carves what a picture shows as folds.
2. **Clothes from the skin outward, each over the finished one below it.** `drape.drape()` lets heavy cloth fall over what is under it. Folds that the artist drew are carved with `sculpt.Relief`.
3. **Shape first, in plain grey.** Judge it with `compare.py` before painting. No paint hides a wrong shape.
4. **Ramps from the picture.** Five tones per material, dark to light, read off the sheet. `compare.py` prints what each one would have to be multiplied with.
5. **Brushwork, then wear.** Strokes lead, several centimetres wide on cloth. No grid of threads, no scratches, no specks: a painter leaves them out. Wear lies in a few large patches.
6. **Hair last**, in broad locks. See below.
7. **Full build, light copy, checks, critic** (D-326: whoever builds it never decides that it is finished).

## Compare fairly

- **The picture is lit from the artist's side in every view.** Turn the light with the camera, or backs look too dark and blue and the paint is wrongly corrected.
- **One picture decides.** When a body sheet and a head sheet disagree, one gives the tone and the other the pattern. Never average them.
- **Look at the whole head in the picture's own size**, front and side, beside the model. Most faults of the captain's face showed there first, not in the large close-ups.
- **Trace on a grid** of ten picture points, enlarged six times. Lines traced from memory were always too straight.

## Hair that isn't leaves, wires or noodles

| Look | Cause | Do |
|---|---|---|
| Noodles, ropes | Six or more thin locks of the same width on each broad one | At most four, 0.28 to 0.60 as wide as the broad one, and flat (`flat=0.18`) |
| A curtain | Every lock lies on the head | Trace how far each stands off in the front picture too: up to 4 cm |
| Locks over the scarf or hat | Roots drawn above the edge of the cloth | Push every root above that edge under the skin |
| Gaps at the back | One layer | A second, darker layer 4 mm deeper, a little to the side |
| Stony grain | The number of a lock is read a tiny bit wrong at each point, and a random tone hangs on it | Round it (`Combed` does) |

Each lock is an S that begins under the cloth and ends in a point that turns outward. Behind, eight to twelve of them. The artist's strands are painted on (`Combed`), not modelled.

Loose ends make hair look like hair: the last quarter of a lock splits into strands with gaps (`fig.cut = ("hair",)`, the see-through channel). A beard needs shorn hair on the skin under it (`shave`), or it looks stuck on.

## A beard is one closed coat

Andreas on the captain's first beard: "the beard is missing spots." It was made of locks along lines traced from two pictures, so bare skin showed wherever the front picture ended and the side picture began, and under the chin, which neither shows. `beard.py` plants the hair the other way round, for beards, moustaches and fur alike:

1. **Where it grows** is one closed outline on the skin, from ear to ear and down to the throat (`skin_of`).
2. **Which way it lies** comes from the pictures where they see the skin squarely, and runs on evenly in between (`drawn`, `Flow`).
3. **Roots are spread over the skin itself**, equally close on every side (`Flow.roots`).
4. **Three layers** (`grown`): a dark undercoat like tiles, the locks one sees, and thin single hairs. The edge thins out into the cheek with short ones.
5. **Where hairs swirl or part**, such as at the angle of the jaw and under the nose, they run away from each other and leave a hole. `Flow.torn` finds these places, and a second undercoat runs across them. Only there: everywhere else it looks like a woven basket.

Good when no skin shows inside its outline from the front, both sides, three quarters and **from below**, in both copies, and when moustache and beard run into each other without loose pieces. `sides=3` for single hairs and a few points less per lock save a quarter of the triangles, and nobody sees it. An undercoat with three sides does show gaps.

## Eyes and mouth

- **Lids follow drawn lines, not a formula.** Trace the upper and lower edge and the iris in the front picture, and how far forward the eyeball lies in the side picture. `Lids(me, eyes, front)` does the rest.
- **The eyeball is round and turns.** Look from the side: the iris must be visible there too.
- **Open the mouth once** (`jaw_open`). Teeth, gums and tongue come with `human.head`, but a beard, a moustache and the dark behind them must fit.

## Cloth that is there but should not touch

Heavy cloth falls on *everything* it is given. A shirt that is later cut open must be handed over cut open: the captain's coat grew horns on both shoulders because it lay on a piece of shirt that nobody could see.

- `apart` (how far cloth keeps from itself) 4 to 5 mm. At 9 mm wool crumples like paper.
- Iron the armpits (`ironed`) after the fall: so much cloth meets there that it cuts into itself.
- Give sleeves 7 to 10 % more length and width than the arm. The rest becomes folds at the elbow.

## What is sewn on

A braid, a button or a collar that takes its weights from the nearest bone tears off in the first strong move. Give it `bones=Sewn(("coat",), seam)`: it goes with the cloth along that line and stays in one piece across it. Lay one braid along the whole edge (`joined_edges`) and never two that meet. On a lapel the cloth is turned over, so the gold goes on *beyond* the edge there. Laid on top it faces inwards and vanishes.

**A shirt collar is one piece**, sewn to the shirt from one end of the opening round the neck to the other (`dress.collar`): up from the seam, over a rounded fold, down to the free edge, with a notch cut into it. The captain's first one was a stand and two loose flaps that touched at one point, and Andreas saw at once that it floats. Good when the seam lies on the shirt all the way, both sides end together at the bottom of the opening, and nothing is seen through between collar and shirt. Its hold is `Sewn(("shirt",), fold, low, over=sheet, soft=0.03)`: every place goes with its own piece of the seam. By nearness alone the left and the right shoulder pull at neighbouring points at the back of the neck, and the collar tears there when he strikes.

Cloth that meets at a seam turns in on both sides and overlaps by 4 to 5 mm.

## Swinging parts

`rig.Loose(parent, tails, high, soft)` hangs hair on the nearest of a few chains, two links each. Eyeballs: `human.eyes(..., turning=True)`. `report["loose"]` names every bone that swings, so that moves know what to leave alone. The collar follows an arm only by a third (`Follow.firm(0.35)`), or it stretches when the arm goes up.

## Faults that only show in movement

A figure at rest hides all of these. Look at them in `hit`, `run` and `die`, from behind and from below (`look.py OUT.jpg MODEL.glb 180:1.1:0.6:5:hit:0.24 30:1.45:0.4:5:hit:0.24`), before the full build.

| Look | Cause | Do |
|---|---|---|
| Dark band where the upper coat meets the skirts | The upper part goes with the spine, the skirts with the hips, and the hidden strip between them is painted dark | Sew it on: `Follow(..., sewn=("Hips", how much))` for the upper part, and `held=` for the curtain, a little further down than the upper part reaches |
| Shirt or sash comes through the coat when he turns | Each layer goes with the bones nearest to it, so they part at the waist | One rule for all layers: the captain's `belted` holds coat, shirt and sash to the hips in the same measure |
| The seam is closed in the full copy, notched in the light one | One large face reaches from the held strip into the swinging part and pulls its edge along | `firm=` in `sheet_of_cloth`: rows of its own for the part that is held. Tuck the hidden edge a few millimetres in |
| Dark hole under the beard when the mouth opens | The chin moves, the beard doesn't | `morphs=human.carried(me, v)`. A moustache follows the upper lip only: `above=` its height |
| Sleeves and armpits crease like paper | Six times finer cloth shares each bend over a sixth of the distance | The rig shares it further by itself when `fig.fine` is 2 or more |
| Cloth or lining shows through a gold edge, but only in a move | Braid and cloth have faces of other lengths and bend at different places | `bones=Sewn(...)` with the line of the seam: `bend_together` does the rest. Look at idle, walk, run and hit, not only at the figure at rest |
| Sky between shirt and coat, seen from 40° | Nothing is drawn from behind, and an open coat shows its inside, down into the sleeves | `lined` along the opening and through the armholes |
| Sky seen through a hat or collar | Two parts that only meet in the front view | Let the inner part run on into the outer one all round |
| Rows of beads along folds, veins or seams, strongest in low sun | Something was read from single points: the light of a fold from the rows of a grid, the way to a line from its corners | Read it from the surface: `shapes.evenly`, `wear.beside` |
| Fingers stick together, webs between them | Weights by distance alone | `human.hand` gives each finger its own bones only |
| A frayed edge from the side | A hem cut out of cloth that lies in small waves | `ironed` along the line before `clipped` |

## The light copy for browsers

`build.py RECIPE PICS OUT/NAME/light --light` builds the same character with a fifth of the triangles and pages of 1024. Nothing in a recipe has to change. Look at it at playing distance beside the full one: nobody should be able to tell them apart there. Look at it close up too: thinning once ate a hole into the captain's chest. And look at it in `run` from behind: large faces show faults that the full copy hides.

## What it costs

Measured on the captain in Godot 4.6.3, Compatibility renderer. Nobody has measured the speed on a real graphics card yet.

| | Full | Light copy | Older way, for comparison |
|---|---|---|---|
| Triangles close up | 462,200 | 95,500 | 30,000 |
| File | 169 MB | 24 MB | 6 to 9 MB |
| Texture memory | 321 MB | 52 MB | about 30 MB |
| Draws for each figure, without weapon | 4, and 4 for its shadow | the same | 1, and 1 for its shadow |
| Twenty of them at 14 m, triangles with shadows | 10.7 million | 4.3 million | 1.8 million |
| Twenty of them at 27 m | 5.3 million | 2.0 million | 0.8 million |
| Building it on four cores | 15 to 25 minutes | 4 to 6 minutes | 1 to 3 minutes |

D-236 allows a whole fight 3 million triangles in a browser. So the light copy fits at the usual distance, but twenty *different* figures of this kind up close would not. Give ordinary enemies one body with other clothes and colours, and leave the full way to those who are seen close up.

Thin things need the size of a point on the page: a line narrower than that breaks into dots. `strokes` and `wear` take care of their own.

## Weapons and other small things

`c3d/arms.py` is the example. What it taught:

- **Trace the real one.** Give the outline of a good museum picture in its own pixels, with one number for the size of a pixel. The traced pistol had the right outline at once. The cutlass guard, made up from several, was rebuilt again and again.
- **A picture of the other side is worth as much.** The brass plate and the belt hook were wrong until they were traced too.
- Outlines go through `rounded()`, or every corner of the tracing shows.
- Small things need `fig.reach = 0.005`: ridges and hollows are looked for closer by.
- **Bright blades.** Real old iron vanishes against a dark coat from the fight camera. Steel is painted lighter than it is, with `metal` under 0.5 and a wide pale edge.
- **A grip is measured in the fist, not in the museum.** The captain needs a grip of 14 cm. Look at it from four sides in the hand, for a guard that cuts into fingers.
- Screws are turned, with a slot laid on. Cut out of a solid and thinned, a slot tears.
- Thin wire is made in lengths of less than 300 faces, or the light copy thins it away.
- **Metal and the wood of small things aren't laid on in strokes.** A stroke is as long as the handle: a blade looked like a board, a handle like a jigsaw. `wear.Calm` gives one calm tone and a few large patches; `Iron`, `Brass`, `Timber` and `Twisted` (cord) do the close-up part.
- **A flat piece needs `flat=True`.** Otherwise the narrow rounded rim bends the light over the whole face, and it looks dented.
- **A part that moves against its neighbours gets `apart=` a number**, or their painted shade stays behind when it moves. The pistol's cock and steel are the example, with the shape key "fired".
- **Look at the moving part in both states**, and check that nothing passes through anything: the first pistol's steel ran through its own pan.
- **A bent band, a wire or a wrap is built point by point** (`_bar`, `tube`), not cut out of a solid: at 1 mm thick that tears.
- **A hollow is a real hollow**, 5 cm down the barrel and right through the axe's eye. A dark disc is seen at once.
- A split stone is a body of flat faces (`HalfspaceIntersection`), not a rounded one.
- Work an outline out once on a grid (`_within`): the stock went from 203 seconds to 9.
- Look at every joint from above, below, behind and along the blade. That showed a guard cut flat by the edge of its box, and a ramrod that ended in the air.

## Not solved yet

The critic's list from the captain, most harmful first. He is a test piece, so it was not worked off on him. **The first character of the real game starts from it.**

1. **Nothing comes through cloth, and no cloth has holes, in any move.** Good when no scrap, shard or hole shows in coat, shirt or trim, in every picture of every move, from all sides, in both copies. The holes in the gold band came with the cure for the leg that came through the coat, so look there first.
2. **The collar stays on the neck.** The shirt's collar holds together now, the coat's is unchanged. Good when no sky shows between collar, shirt and neck while he is hit or falls. It needs cloth under it all round.
3. **A hand that touches the body lies on it.** Good when all fingers of a hand on the hip are whole and visible from behind. A long sword handle must not cut into the little finger, and the thumb closes round it.
4. **Hair and beard keep their light far away.** Good when at 100 pixels tall they are a calm shape, about as light as close up, by day and at dusk. The same for skin in the shade: measure it with `compare.py` before the full build.
5. **The beard in the light copy.** Built anew as one closed coat, but the critic hasn't seen it yet. Good when no bare patch or edge shows under it at face distance.
6. **Hair in soft clumps, not in ribbed bands.** Good when no lock has parallel grooves from end to end, no end is cut off and no bend is a corner. The rim of the ear stays readable.
7. **No beads on cloth in low sun.** Good when at dusk every fold of a hanging cloth is one smooth ridge.
8. **Folds in the shape and not only in the paint.** Good when the plain grey shape shows pull folds at chest, armpit and buttons.
9. **Small things at the face.** Good when a row of teeth shows in an open mouth, no hair floats beside it and no line traces the nose. The tips of a moustache sweep out over the beard as drawn: the captain's sink into it, so he looks a little glummer than in his picture.

Older ones, for characters that have such a thing: a **tied cloth** where every band runs into the knot and out again; **turned-back cuffs** that are open behind; **boots** whose tops stand as far apart as in the picture, with the trouser legs in the middle of them.
