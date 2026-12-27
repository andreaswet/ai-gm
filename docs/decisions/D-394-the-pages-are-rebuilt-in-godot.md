# D-394 · The pages are rebuilt in Godot

**Date:** 2026-12-26

**Builds on:** D-393 (not a browser project anymore), which left this open.

**Decision:** Asked "Start the move to desktop, and rebuild today's web pages in Godot?", Andreas chose "Yes, rebuild the pages in Godot" on 26 December 2026. The card said what that means: "I start with a Windows version of the 3D view, then move one page at a time. The browser version stays until you say otherwise."
- **Every screen is drawn by Godot in the end:** the story, the sheet, the inventory, the map, making a character and the start menu. No web page is shown inside the game's window.
- **One screen at a time.** The play screen comes first, since the rest hangs on it. Today's page is the drawing to follow until a new layout is chosen (D-354).
- **Windows first.** Whether there will be a Mac version is still open.
- **The browser version stays,** and gets bug fixes, until Andreas says it can go.
- **The program only shows and asks.** It gets what it shows from the server as data and sends back what was pressed, as the page does (golden rule 4). The rules, the saved games and the game master stay on the server while the screens move, so campaigns go on and the key to the AI never lies on a player's computer.

**Changes:** D-259's "every word and every button is a web page around the view" holds for the browser version only.

**Not decided here:** when the browser version goes, whether rules and saved games move into the program later, and a Mac version.

**Why:** The other way was a hidden browser inside the game. It is quicker, but adds 100 MB or more and a part made by others, and the pages would lie on top of the world instead of belonging to it. The new play screen isn't chosen yet, so in Godot it is only built once. This rules out new web pages for things that only the desktop game needs, and turning off a page before its screen in Godot can replace it.

**Status:** superseded by D-398
