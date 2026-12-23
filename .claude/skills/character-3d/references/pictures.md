# Pictures: what is needed, and what to do without it

## The best set

1. The illustration itself: the authority for the face, the mood and the colours.
2. The whole figure from the front, level camera, arms a little away from the body, empty hands.
3. The same from behind, same pose and size.
4. The same from the side, if the head isn't human or something sticks out in front or behind.

Front and back together remove most of the guessing. The side picture removes the rest: without one, the length of the mallard's bill and the wolfkin's muzzle were guesses.

| You have | What it gives | What you must guess | Route |
|---|---|---|---|
| One drawing, cut off at the waist or thighs | Face, hair, colours, upper clothes | Legs, shoes, back, depth | Shared base body, face fitted to the drawing. See the human and the dwarf. |
| Portrait only | Face, hair, collar | All clothes and the body | Same, with clothes from the setting's usual wardrobe. Offer prompt 1 first. |
| Front and back | Nearly everything | Depth of face, belly, feet | Outlines taken from the pictures. See the mallard and the wolfkin. |
| Front, back and side | Everything | Undersides | Same, with depths read from the side picture |
| Complicated clothes or gear | | How layers lie over each other | List the layers from the skin outward before modelling. One part for each. |

**Don't wait for pictures.** Say in one line what is missing, offer the filled-in prompt from `prompts/pictures.md`, and build with sensible guesses. A better picture later changes a few lines in the recipe.

## Prepare

```
$PY scripts/prepare.py drawing.webp pics/NAME/front.png
$PY scripts/prepare.py --grid pics/NAME/front.png look.jpg --box 500,60,1000,360 --every 20
$PY scripts/prepare.py --colours pics/NAME/front.png --box 500,60,1000,360
```

Pictures are called `front.png`, `back.png`. The folder has the character's name. All views share one scale: `centre` is the picture column where x is 0, `ground` the row where the soles are, `scale` how many picture points make one unit.

## Read the drawing

- **How is the head turned?** The face fit finds it from the traced points. Check it in the comparison sheet: the model is photographed from the angle the artist chose.
- **Trace points on the enlarged grid**, never from the small picture. Twenty points on the face are enough: corners and lids of the eyes, tip and wings of the nose, corners of the mouth, chin, ears. Leave out what hair or beard covers.
- **Trace shapes that carry the likeness as outlines:** eyebrows, dark lash line, nostrils, light under the lip. They are painted on exactly there.
- **Left and right are the character's own.** The character's left eye is on the right side of the picture.
- **Colours:** for each material take the lit colour first, then the colours its shadows and highlights have in the drawing. Only the first one ends up on the model.
