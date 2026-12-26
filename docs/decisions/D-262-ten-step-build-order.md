# D-262 · The Pirate Borg game is built in ten steps, one at a time

**Date:** 2026-12-24

**Amends:** the order of work in D-236 (3D fights), when Lookout is built in D-231, and when map regions are built in D-216. What those decisions say about how things work still holds.

**Decision:** Andreas's order. New issues are picked from the step we are on.
1. **Core vision and scope:** the gameplay experience, design pillars and technical constraints.
2. **Core gameplay loop:** sailing, exploration, encounters, combat, looting and returning to port.
3. **Art direction:** one visual identity for everything, from characters to UI icons (#971).
4. **Graphics pipeline:** reusable workflows for modelling, rigging, animation, environments and illustrations.
5. **Vertical slice:** one polished island, one settlement, one ship and a complete playable adventure.
6. **World simulation:** economy, trade, factions, NPC behaviour, weather and maritime traffic.
7. **World expansion:** the Caribbean, its settlements, wilderness and points of interest.
8. **Content production:** characters, equipment, quests, encounters, creatures and supernatural elements.
9. **Polish:** lighting, animations, sound, UI, accessibility and performance.
10. **Playtesting and balancing:** continuous throughout, with a dedicated final phase.

**The slice (step 5)** is the island of the setting pack's existing adventure, with its one town and that adventure from start to finish. Andreas chose it on 2026-12-24 over a slice from Nassau to Havana and one of Nassau alone. Its names stay in the private pack (golden rule 5). Havana waits for step 7.

**What follows from it:**
- **Work started early stays, but is not extended before its step.** That holds for weather, nations and notoriety (step 6), the character skill (step 4) and the Nassau map (step 7).
- **The finished beach and sea view (#919)** waits for step 3. Breakable objects (#904) and more kinds of fight place wait too.
- **The living economy** waits for step 6.
- **Bugs are fixed at any time.** The phone test of the 3D fight (#970) was under way and is finished first.

**Recommendations taken while Andreas decides** (easy to change):
- Selling loot at fixed prices belongs to step 2, because returning to port needs a reward before the economy exists.
- D-236's comparison of browser and desktop app opens step 3, because the lighting differs and the art depends on it.
- The slice gets its own sound, screens and speed work. Step 9 brings the rest up to that level.
- Steps 7 and 8 go together, one region at a time.
- Andreas plays and judges after step 2 and after step 5, before the next step starts.
- Dragonbane keeps working and gets bug fixes, but no new features until the slice is done.

**Not decided here:** the new text of `docs/design/00-vision.md`, which still calls the game text-first and leaves tactical maps out.

**Why:** Andreas said on 2026-12-24 that we were spreading ourselves too thin, and then gave this order. Icons, play screens, characters, maps, fights and the economy were all moving at once, each with its own plan. This rules out several big jobs side by side, art made before the art direction, and new regions or simulation before one place is finished and fun.

**Status:** accepted; some recommendations agreed in D-267; the first stop moved by D-321; amended by D-323 (the graphics roadmap) and D-333 (the first island's rules start early); the order of steps 6 and 7 amended by D-350; the play screen is built now (D-354); step 5 superseded by D-396
