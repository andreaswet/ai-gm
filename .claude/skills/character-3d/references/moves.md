# Skeleton and moves

## One skeleton for everyone

Bone names follow Godot's humanoid profile, so moves from elsewhere can be retargeted in Godot too. All figures have the same body bones. Extra ones are added per character: chains for skirts, coats and cloaks (`human.curtain`, `rig.Curtain`), tails, ears, plaits (`tails=`, `extra=`), and four fingers or three.

`RightGrip` and `LeftGrip` sit in the closed palm. Every weapon has its origin where the hand holds it, so it fits every character.

## Why one move fits all bodies

A move isn't stored as bone angles. It is a list of **key poses**: where hips, feet and hands are, where the weapon points, how trunk and head turn. Distances count in hip heights and arm lengths. Each body works out its own joints, so a dwarf and a wolfkin play the same slash, feet stay where they were put, and broad chests and big bellies keep the hands clear (`stance`).

The key names are explained at the top of `scripts/c3d/moves.py`.

| Move | Seconds | Contact at | Loops |
|---|---|---|---|
| idle, guard | 5.0, 3.6 | | yes |
| walk, run | 1.06, 0.68 | | yes |
| walk_start, walk_stop, walk_stop_left | 0.6, 0.8 | | |
| run_start_left, run_stop, run_stop_left; lively ones differ per weapon | 0.5 to 1.25 | | |
| turn_left, turn_right, idle_turn_left, idle_turn_right | 0.7, 0.95 | | |
| draw, rest: from idle to guard and back | 0.85, 1.15 | | |
| attack (slash, or thrust with two hands) | 1.4 | 0.40 | |
| heavy_attack (one hand only) | 2.6 | 1.05 | |
| attack_parried (one hand, grounded): the cut that meets a blade | 1.25 | 0.40 | |
| parry | 0.95 | 0.16 | |
| shoot, cast | 1.8, 1.65 | 0.95, 0.80 | |
| hit | 2.05 | 0.10, grounded 0.30 | |
| die | 2.3, grounded 3.2 | 0.10, grounded 0.30 | |

The seconds are those of the lively set; the character's `.json` has them for each figure. The game starts `hit` and `die` so much before the blade lands as "contact at" says. In the grounded set he sees the blow coming, and his own blade is out of the way when it lands.

`_left` means that it begins with the left foot: the one that goes first in a start, the one that lands in a stop.

Nobody writes the first and last steps, the turns, `draw` and `rest` by hand. `scripts/c3d/steps.py` works them out from the standing poses and the walk and run. Give a character another walk or another guard, and the steps that lead there come with it.

`travel` in the report says for first and last steps how far the figure has come at every thirtieth of a second. `pace` says how much slower than normal the walk or run goes where such a step joins it. Every other move ends where it began, `hit` included: he is driven back two steps and comes forward again, so he never leaves his square.

`metres_per_second` in the character's `.json` says how far walk and run go. The game must move the figure at exactly that speed, or its feet slide. `turns` says how far a move leaves the figure turned (90 to the left, -90 to the right): while the next move fades in, the game turns the figure itself by that much, evenly, or it swings back. `plan` and `state` in `scripts/fight_film.py` show how.

## Lively or grounded

There are two sets with the same names. **Lively** (`moves.py`) has big gestures for a cheerful setting like Dragonbane. **Grounded** (`grounded.py`) is for a grim one: short practised cuts from the arm and the wrist, one heavy cut with the whole weight, a hand on the ribs after a hit, and a slow fall over the propped blade. The setting's style file says which set its characters get (`"moves"` in `config/styles/`). Grounded has no `shoot` and `cast` and nothing for two hands yet, so those moves stay lively.

Two fighters stand 1.5 metres apart, a square of the game (D-236). At that distance the blades of `attack_parried` and `parry` cross at the moment of contact, a third of the way up the attacker's and near the hilt of the other, and neither passes through the other. Change one of the two and the other has to follow.

At 1.5 metres an arm and a blade reach further than the other one's neck. So a cut steps in only a little (the hips come 2 to 3 hundredths of a leg length forward) and the blade stops with its last hand's breadth at the neck or the chest. A longer step puts it through him.

## Moves of one character

A character that the players see often may get ways of its own: a `moves.py` beside its recipe with a `library()` that returns its clips. The captain (`characters/captain/moves.py`) is the example, a `Grounded` with another stance, a sailor's rolling walk (`roll`), his own way to draw, and two small habits. `between_times` in `steps.py` lays such habits over the idle, and the game plays any move called `idle_...` now and then while a figure waits.

## Playing them in Godot

`godot/actor.gd` plays the moves, `godot/pose.gd` has the last word on the pose. Together they do what a stored move can't:

- **From one move into the next** the old movement rings on for a moment and fades, so nothing jumps and nothing stops dead. Coat, sash and hair swing on by themselves for longer (`loose` in the report names those bones).
- **To a square**: `go()` picks the first step, the number of half turns and the last step that come closest to the distance, and makes the stride up to a sixth longer or shorter for the rest. The last foot lands where he will stand. If he still has to draw, he runs off as soon as both feet stand.
- **A blow in the middle of something**: whatever he was doing ends there. He keeps what he had turned so far, and `go`, `face` and `stance` tell whoever waits that he didn't get through.
- **Feet**: a foot on the ground stays there, whatever the body does, and stands on the ground there is, also on a slope. Pushed too far, he takes a small step. A foot that the move itself carries along or turns on its heel is left alone: before that, he took a weightless little step after every walk.
- **Coat over other legs**: on a slope and between two moves the legs are elsewhere than the stored cloth thinks. The coat then keeps the distance it had, and gives way softly. Only within 12 metres of the camera.
- **The fallen** lie along the slope of the ground (`falls` in the report says from when to when).
- **Pushed off his square**: `struck()` drives him back and lets him step up again to where he stood, during the steps the move has anyway. Before, he stayed 12 cm behind, and every later blow fell short.
- **Eyes**: head, neck and chest turn to what he watches.

It costs a tenth of a millisecond for each figure and picture on one processor core, a third of it for playing the stored move, and a third of a millisecond within 12 metres of the camera. Switch `pose.active` off for figures far away in a crowd.

Never stretch the time between two poses to 0: Godot sometimes asks twice for the same moment, and a speed worked out from that made him hop.

## Hands and hilts

`scripts/c3d/hold.py` closes the hand round the hilt, joint by joint from the finished skin: the fingers bend until they touch it, the thumb lies over them, and the index finger stays under the crossguard. It also says how long a hilt this hand needs (`hilt` in the report). `weapons.py OUT hilt=0.127 sword` makes a sword with that hilt. Glove, claw or bare hand: look at it from six sides once.

Not solved yet: when the sword leans in the hand (waiting, the ordinary cut) the handle can cut the tip of the little finger, and the thumb stands off. Look at both on the first character with new hands: all four fingertips whole, on the handle or the palm, in every move.

## Feet that carry

- `within_reach` in `motion.py` lowers the hips, smoothly over a few pictures, when a foot that stands flat would otherwise be out of reach. Without it the heel lifts and the boot folds.
- `braking` in `steps.py` ends a run over two or three steps. Each foot lands ahead of the hips and takes some of the speed. `still` says when he stands, `far` how far on.
- `setting_off` leans first and steps then. The speed comes from the foot that pushes.

## The dead

`drop=(trunk, head, arms, left leg, right leg)`, each from 0 to 1, lets go of a part: `scripts/c3d/lying.py` turns it until it touches the ground, whatever the build of the body and the thickness of its boots, and lays the blade flat. It is the flesh that lies: belly, belt, cuffs and hat give way and sink in, where nobody sees them. Cloth under the body stays under it, and a coat or cloak ends up spread over it, worked out beforehand. So the keys of a fall only say roughly where everything ends. Let every limb land at another moment. `slackR` and `slackL` let go of a foot, `limp` of the head, `laxL` of the free hand.

- A loaded foot stays on the ground until the hip has landed. Nothing pushes it away before.
- After a deadly blow hips and head only go down or pause. A man who rises again is not dying.
- He is driven back by real steps that are stored in the move. The game shifts him 0.12 m at most: more, and his feet stay behind and the boots come through the coat.
- The hand on a wound goes round the coat and stays in front of it, where one can see it.
- What is in the ground gives way by itself, limb by limb, and the legs are worked out again from where the hip came to lie. Before, one toe or finger under the ground lifted the whole body, and he hovered.
- His hip never passes over a foot that stands. There the leg has no direction left and whips round in one picture. Let the foot slide outwards and the knee fall open (`kR`, `kL`), so that he comes to lie on his face with one leg drawn up beside him.
- Let a leg go slack over a sixth of a second, and only by three quarters if the foot lies on its side. All at once, the foot jumps.

## Add or change a move

1. Sketch it as four to nine keys: ready, wind-up, just before contact, contact, follow-through, lowest point, recovery, ready.
2. Hips lead, chest follows, then arm, then weapon. The weight goes onto the front foot at contact.
3. Contact comes about 0.4 s after the order for a normal attack. The follow-through lasts longer than the strike. Add a stop of 0.07 to 0.12 s at contact.
4. Exaggerate for distance: a pose must read as an outline from 27 metres.
5. Put it in `library()`, build one tall and one short character with `--quick`, and look at `moves.jpg` and the film.

What the critics found on the captain, true for everyone:

- Losing speed takes a foot clearly in front of the hips, over two steps, and he sinks and leans back against it.
- One sole carries him in every picture. The other foot leaves the ground only when his weight has gone from it.
- Standing on one leg shows: the hip rises on that side and the other knee gives.
- A sword at ease rests on something: the ground, a shoulder that it touches, a hand.
- A blow lands when the last hand's breadth of the blade lies on neck, shoulder or chest as long as it is held, seen from both sides, with nothing coming out behind. The one who is hit moves away at once, so aim 6 to 8 cm deeper than where he stands. Measure it in the fight and not only in the two stored moves, also for the second and third blow.
- After a blow the blade ends beside the other one, not in him. Fingers open and close when a hand strokes or grabs, and hang loose when it does nothing.
- One picture that differs from the ones before and after it is seen at full speed, and a sheet of every third picture misses it. Print where knees, ankles and toes are, picture by picture, for anything fast. `actor.gd` updates the skeleton before a new move begins, so the mix starts from where he really is.
- Between two stances the point of the blade stays off the line of the other one's face, or whoever leans in runs into it.

Andreas found the first lively moves too cartoonish for Pirate Borg. That game takes the grounded set.

## Things that swing

Cloth, tails, ears and plaits are simulated while the character is built (`scripts/c3d/cloth.py`) and stored in the moves, so they cost next to nothing in the game. Cloth lies on the body: the shape of thighs, shins, hips, arms and trunk is measured from the finished skin, and a sash hangs straight down in front of the coat. (It used to lie on the coat. Then every fold of the coat threw it about.) The free hand goes round it. Settings per chain: `hang` (1 hangs straight down, 0 keeps its angle), `quick` (how fast it follows), `body` (how much a cloak follows the shoulders). Cloth feels it when he sets off, turns and halts. Heavy wool follows slowly and swings past before it settles; a stiff leather apron follows at once. Tails with `hang` 0.75 or more fall like cloth, others keep their shape like hair.

A move that starts from another pose than the one before is mixed for 0.16 s in the game. Keep the first and last pose near `guard` all the same.

## Faces

`blink`, `blink_L`, `blink_R`, `smile`, `frown`, `angry`, `surprise`, `hurt`, `jaw_open`. The animal folk have no `frown` and `surprise`. Moves use them by themselves (gritted teeth in an attack, a wince when hit). The game may add blinking and moods on top.

## New moves on a finished figure

`$PY scripts/rebake.py OUT/NAME RESULT` works the moves out again on a figure that has been built, in about a minute. Fingers and cloth are fitted to that figure, and `OUT/NAME` stays as it is. Add `grounded` or `lively` to try the other set. Don't copy moves from one build to another when hands, grip or coat have changed.

## Look at it moving

Numbers and single pictures don't show everything. Before you call a move done: put the pictures of every third moment in one sheet, from the side and from the front; and let it act in Godot, from the move before into the move after:

`$PY scripts/act_film.py story.json OUT.mp4` plays a small scene with `actor.gd` and `pose.gd`. A story is a list of what each figure does: go, run, ready, strike, wait. It also prints how far feet on the ground slip in each move. Above 5 mm for a picture something is wrong. `--numbers` skips the pictures. `fight_film.py` plays the bare moves without any of that.

## What gets measured

For every move: how far planted feet slide, how deep anything goes into the ground, how much sticks through cloth, and how far neighbouring points are pulled apart (torn cloth). Limits in `config/budgets.json`, meaning in `quality.md`.
