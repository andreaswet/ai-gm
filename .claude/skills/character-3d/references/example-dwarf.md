# Worked example: the dwarf

The dwarf was the test for this skill: one drawing the tools had never seen, cut off below the belt, seen a little from below, face half hidden in a beard. The finished recipe is `characters/dwarf/recipe.py`.

1. **Look at the picture.** Known: face, hair, beard with two plaits, quilted tunic with gold bands, belt, sash, bracers. Missing: legs, boots, back. Route: shared base body, own recipe, copied from the human.
2. **Prepare.** `prepare.py` cut out the background and enlarged the drawing. Grids for the face, the beard and the belt. `--colours` on hair, tunic and face gave the paints.
3. **Face.** Eighteen points. The mouth corners and the chin are under the beard, so they were left out. The fit missed by 3.7 on average, under the limit of 4. The round nose isn't in the base faces, so a small `shape=` function blows it up.
4. **Body.** `BUILD` shortens legs and arms and thickens everything. `big=1.30` because the drawing has a large head and large hands. All twelve moves worked at once, with `stance=dict(belly=0.06)` to keep the hands clear of the belly.
5. **Hair and beard.** The outline comes from the picture. The plaits are `Mass.braid` with their own bone chains, so they swing.
6. **Clothes, from the skin outward.** Tunic (`skin_cloth`), gold hems, linen cuffs, bracers, skirt of the tunic, sash, belt, buckle, sash ends, trousers, boots.
7. **First small build,** then a look, then the next, until the big shapes were right. What went wrong and where it was solved:

| Seen | Solved in |
|---|---|
| Sleeve tore when the arm went up | shared: `Follow` |
| Dark band under the hair | shared: `under_locks` |
| Spikes at the boot tops | shared: `dress.section` |
| Hair smeared on top, since the drawing shows it from below | recipe: stricter angle, own locks on the crown |
| Pink line at the sleeve in the gap check | shared: `skin_cloth` turns its edges in |

8. **Full build, checks, films.** About 24 minutes from opening the picture to the first full check, then more rounds of fixes along with the other three. Cost: nothing.

Guessed, and told to Andreas: brown trousers, boots with a folded cuff, the plain back of the tunic, the axe.
