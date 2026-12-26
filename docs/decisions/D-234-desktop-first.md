# D-234 · The game is designed for desktop first

**Date:** 2026-12-23

**Amends:** D-012 (phone browser as the way to play, mobile-first layout), D-132 (every screen check covers phone and desktop alike), and the phone tests and phone versions in D-214, D-216, D-229 and D-230. Where they differ, D-234 wins.

**Decision:**
- **Desktop is the target.** Screens, maps and 3D views are designed for a desktop browser with a mouse and keyboard. 1440 × 900 stays the size the `ui-ux` agent checks.
- **The phone sets no limits.** A phone's screen size, speed, memory or download is no reason to drop, shrink or delay a feature. The guide's phone-only limits go: the story keeping half the screen height, an open panel taking at most 40% of it, and a panel starting folded after each turn.
- **What works on a phone stays for now.** The phone layout and its parts (the folded fight panel of D-163, the portrait row and menus of D-175) are not removed by this decision, and the browser check in CI keeps running at phone size. A screen change gets one quick look at 390 × 844: the page opens, the story can be read, and the main buttons can be reached. New features may be desktop only; the PR then says so.
- **World maps.** A phone test no longer holds up a map: not the sea test in D-216, nor the phone measurement in D-214. Both are done on a desktop browser instead. A lighter phone version (D-229) is optional. D-229's 512 MB texture limit and its swapping of near and far tiles stay until a desktop limit is measured and decided.
- **3D fights.** The phone limits in D-230's gate (30 frames a second on the iPhone, under 15 MB of download) no longer hold up the fight art. The rest of D-230 is unchanged.
- **Kept, because they serve every screen:** 44 px tap targets, text contrast, keyboard use, labels, reduced motion, the button and list limits, player words only, and maps and boards that can be zoomed.

**Not decided here:** what desktop test, if any, replaces D-230's gate, and the tap wording in D-230 and D-231. Those plans are still being worked on and settle it themselves.

**Why:** Andreas said on 2026-12-23 to "mostly disregard the mobile version", because the game's scope has grown considerably since D-012 was made. A 3D world map, 3D fights and the Lookout screen (D-231) need more room and power than a phone gives. Keeping what works costs little; removing it would be work with no gain. This rules out phone-first layouts, and turning down a desktop design because it does not fit a phone.

**Status:** accepted; amended by D-393 (not a browser project anymore)
