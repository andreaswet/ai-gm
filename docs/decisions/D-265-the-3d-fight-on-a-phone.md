# D-265 · The 3D fight and its speed test open on a phone

**Date:** 2026-12-24

**Builds on:** D-234 (design for desktop first). **Changes** D-259, where a phone got the flat board only.

**Decision:**
- **Any browser with WebGL 2 may open the 3D fight,** whatever its size. A browser without it is still sent to the flat board, and the Play page still shows the flat board first.
- **A tap points and a second tap on the same thing acts.** A finger can't point without touching, so the first tap shows what a mouse would show, on a line above the bar where the hand doesn't hide it. One finger moves the board, two turn and zoom. This goes by what was used last, a finger or a mouse, not by the size of the window.
- **Below the desktop's width the panels stack,** with the board between them. On a phone on its side they stand left and right of it. The turn order and the GM's telling start shut.
- **This layout is for trying a fight on a phone.** The desktop stays the target (D-234): nothing on the desktop page is bent for it.
- **"Packs and storage" links to the speed test,** so there is no address to type.

**Why:** Andreas wanted to test on a phone, and there was no way in. Letting the first tap act would send a walk or a blow for every slip of a finger, with no chance to see the odds first. A phone's speed says little about a computer's, so D-236's gate still needs the test on the computer (issue #964).

**Status:** accepted; amended by D-393 (not a browser project anymore)
