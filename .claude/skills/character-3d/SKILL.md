---
name: character-3d
description: Turns character illustrations into finished, animated, game-ready 3D characters for Godot, using Blender scripts and no paid service. Use this whenever the work touches a 3D character, creature, companion, NPC or enemy, its face, hair, clothes, skeleton, moves, weapon or shading, or the pictures such a model is made from, even if the request only says "make her in 3D", "his cloak looks wrong", "add a dwarf" or "we need goblins". Also use it to check, compare or improve existing character models, and to improve this pipeline itself.
---

# From an illustration to a 3D character

A character is a **recipe**: one Python file that reads the character's pictures and calls shared tools. Building it gives one `.glb` file with one mesh, one to four materials, a shared skeleton, about 24 moves and face expressions. The same recipe always gives the same model, so any fault is fixed in the recipe or in the tools, never by hand in the model.

**The illustration is the authority.** When a rule here and the picture disagree, follow the picture. What Andreas has said about a character beats both.

## Set up (once per machine)

1. `bash scripts/setup.sh` installs Blender as a Python library in `/opt/c3d/venv` (about 10 seconds to a few minutes). `PY=/opt/c3d/venv/bin/python` below.
2. The checks take their pictures inside Godot 4.6.3 at `/opt/c3d/godot` (or `$GODOT`). If it is missing, `python3 scripts/tools/get_godot.py` fetches it and checks its fingerprint. Andreas said yes to that for every thread (24 December 2026), for this checked version only. **Ask Andreas before running any other downloaded program**, another version of Godot included.
3. Copy the benchmark pictures from the project files, `3d-characters/benchmark/pictures/`, when you need them. Pictures and finished models stay in the project files. The repo is public: never commit them.

Ask before using any paid service. Nothing here needs one.

## Make a character

| Step | Do | Read first |
|---|---|---|
| 1. Pictures | Look at every picture. Decide what is known, what is missing and what you will guess. Offer Andreas the prompts for missing pictures, and carry on meanwhile. | `references/pictures.md`, `prompts/pictures.md` |
| 2. Choose the route | New recipe, or an existing body with new clothes, colours and gear? | `references/production.md` |
| 3. Prepare | `$PY scripts/prepare.py drawing.webp pics/front.png`, then `--grid` to read points off it | `references/pictures.md` |
| 4. Recipe | Copy the nearest one in `characters/` and change it part by part | `references/modelling.md`, `references/painting.md` |
| 5. Build small | `$PY scripts/build.py characters/NAME PICS OUT/NAME --quick`, look, fix, repeat | `references/troubleshooting.md` |
| 6. Moves | The shared moves come by themselves, in the set of its setting. Look at them on this body. | `references/moves.md` |
| 7. Build and check | Full build, then `$PY scripts/weapons.py OUT/weapons` (painted ones by name: `cutlass pistol boarding_axe knife`) and `$PY scripts/review.py OUT/NAME --place courtyard.glb --films` | `references/quality.md` |
| 8. Godot | `python3 scripts/godot_check.py OUT/NAME/NAME.glb` | `references/technical.md` |
| 9. Show | Picture and model side by side, the line-up with earlier models, the moves, the numbers, what you guessed, time used | `references/quality.md` |

Which recipe to copy: **human** (one drawing, face visible), **dwarf** (one drawing, beard, other proportions), **mallard** (front and back pictures, round head, bill, feathers), **wolfkin** (front and back pictures, muzzle, ears, mane, tail, long coat). `references/example-dwarf.md` follows one character from drawing to Godot.

**Two ways of building, and the setting decides:** painted surfaces and real light, as in the pirate game, are built the high-detail way in `references/painted.md`; read it first and copy the **captain**. Drawn folds and cel shading, as in Dragonbane, are built as in `references/modelling.md` and `references/painting.md`.

## How to work

- **Look, don't assume.** A script that ends without an error has proved nothing about the picture. After every build open the sheets and compare them with the drawing. Name three things that are wrong before you call anything right.
- **Zoom out as well.** Players see fighters from 14 to 27 metres. Fix what shows there first: outline, big colour shapes, readable pose. Then faces, hair and hands.
- **Compare every model with the ones made before it** (Andreas's rule). After each version that changes how the model looks, run `$PY scripts/lineup.py OUT.jpg "1.0=old.glb" "1.1=new.glb" "dwarf=dwarf.glb" ... --picture drawing.png`: the drawing, every earlier version of this character and the other finished characters, in the same pose, camera, light and size, in colour and in plain grey. Say what got better, what got worse and which version is best so far. If the new one loses, go back to the best one.
- **Find the cause.** A spike on a boot turned out to be a fault in the shared cloth tool and had bent every trouser leg. Fix the tool, not the spot.
- **Quick builds while shaping, full builds to judge.** Quick skips fine texture and corner shading.
- **Build characters side by side** when a shared tool changed: two to four at a time on four cores.
- **Write down guesses.** Whatever the pictures don't show goes in the recipe's opening comment and in the message to Andreas.
- After approval, record a fault Andreas accepts, or a requested change that breaks a check, in the recipe's `ACCEPT`, with the reason.

## What stays the same, and what a setting decides

| Always | Set per setting in `config/styles/NAME.json` |
|---|---|
| Colour textures hold material colours, never light | Where light turns to shadow, how many steps, shadow tint |
| One skeleton, one move library, sockets for gear | Outline or none, how much colour is left (`fade`) |
| Limits in `config/budgets.json` | Size of heads and hands, size of hair clumps |
| The checks in `scripts/review.py` | Metal, leather and wood colours of weapons, words for picture prompts |
| | Which moves: lively or grounded (`moves`) |
| | In the recipe: its setting (`STYLE`), how large head and hands are (`big`) |

A new setting starts from `config/styles/_template.json`. Try it on a finished model first (`review.py --style`): the look can change completely without touching the model.

## Continuous improvement

This skill should get better with every character. After every substantial task:

1. **Look back.** What worked, what failed more than once, what took longest, what did you do by hand that a script could do?
2. **Sort it.** Good for every character: the shared tools or this guide. Good for one setting: its style file. Good for one character: its recipe. Most fixes belong to the last.
3. **Use what Andreas said.** Turn those remarks and that taste into a proposal, in the original words.
4. **When a method keeps falling short, look for another one** instead of tuning it again. Search the web, try it on one benchmark character, compare.
5. **Test the change:** `$PY benchmarks/run.py OUT --before <approved models>` builds all benchmark characters and shows which numbers got better or worse: looks, speed, size and build time. Then compare every sheet by eye with the approved ones.
6. **Take things out.** Remove steps, options and advice that no longer help. Keep this file under 200 lines and move detail to `references/`.
7. **Propose, then wait.** Show Andreas what you want to change permanently, why, and before and after pictures. Only after a yes: merge it, add it to `CHANGELOG.md`, raise the version, save the new models in the project files and run the benchmark with `--accept VERSION`.
8. **Keep the way back open.** One pull request per version, so one revert undoes it. Never overwrite the approved models of an earlier version.

A fix that makes a tool do what this guide already promises is a bug fix and needs no approval. A new look, limit, method or step does.

## Files

- `scripts/` commands: `setup.sh`, `prepare.py`, `build.py`, `weapons.py`, `review.py`, `lineup.py`, `compare.py`, `look.py`, `godot_check.py`, `fight_film.py`, `act_film.py`, `cuts.py`, `rebake.py`; `scripts/c3d/` the shared tools; `scripts/tools/` rarely needed
- `characters/` recipes · `config/` limits and styles · `godot/` shader, import script, photo studio, and `actor.gd` with `pose.gd`, which play the moves in the game · `assets/people.npz` base bodies (MakeHuman, CC0)
- `references/` guides · `prompts/` picture prompts · `benchmarks/` the test set and its numbers · `evals/` tasks to try the skill on
- `CHANGELOG.md` versions, and what each one changed
