# Colour, folds and light

## The rule

A painted picture holds two things at once: the colour of a material and the light on it. The game makes its own light, so they are taken apart:

- the **colour texture** holds one flat colour per material, with sharp borders;
- the painter's **shadow shapes** become a tilt of the surface (normal map) and a mark in the surface map, so they darken when the light says so and never disappear completely (`fold_shade`).

If shadows stay in the colour texture, every model looks muddy under real light. That was the biggest fault Andreas saw in the first three.

Surface map: red = open or creased (below 0.52 marks a drawn fold), green = roughness, blue = metal.

## Paints

| Paint | Use |
|---|---|
| `Flat("#a87048")` | one material |
| `FromPictures("layer")` | colour and folds read from front and back pictures |
| `Folds(colour, where, strokes)` | folds you draw yourself, for places no picture shows |
| `ByClump(mass, tones, skin, base)` | one tone per lock, clean borders |
| `Over(base, (mask, paint), ...)` | layers, last on top |

`pics.layer(name, paints, front, back, against, holes, keep, force)` cuts one garment out of the pictures. `against` names the neighbours inside the outline that don't belong to it. `keep` copies painted detail as it is, for eyes and embroidery.

## Trust a picture only where the surface faces the artist

Colour read at the sides of a head is smeared along it. Limit it with the angle: `face.facing(n) - 0.34` for the human, 0.52 for the dwarf seen from below, `n_y > 0.45` for the back of the wolfkin's head. Past the limit, let the locks carry on by tone.

The same goes for thin parts like an eyelid's corner: if it runs out onto a muzzle, it becomes a black bar from the side.

## Drawn folds

- Put them where cloth pulls: from the clasp over the shoulders, from the armpit, from the belt downwards, into the crook of elbow and knee.
- Taper them: wide in the middle or at one end, nearly nothing at the other.
- Few and long beats many and short. Look at the figure at 27 metres.

## The look of a setting

Everything about light sits in `config/styles/NAME.json` and is used by `godot/toon.gdshader`:

| Number | Effect |
|---|---|
| `light_edge`, `shade_edge` | where light ends and deep shadow begins. Higher means more shadow. |
| `half_tone` | brightness of the step between. 0.5 friendly, 0.15 grim |
| `softness` | width of the borders, small for cel shading |
| `crease` | how much corners darken. Keep low: 0.25 for Dragonbane. |
| `shadow_tint` | colour of shadows |
| `fill` | weak second light so that backs aren't one flat tone |
| `rim`, `gloss` | light edge, shine on metal |
| `outline` | ink line in metres, 0 for none |
| `fade` | takes colour out |

A recipe names its setting in `STYLE`. Try a new style on a finished model with `review.py --style` before changing any model. The same dwarf looks like another game in `dark-caribbean.json` with nothing else changed.

The size of head and hands (`big` in the recipe) also belongs to a setting's look: Dragonbane's humans get 1.09, a grim setting stays near 1.0.
