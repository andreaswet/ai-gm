# D-393 · Not a browser project anymore

**Date:** 2026-12-26

**Decision:** Andreas, 26 December 2026: "This is not a browser project anymore."
- **The game becomes a program on the player's computer.** This is how the sentence is read: the other choice on the table was always a desktop app (D-236, D-323, D-384).
- **Godot's desktop renderer, Forward+, is the one to build for.** New shaders, places and people are made for it and judged in it. No new work is done to make something look right in a browser, and no idea is dropped because a browser can't draw it.
- **What runs today keeps running until the move is planned.** Andreas plays in the browser now and hasn't said what should happen to it. So the web build, its tests and the pages stay, get bug fixes, and must not break. Something new may look plainer there, or be missing there; the PR then says so.

**What this changes in older decisions:**
- D-323: "Both a browser and a desktop version" no longer holds, and the quality level "Web" goes. The phases and the one shared light stay.
- D-322: "Made for the browser first" no longer holds.
- D-384: the 3D view leaves the browser, which it had left open. Its target PC stays.
- D-236: Andreas no longer has to compare the browser with a desktop app and pick.
- D-348: a light copy of a character is no longer owed to the browser. Copies for seeing people from far away are still needed (D-384).
- D-362: light worked out beforehand stays, because it costs next to nothing while playing. That a browser can't do more is no longer a reason to rule out live light.
- D-012, D-213, D-234, D-259 and D-265 describe the web version. They hold for it as long as it runs. "Desktop browser" in them now means a stopgap, not the aim.

**Not decided here:**
- which systems it runs on (Windows, Mac), and when the browser version is switched off;
- whether the words and buttons, web pages today (D-259), are drawn again in Godot or shown in the program's own window;
- whether the rules and the saved games live on the player's computer or stay on the server. The calls to the AI stay online either way (D-384);
- how Andreas tries the game away from a computer.

**Why:** Until now everything in 3D had to work in two renderers, and the weaker one set the limits: hair needed a second method, soft edges and contact shadows were missing, and lamps had to be simplified. This rules out browser variants of new shaders, holding the art back for WebGL, and removing the web version before there is something to play instead.

**Status:** accepted; D-394 settles the words and buttons, and Windows first
