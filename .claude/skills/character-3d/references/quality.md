# Checking a character

`review.py` writes everything into `OUT/NAME/review/`. Open every sheet. Numbers only find what somebody thought of measuring: one version of the human passed 55 of 55 checks while the sky showed through a gap at the temple.

## Look at

| Sheet | Ask yourself |
|---|---|
| `compare.jpg` | Would Andreas know at once who this is? Expression, proportions, colours. Where is the outline different, and why? |
| `views.jpg` | Does it hold from all eight sides? Flat like a mask from the side? One flat tone from behind? |
| `close.jpg` | Eyes level and looking somewhere. Lids closing. Mouth dark inside. Hair like hair, not leaves or paper. Fingers. Hems and cuffs with thickness. Smears, specks, zigzag borders. |
| `holes.jpg` | Pink means you can look inside. Find the spot in `close.jpg`. |
| `moves.jpg`, `moves.mp4` | Is every pose readable as an outline? Weight on the feet? Spots of another colour on cloth (something pokes through)? Shoulders, elbows, hips not collapsing? Weapon in the hand and not through the body? |
| `fight.jpg` | At 27 metres: who is it, what are they doing, do they stand out from the ground? |
| `turntable.mp4` | Flicker, or a side that falls apart |
| `look.py OUT.jpg MODEL.glb 30:1.45:0.4:5:hit:0.24 fight:27` | Anything the sheets don't show: from below, from behind, in the middle of a move, at sunset |
| `before_after.jpg` | Better in every view, not only in front? |

Then look at two or three enlarged pieces of the raw pictures in `review/raw/`. Faults hide in small sheets.

## Limits (`config/budgets.json`)

| Check | Limit | What it means |
|---|---|---|
| Triangles, bones, materials | 30,000, 100, 1 | |
| Texture, file | 2048, 9 MB | |
| Texture fill | at least 33 % | Less means wasted memory |
| Outline match | at least 0.90 | Shared area with the full-body picture, front and back |
| Colour miss | at most 12 | Average colour distance to the picture. 5 to 9 is normal, since shadows were taken out |
| Face miss | at most 4 | Average miss of the traced points, face height = 160 |
| Holes | at most 0.06 %, open mouth 0.2 % | Share of the figure where its inside shows, worst of 60 views |
| Feet slide | 5 mm, or 15 % of a step when walking, 30 mm when falling | per frame, for feet that stand |
| Into the ground | 6 mm | |
| Through cloth | 8 % | Points that come out from under cloth. Much of it is harmless overlap at the hips. **Below the limit there can still be a visible spot: look.** |
| Torn | 150 mm | How far neighbouring points get pulled apart. Loose sleeves on a raised arm reach 120. |

The painted way and its light copy have other limits for triangles, materials, textures and file size, in the same file (D-348).

A failed check is fixed, or written into the recipe's `ACCEPT` with the reason. Don't loosen a limit to pass one character.

## When is it good?

1. All checks pass or are accepted with a reason.
2. You looked at every sheet and film and can name the weakest spot.
3. That weakest spot doesn't show at 14 metres.
4. An independent critic, who didn't build it and was not told what it should be, finds nothing wrong and nothing weak (D-326). Hand over the model, the pictures and how to draw it, not your own opinion.
5. You compared it with every earlier version of this character and with the other finished characters (`lineup.py`), and it is the best version so far. If it is worse in something that shows, fix that or go back.

## Compare with earlier models

`lineup.py` puts them in one sheet: a column for each model, whole figure and head, in colour and in plain grey. Go through it row by row and write down for each row what is better, what is worse and which model wins:

- **Whole figure:** pose, proportions, weight. Do the characters look like one family, with heads, hands and cloth simplified equally far?
- **Plain grey:** is it still this character without any paint? Are brow, cheekbones, jaw and the big folds really there? A model that only works in colour is painted on.
- **Side and back:** does it hold where no picture helped?

Keep the sheet and the notes of every version, the ones that lost too, so that nobody tries the same thing twice.

## Show Andreas

Two looks before a model joins a pack (D-235): the still model from the front, the side, the back and close up on the face, then the moves. The shared moves come with every build, so both can be shown together. Don't spend time on special moves for a model that isn't approved yet.

Picture beside model, from the front and one other side. The moves film. Then in a few plain lines: what you guessed, the weakest spot, time used, cost. Andreas isn't a programmer: leave out numbers that don't help the decision. One question at most.
