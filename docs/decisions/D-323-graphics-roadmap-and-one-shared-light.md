# D-323 · The graphics get better in phases, for desktop and browser, under one shared light

**Date:** 2026-12-24

**Builds on:** D-322 (the look and "the picture comes before speed"), D-236 and D-259 (the 3D view only draws).

**Amends:** D-236 and D-322, where the choice between a browser and a desktop game was still open. D-262, whose rule against several big jobs at once gives way to the benchmark scene below.

**Decision:**
- **Both a browser and a desktop version.** Andreas, 24 December 2026: "The game targets both web and desktop", with "premium desktop visual quality while maintaining a functional browser version". The desktop one runs on Godot's Forward+ renderer and may look better. The browser one runs on Compatibility, and shows the same scene, colours and information.
- **The work goes in phases,** each with its own pull request, a way back, and pictures before and after from the same camera:
  1. light, shadows, colour and environment;
  2. finer shapes;
  3. darker corners and contact shadows, which are worked out from the finished shapes;
  4. the sea;
  5. the beach;
  6. materials;
  7. wind;
  8. the 3D characters in the scene;
  9. nights, lanterns, mist and the supernatural;
  10. quality levels: Ultra, High, Standard and Web.
- **One harbour scene is the benchmark.** After phase 1, one corner of the harbour gets everything on the list, and Andreas judges it. Only then does the rest of the game follow.
- **One light for everything.** `fight3d/light/light.gdshaderinc` works out all light on a surface: sun, shade, sky, shine, haze and grading, in the sun's own pass. Every shader of the 3D view includes it, the characters' too. The numbers are shared shader parameters, set from one file for each time of day (`day.tres`, `dusk.tres`, `night.tres`).
- **Godot's own ambient light, fog and tone mapping stay off** in the 3D view, and no second light with shadows is added beside the sun.
- **Colours are turned into real light by `from_paint` and `from_corner`,** never used as they come.
- **The old look stays until the phases are done.** `/fight3d/test?light=before` shows it, and `dusk` and `night` show the others. Real fights are drawn in daylight until the game's own hour is passed on (#1064).

**Why:** Andreas asked for a premium, hand-painted look, phase by phase. Measuring both renderers with a grey card showed why the view looked flat. The browser's renderer turns each light into screen colours by itself before adding them up, so a grey that should be 0.50 came out as 0.72 beside a sun with shadows, and lamps made it worse. The two renderers also read colours in a mesh or a shader differently, so the same fight was washed out on a desktop. With one sum in the sun's pass, both give the same picture. Shapes come before corner shading because that shading is worked out from the shapes and would have to be made twice. This rules out separate lighting for characters, looks tuned for one renderer only, Godot's screen effects as the only source of a look, and rolling a new style out over the whole game before the benchmark is judged.

**Status:** accepted; amended by D-325 (the harbour is approved, and the rest of the world follows); amended by D-393 (not a browser project anymore)
