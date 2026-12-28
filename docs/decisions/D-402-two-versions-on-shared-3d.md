# D-402 · A browser version and a desktop app on the same 3D

**Date:** 2026-12-28

**Supersedes in part:** D-012, for the new screens: pages made by the server, no front-end tools (no Node, no build step, no framework), and a single player with one password. Today's pages keep working D-012's way until they are replaced. The rest of D-012 stands.

**Decision:** Andreas asked for "a purpose-built browser version of the game, and a desktop app, built side-by-side", read the plan and chose to share the 3D between them.
- **Shared once:** the platform and its games on the server, the 3D table (map, sea, ships, battles, dice, models) and the parts screens are put together from.
- **Made twice:** the screens. The browser version is the quickest way in and also serves phones. The desktop app fills the screen, has windows of its own and shows the finest art. Both can do everything the rules need, and both have a 3D table and a plain layout.
- **One player or a group** can play, from either version.
- **A feature isn't finished until it works in both.**
- **The server decides, the screens show.** Rules, saves, AI keys and dice stay on the server. It hands out data and words, never HTML, to the new screens. Each game brings its own look in a folder of its own.
- **Technology:** three.js for the 3D, web technology for text and buttons, Electron for the app. Which of three.js's two drawing programs we use is settled by the speed test.
- **A later move of the desktop app to Godot stays possible** (Andreas asked on 28 December). Models, textures, map data, rules, saves and the AI would carry over; the app's screens, water, light, cameras, dice and battle controls would be rebuilt, and new visuals made twice from then on. To keep such a move small, master artwork is kept as Blender files and ordinary glTF, which Godot imports, with packed copies made from it, and no rule or game state lives in the 3D code.
- **Players throw their own dice.** The number is drawn by `aigm.dice.Dice` when the player throws. Foes' rolls are made by rules code. How a turn waits for a throw gets its own decision, because it changes D-038 and D-155; until then those two stand.
- **Order:** speed test, then the foundation (data for screens, a login each, live changes, turns that wait, backups), then the screens. Pirate Borg first. Today's pages and `docs/ui-guide.md` stay in force until new screens replace them and Andreas agrees.

**Why:** Models, water, dice and battles are made once and the versions stay in step. A separate engine for the app (Godot) has more ready-made light effects on a desktop, but every scene and screen would be built and fixed twice, and its browser export has only the simpler renderer. This replaces the choice of Godot for the whole game on 26 December, made when the browser version was going away; its open issues (#1261, #1264) and PR #1270 are not to be picked up. If the speed test fails, this choice is reopened before anything depends on it. The new tools are the least that a 3D app needs (golden rule 8). This rules out rules or dice in either front end, an app that plays without the server, and features that only one version gets.

**Status:** accepted
