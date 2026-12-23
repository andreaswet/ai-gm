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
| turn_left, turn_right | 0.7 | | |
| attack (slash, or thrust with two hands) | 1.4 | 0.40 | |
| heavy_attack (one hand only) | 2.6 | 1.05 | |
| shoot, cast | 1.8, 1.65 | 0.95, 0.80 | |
| hit | 1.85 | 0.10 | |
| die | 2.3 | 0.10 | |

`metres_per_second` in the character's `.json` says how far walk and run go. The game must move the figure at exactly that speed, or its feet slide. `turns` says how far a move leaves the figure turned (90 to the left, -90 to the right): while the next move fades in, the game turns the figure itself by that much, evenly, or it swings back. `plan` and `state` in `scripts/fight_film.py` show how.

## Add or change a move

1. Sketch it as four to nine keys: ready, wind-up, just before contact, contact, follow-through, lowest point, recovery, ready.
2. Hips lead, chest follows, then arm, then weapon. The weight goes onto the front foot at contact.
3. Contact comes about 0.4 s after the order for a normal attack. The follow-through lasts longer than the strike. Add a stop of 0.07 to 0.12 s at contact.
4. Exaggerate for distance: a pose must read as an outline from 27 metres.
5. Put it in `library()`, build one tall and one short character with `--quick`, and look at `moves.jpg` and the film.

Style: Dragonbane is lively. Andreas found the first lively moves too cartoonish for Pirate Borg, so heavier and slower timing belongs to that setting. The move library has no per-setting versions yet.

## Things that swing

Cloth, tails, ears and plaits are simulated while the character is built and stored in the moves, so they cost nothing in the game. Settings per chain: `hang` (1 hangs straight down, 0 keeps its angle), `quick` (how fast it follows), `body` (how much a cloak follows the shoulders). Limbs push cloth away. Skirts under a cloak push the cloak away.

A move that starts from another pose than the one before is mixed for 0.16 s in the game. Cloth doesn't know about that mix, so keep the first and last pose near `guard`.

## Faces

`blink`, `blink_L`, `blink_R`, `smile`, `frown`, `angry`, `surprise`, `hurt`, `jaw_open`. The animal folk have no `frown` and `surprise`. Moves use them by themselves (gritted teeth in an attack, a wince when hit). The game may add blinking and moods on top.

## What gets measured

For every move: how far planted feet slide, how deep anything goes into the ground, how much sticks through cloth, and how far neighbouring points are pulled apart (torn cloth). Limits in `config/budgets.json`, meaning in `quality.md`.
