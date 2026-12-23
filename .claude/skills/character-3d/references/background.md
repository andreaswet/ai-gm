# Why it works this way

## What the first three models taught us

The human, the mallard and the wolfkin were first made with three separate piles of scripts. Andreas called them a successful proof of concept, and named what was wrong. Andreas found the human the weakest.

| Fault | Where it came from | What replaced it |
|---|---|---|
| Muddy colours under real light | The painter's shadows were in the colour texture, then lit again, with strong corner shading on top | Flat colours, folds as tilt, light corner shading, cel shader |
| Mane like feathers, hair like leaves | Hundreds of thin separate locks | Thick clumps in rows, fused |
| Human's hair and clothes | Hair modelled by hand without the drawing's outline. Clothes as thin shells with bare edges. Folds painted dark. | Outline from the drawing, cloth measured from the body with turned-in edges |
| Human's face only right from the front | Head shaped by hand, with the drawn face, shadows included, laid on from the front | A fit to traced points over 82 face shapes, real eyes and lids, painted strokes only for brows and lashes |
| Flat bill | Depth guessed from the front | A profile curve, checked from the side |
| Every model a new start | Body, skeleton and moves written per character | Shared body, skeleton, moves, weapons, checks |

What worked and stayed: building from code so that every fault can be fixed at its source, outlines read from front and back pictures, melting simple solids together, and moves described by poses.

## From the trade

- **Guilty Gear Xrd** (Junya Motomura, GDC 2015): hard steps between light and shadow, a map that decides per spot how early it falls into shadow, a separate light per character, normals edited by hand for clean faces, flat colour textures with a tint for shade, detail as real shapes rather than texture, about 40,000 triangles, and animation without physics. Our surface map's red channel and face normals follow the same ideas. https://www.ggxrd.com/Motomura_Junya_GuiltyGearXrd.pdf
- **Stylised hair** (80 Level): block out the big masses and the outline first, then balance the number of strands. Too many look messy, too few like clay. Avoid repetition, wobbly lines and too much symmetry. https://80.lv/articles/guide-sculpting-stylized-hair-in-zbrush/
- **Turn-based fights** (read up on for the move timing): a normal blow lands about 0.4 s after the order, recovery is slower than the strike, and a short freeze sells the hit.

## Decisions this rests on

D-235: Claude builds every setting's fighters in Blender from full-body pictures. D-236: Godot, one client, 1.5 m squares, limits per fight. D-234: desktop first.

## Considered and dropped

- Paid services that turn a picture into a model: Andreas found the cost prohibitive, and faults couldn't be fixed at the source.
- Flat cards or separate strands for hair: the first models showed how that looks.
- Reading the back picture onto the sides of a head: tried, smears.
- Cloth simulated in the game: unnecessary for fixed moves, and it would cost time in every frame.

## Not solved yet

- Frame rate on a real graphics card.
- One drawing hides depth, so noses, bills and muzzles need a side picture to be sure.
- Moves mixed in the game can push cloth through the body for a few frames.
- Finishing moves and shoves between two figures. Refinements for the pirate moves wait in issue 912.
- Heads without an existing base (snouts, beaks) are still shaped one by one in the recipe: the slowest part.
