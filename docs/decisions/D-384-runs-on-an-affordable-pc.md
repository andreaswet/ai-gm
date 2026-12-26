# D-384 · The pirate game runs well on an affordable PC

**Date:** 2026-12-25

**Amends:** D-322 ("The picture comes before speed") and D-236's gate (its test computer), for the pirate game. **Builds on:** D-234, D-323 and D-325.

**Decision:** Andreas, 25 December 2026: "I'd like to be able to run this game on an affordable PC." Asked what that means, Andreas gave a price: 10,000 to 15,000 kronor (read as Swedish). This holds for everything we build from now on.
- **The target PC is what the lower end of that buys today:** a graphics card like the RTX 3050 with 6 GB of its own memory, a six-core processor like the Ryzen 5 5500, 16 GB of memory and an SSD. On 25 December 2026 a new one costs about 10,500 kronor in Swedish shops.
- **The goal there** is 60 frames a second at 1920 × 1080 in a full fight of 20 figures in a finished place, and never under 30.
- **The upper end shows more.** From about 14,000 kronor there are PCs with an RTX 5050 or RTX 5060 and 8 GB. The RTX 5050 scores about half as much again as the target's card in one collection of tests. That room goes to finer shadows, mirrors and detail (#1082), never to something the player needs to know.
- **At most 3 GB of graphics memory** for the 3D view on the target, as Godot counts it. The rest is for Windows, the browser and larger places. This is an estimate until it has been tried.
- **The parts are the target, not the price.** PC prices are expected to rise in 2027. If the budget no longer buys these parts, the target is looked at again.
- **The approved look stays the goal.** Speed is first won where the player can't see it: packed pictures, smaller shadow maps, fewer triangles far away, cheaper mirrors. If that isn't enough, Andreas sees the choice in pictures before anything looks plainer.
- **A place or a character isn't finished until its cost is written down:** triangles, draws and graphics memory in a fight. Once there is a way to measure on a PC like the target (#1104), its speed there is written down too.
- **No AI model runs on the player's PC.** Those calls stay online.

**What we know** (25 December 2026, Godot 4.6.3, desktop renderer, 1920 × 1080, on a machine without a graphics card):

| Scene | Triangles in a frame | Draws | Graphics memory |
| --- | --- | --- | --- |
| The approved harbour with a fight of 6 | 9.4 million | 200 | 2,166 MB |
| The same with packed pictures and a 4096 shadow map | 9.4 million | 200 | 953 MB |
| The same, also without the sea's mirror | 4.7 million | 101 | 922 MB |
| The test fight of 20 plain figures (#1213) | 0.15 million | 117 | not measured |

The full captain has 463,000 triangles and pictures of about 870 MB unpacked or 220 MB packed (worked out from their sizes). His light copy has 89,000 triangles, and 67 MB or 16 MB. So memory isn't the obstacle, as long as pictures are packed and the full version is kept for close views.

**Not known:** the real speed. No scene of ours has been timed on a graphics card in a PC, so nobody can say yet that the harbour reaches 60 frames a second on the target. The sea's mirror, half of all triangles, is the first thing to make cheaper.

**Not decided here:** whether the 3D view stays in the browser or becomes a desktop app only.

**Why:** the art was allowed to cost whatever it cost, with speed to be tuned later, and no decision named a computer. Andreas also dropped a move to Unreal Engine 5, which would have needed a far more expensive PC. A named PC gives every place and character something to be checked against. This rules out graphics that need a strong card, a move to an engine that does, and leaving speed until the end. The harbour itself isn't changed (D-325). What is learned goes into the places after it.

**Status:** accepted; amended by D-385 (no visible loss without Andreas's yes); amended by D-393 (not a browser project anymore)
