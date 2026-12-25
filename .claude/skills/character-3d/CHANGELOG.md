# Changelog

Versions follow `major.minor.patch`: major when old recipes stop working, minor for a new method, look or limit (Andreas approves these first), patch for bug fixes. One pull request per version. To go back, revert that pull request; the approved models of every version stay in the project files under `3d-characters/benchmark/`.

## 1.3.2 · 2026-12-25

The four painted weapons after their first independent review (D-326). No new look or limit.

- `arms.py`: the pistol is built anew from photos of a real sea pistol: a cock that grips a wrapped stone, a steel that shuts over a hollow pan, a real bore, the barrel lying in the wood, and a cock drawn fully back when ready. The cutlass's guard is closed and holds the blade, its wire lies in grooves. The axe has an eye with a wedge, the knife two scales on a tang.
- `wear.py`: metal, cord and the wood of small things are painted calmly (`Calm`), no longer in strokes like planks (`Metal` is gone).
- `strokes.py`: on small pages single bristles are left out. They came out as stitches in the light copies. Characters get a little calmer by it.
- `figure.py`: `flat` for pieces with flat faces, `apart` for parts that move against each other. Nothing changes for recipes that don't use them.

## 1.3.1 · 2026-12-25

Two faults that Andreas saw on the captain ("The captain's shirt collar is floating, and the beard is missing spots."), repaired in the way beards and collars are built, so that no later character inherits them. No new look or limit.

- `beard.py`: a beard is one closed coat of hair, planted all over the skin, also under the chin and where neither picture sees it. Moustaches and fur use the same.
- `dress.collar`: a shirt collar in one piece, sewn to the shirt round the whole opening. `rig.Sewn` holds a broad piece by its own stretch of the seam (`over`, `soft`), so it no longer tears at the back of the neck in a strike.
- The captain's recipe uses both. He is a test piece and was not built anew as a whole.

## 1.3.0 · 2026-12-25

New moves for every character. Andreas approved them on 25 December 2026 ("Yes, for every new character"), D-353. The guide is `references/moves.md`.

**New**
- First and last steps, turns on the spot, drawing and putting up, a parry and a parried cut, all worked out from the standing poses and the gaits (`steps.py`).
- A second set for grim settings (`grounded.py`). The setting's style file says which set its characters get (`"moves"`). A character may have a `moves.py` of its own; the captain is the example.
- `godot/actor.gd` and `godot/pose.gd` play the moves in the game: feet stay put, also on a slope, moves run into each other, figures walk to a square and look at each other. `act_film.py` films small scenes with them.
- Coats, cloaks, sashes and hair lie on the measured body (`cloth.py`) and swing on after a move. An elbow that comes back pushes a cloak away.
- The hand closes round the hilt, measured on the finished skin (`hold.py`). The report says how long a hilt it needs, and `weapons.py hilt=0.127 sword` makes that sword.
- The dead lie flat on any ground, whatever their build (`lying.py`). The body rests on its flesh; belly, belt, cuffs and hat give way under it. Coats and cloaks come to lie over them.
- `rebake.py` fits the moves to a figure that is finished already, in about a minute. `cuts.py` measures where cloth cuts through a body.

**Fixed for everyone**
- A foot that slid at every change of move, boots that folded, a run that stopped as if against a wall.
- Blades that went through a neck, and a heavy blow that fell short because whoever had been hit stood 12 cm behind his square from then on.
- A fall in which the body hovered, a leg whipped round, and a stout man ended up in an arch over his own belt buckle (Andreas saw it, 25 December).

**Not solved yet**
- At the highest point of a run or of a stagger, an elbow can still show through a cloak from behind.
- When the sword leans in the hand, the handle can cut the tip of the little finger, and the thumb stands off.
- The grounded set has no shot, no spell and nothing for two hands. Those stay lively.

## 1.2.1 · 2026-12-25

The first weapons for the real game, in the look and the way of building that Andreas approved. No new method, look or limit.

- `weapons.py OUT cutlass pistol boarding_axe knife`: weapons of pirates and sailors around 1716, after museum pieces in the reference library (D-324). They are made in `c3d/arms.py`, and `--light` makes the copies for browsers. Without names the tool still makes the older plain weapons, exactly as before.
- `wear.Iron` and `wear.Timber`: dark, slightly rusty iron, and wood with its grain.
- `Figure.reach`: how far around a point ridges and hollows are looked for. Small things need less than a person.
- `references/painted.md` has what the weapons taught, and the critic's list that the first character of the real game starts from.

## 1.2.0 · 2026-12-25

The first round with an independent critic (D-326), on the pirate captain. He is a test piece, so this holds what every later character inherits from him. The guide is `references/painted.md`.

**New for the painted way**
- `lids.py`: eyelids are laid along the lines of the picture, on a round eyeball, with soft lashes and a moist edge.
- Hair and beards end in loose strands with gaps between them. The hair page has a see-through channel (alpha mode MASK), and `look.gd` hands it to the game's shader.
- A mouth that opens shows teeth, gums and a tongue. Only the teeth shine, so that no grey sky is mirrored in it.
- Hands: each finger only knows its own bones, the wrist bends in a curve, the palm has its lines, nails sit in the flesh and no two joints have the same creases.
- `rig.Sewn` for braid, buttons, collars and lapels: they go with the cloth along their seam and keep their shape across it. `rig.Given` for a part that brings its own weights.
- `dress.lined` gives an open coat an inside, so that the sky doesn't show past the shirt.
- One gold edge from the lapel round the corner of the hem (`rim`, `inwards`, `joined_edges`, `braided`), and a hem that shows how thick the cloth is.

**Fixed for everyone**
- Fine folds, veins, seams and scratches turned into rows of beads in low sun. They were read from the nearest point of a fine shape or line, not from the surface between the points.
- Slanted folds climbed in small steps.
- On small pages thin brush lines broke into dots.
- In the light copy a gold edge tore when the coat swung. Braid and cloth had long faces that bent at different places. Along a seam neither has a face longer than 3 cm now (`Figure.bend_together`).
- The check for holes took the gaps between loose hair ends for holes.

**Calmer**
- No grid of threads, no scratches, no specks and no herringbone over the brushwork. Wear lies in a few large patches. `Woven` lost `streaks`, `Braid` lost its chart.

## 1.1.1 · 2026-12-25

- Fixed: pictures closer than about half a metre showed stair-shaped dark specks where hairs or layers of cloth lie on each other. The model was fine. The studio's camera looked four kilometres deep, so its depth steps were a quarter of a millimetre. It now ends just behind the figure.
- Labels on sheets can be read on dark pictures too.

## 1.1.0 · 2026-12-25

A second way of building, for settings with painted surfaces and real light. Andreas approved it on 24 December 2026 ("Yes, use it"). The guide is `references/painted.md`, the example is the pirate captain in `characters/captain/`, and D-348 has the limits.

**New**
- Heads made in the round from the front and side pictures: `portrait.py`, `likeness.py` and `sculpt.py` find the skull, carve the folds and read the skin's pattern off the picture.
- Clothes fall and fold by themselves over the body (`drape.py`). Drawn folds are carved into them.
- Paint in brush strokes that follow the form (`strokes.py`), and quiet wear: weave, seams, cracks, old brass (`wear.py`).
- Hair as broad locks with painted strands (`locks.py`). Loose hair, sash ends and eyeballs have their own bones.
- `painted.gdshader` with one light shared with the harbour (D-323), and the style `dark-caribbean.json`. It replaces `pirate-borg.json`, which still asked for black shadows and faded colour (#1068).
- `build.py --light` makes the copy for browsers. `compare.py` puts model and picture side by side, place by place, and says how far the colours are off. `look.py` takes any picture of any character: side, light, moment of a move.
- `budgets.json` has limits for this way and for its light copy.

**Changed for everyone**
- The human is built the gentler way and looks more like his drawing. The dwarf, the mallard and the wolfkin look as before.
- Beards and moustaches follow the mouth, cloth can be sewn to a bone, and finely divided cloth bends evenly.
- Close pictures have clean shadows.

## 1.0.3 · 2026-12-24

- Fixed: fine folds, quilting and fur showed on still figures but faded to blotches on every figure with a skeleton. Godot 4.6.3's Compatibility renderer loses the tangents of meshes that move, so the normal map pointed the wrong way. `toon.gdshader` now works the directions out from the surface. It needs no new models: the approved ones look clearer at once.

## 1.0.2 · 2026-12-24

- New standing rule from Andreas: "Every model should be compared and contrasted by you with previously made models." `lineup.py` makes the sheet for it, in colour and in plain grey, and `references/quality.md` says how to read it.

## 1.0.1 · 2026-12-24

- Godot 4.6.3 with the known fingerprint may be fetched and run in every thread without asking first. Andreas said yes to this on 24 December 2026. Any other downloaded program, and any other version of Godot, still needs his yes.

## 1.0.0 · 2026-12-23

First version. Built from the lessons of the first human, mallard and wolfkin (see `references/background.md`), then tried on a dwarf it had never seen.

**New since the first three models**
- One recipe per character on shared tools, in place of three separate piles of scripts.
- Colour textures hold flat material colours. Painted shadows were taken out of them and became folds that react to the light.
- A cel shader for Godot with a style file per setting. Corner shading is much weaker.
- Hair, fur, feathers and beards are thick clumps fused into one mass, in overlapping rows, with the drawing's own outline.
- A human face is fitted to the drawn one, with blinking and six expressions.
- One skeleton with Godot's bone names, one library of twelve moves that fits every body, and cloth, hair and tails that swing.
- Weapons are separate models in shared sockets.
- Folds from the drawing stay visible in light and shade, as strong as the setting wants (`fold_shade`).
- An automatic check that photographs each character in Godot, compares it with the drawing and measures sliding feet, clipping and tearing cloth.

**Faults found and fixed at the end of the first round**
- Cloth outlines went wrong where the body has few points: spikes at boots, bent trouser legs.
- Drawings seen from below were smeared over the top of the head. The crown now gets its own locks.
- Picture colours were stretched along the sides of the mallard's and the wolfkin's heads.
- Drawn folds vanished in full light and in full shadow.
- Small gaps where one could look into the head or under a cloth edge. A new check photographs each figure from 60 sides and marks them.
- Mouths and bills showed skin or nothing when they opened. They now have a dark inside.
- The tunic came through the cloak while shooting.
- The human's head sat too low between the shoulders, and the hair of the human and the dwarf stuck out over the forehead like the peak of a cap.
- Feet and capes sank into the ground in the fall.
- A move could keep something of the one before: a hurt face while walking, bent toes, a turned body. Every move now sets every bone and the whole face, and the Godot check lists what one leaves unset.
- After a turn the figure faced the wrong way. The facts file now says how far each move turns it.
- The heads of the spear and the arrow were folded over themselves, with red and brown streaks along the edge.
