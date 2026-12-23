# Which characters deserve how much work

| Who | Route | Expect |
|---|---|---|
| Player characters, companions | Own recipe, face from the drawing, own hair and clothes | 25 to 60 minutes |
| Important NPCs | Own recipe on the shared base body, face from the drawing, clothes copied from an existing recipe and recoloured | 15 to 30 minutes |
| Enemy types (goblin, skeleton, guard) | One recipe per type. Then variants: other colours, hair, head shape, weapon, height | first one as an NPC, each variant a few minutes |
| Crowd | Two or three finished figures with other colours | a build each |

Times are Claude's own, including looking and fixing. NPC and variant times are estimates: only full characters have been made so far. Replace them when you know better.

## What is always shared

Skeleton, twelve moves, weapons, shader, import script, checks, and the base body with heads and hands. Never make these again for one character. A new weapon or move goes into the shared library.

## What to reuse from other recipes

Copy functions between recipes: the human's cloak, tunic, belt; the dwarf's sash, bracers, quilting, plaits; the wolfkin's long coat, rolled sleeves, tail; the mallard's jerkin and webbed feet. When two recipes hold nearly the same function, move it into `dress.py` or `human.py` with the differences as settings, and rebuild both.

## Benchmark times and costs

Measured on four cores without a graphics card, two characters at a time. No paid service was used.

| | Human | Dwarf | Mallard | Wolfkin |
|---|---|---|---|---|
| Build, seconds | 52 | 66 | 63 | 57 |
| Build and check, seconds | 88 | 97 | 98 | 90 |
| Triangles | 29,986 | 29,989 | 29,978 | 29,974 |
| Bones, moves | 86, 12 | 72, 12 | 59, 12 | 75, 11 |
| File, MB | 5.3 | 5.9 | 5.8 | 5.7 |
| Pictures it was made from | one drawing to the thighs | one drawing to just under the belt | front and back | front and back |
| Guessed | legs, boots, back, side of the head | legs, boots, back | depth of bill and head | depth of muzzle and mane |

Films take about 3 minutes more. The dwarf, never seen before, took about 24 minutes from opening the picture to the first full check, plus later rounds of fixes. All shapes are placed by Claude in the recipe; nothing was corrected by hand in Blender.

Two things save the most time: good pictures (front and back, level camera) and `--quick` builds while shaping.

## When not to make a model

If a figure appears once and is never seen close, a flat standee cut from its portrait does the job, and Andreas likes how they look. Ask which one to make when it isn't clear.
