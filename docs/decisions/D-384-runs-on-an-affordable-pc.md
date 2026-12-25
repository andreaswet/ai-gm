# D-384 · The pirate game runs well on an affordable PC

**Date:** 2026-12-25

**Amends:** D-322 ("The picture comes before speed") and D-236's gate (its test computer), for the pirate game. **Builds on:** D-234, D-323 and D-325.

**Decision:** Andreas, 25 December 2026: "I'd like to be able to run this game on an affordable PC." This holds for everything we build from now on.
- **The target PC** is a new budget gaming PC: a graphics card of the RTX 5050 class with 8 GB of its own memory (an older RTX 3060 is about as fast), a six-core processor such as the Ryzen 5 5500, 16 GB of memory and an SSD. In December 2026 such PCs cost about 900 to 1,050 euros in German shops. Prices are expected to rise in 2027, so the parts are the target, not the price.
- **The goal there** is 60 frames a second at 1920 × 1080 in a full fight of 20 figures in a finished place, and never under 30.
- **At most 4 GB of graphics memory** for the 3D view, as Godot counts it. The rest is for Windows, the browser and larger places. This is an estimate until it has been tried.
- **The approved look stays the goal.** Speed is first won where the player can't see it: packed pictures, smaller shadow maps, fewer triangles far away, cheaper mirrors. If that isn't enough, Andreas sees the choice in pictures before anything looks plainer.
- **A stronger PC may show more** (#1082), but never something the player needs to know, and nothing may require it.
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

**Not known:** the real speed. No scene of ours has been timed on a graphics card in a PC, so nobody can say yet that the harbour reaches 60 frames a second on the target.

**Not decided here:** whether the 3D view stays in the browser or becomes a desktop app only.

**Why:** the art was allowed to cost whatever it cost, with speed to be tuned later, and no decision named a computer. Andreas also dropped a move to Unreal Engine 5, which would have needed a far more expensive PC. A named PC gives every place and character something to be checked against. This rules out graphics that need a strong card, a move to an engine that does, and leaving speed until the end. The harbour itself isn't changed (D-325). What is learned goes into the places after it.

**Status:** accepted
