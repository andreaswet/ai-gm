# D-432 · Land fights in 3D have free movement, with cover and high ground

**Date:** 2026-12-29

**Supersedes:** D-430 (squares). What still holds from it is repeated here.

**For:** Pirate Borg. Dragonbane keeps its square boards and rules (D-120).

**Decided by Andreas (29 December 2026):**

- **Free movement, as in Baldur's Gate 3.** People can stop anywhere they have room, and code measures the real distances. There are no squares. Andreas's reason: "Because our cover isn't placed perfectly within the squares."
- **Cover and high ground count.**
- **What helps a choice shows only while a player makes it.** Nothing is drawn on the ground between choices. This is for land fights. The hex grid of a sea fight never disappears completely.
- **Players command their own party only.** They move their heroes and throw their dice. Companions and crew act by themselves, run by code, and follow short orders from the player.
- **Building may start with the rules, on a flat view from above.** Code from the undone week for enemy behaviour and crew may come back and be adapted, as D-398 asks. The 3D part waits.

**Recommendations in the plan** (easy to change):

*Walking and distance*
- **All in feet, from the rules pack.** One round's walk may be split up, until the hero does something else. Hard ground costs double.
- **The way round things is found by code.** People stop on whole feet, so that a fight replays the same from its save. At true size a foot is too small a step to notice.
- **Shapes come from the 3D place.** Every thing in a fight has its outline and height, taken from where it really stands. The rules and the picture use the same ones.
- **A scene of its own.** The map draws towns larger than life (D-405), so a land fight gets a close-up scene of the same spot at true size, as sea fights do (D-403).

*Cover and high ground* (our own rules, since a search of the rulebook's text found none)
- **Both are a step of 2** on the number a player needs, a step the rulebook often uses elsewhere.
- **Cover is against shots and throws only.** It comes from something about 0.75 to 1.2 m high that the straight line of the shot crosses, within 3 feet (about 1 m) of the target. Attacking someone in cover is 2 harder. Defending from cover is 2 easier. A shooter's own cover doesn't hinder them, unless the target stands close behind the same thing. People give no cover, and neither does what the target stands on: someone up on a thing is above the low things around them too.
- **High ground is for close fighting only.** Whoever stands on something at least 0.75 m higher than the other hits and defends 2 easier, and the lower one 2 harder. Sloping ground never counts, since Nassau's shore slopes everywhere.
- **Anything taller than cover** stops walking, blows and shots, like a wall. The only way up is stairs or a ladder, which the first fight doesn't need. Low things can be climbed as hard ground.
- **The same rules hold for every side,** and the screen says why a number changed.

*The rest*
- **What the player sees:** the area they can walk to, the way to the spot they point at with its length, and the number they need.
- **Buttons do the common moves** ("Move closer", "Take cover"), so nobody has to hit an exact spot on a phone.
- **No roll and no free attack** when somebody steps away.
- **Five orders:** attack, hold here, protect me, keep your distance, fall back. An order stands until a new one, costs nothing, and each hero gives at most one a round. Orders and the aims of enemies are the same code. This changes D-146 for these five only: they need no test, and they are followed on the companions' own turn. Any other typed order still follows D-146, including its test for risky ones. A companion who refuses to take part (D-067) still refuses.
- **Code throws for companions and crew,** their defence included, and shows the results (D-412).
- **The AI speaks** at the start, at big moments and at the end.
- **The first fight** is outside the tavern by Nassau's harbour: one hero and two of the crew against three weak pirates, one of them with a pistol.

**Where to find the old code:** `7eb18b3e` has enemy aims and crew who fight along (decisions 296 and 310 there). Its squares (236, 239 and 241) are not to come back. Its 3D view was made in Godot and is not to be reused (D-402).

**Why:** things in a real place stand at any angle and distance, so squares would put cover where it isn't, or leave it out. Free movement was turned down in D-430 because reach is harder to judge by eye. Showing the area, the way and the number needed makes up for that. Cover makes shooting a matter of where you stand, and height does the same for close fighting; keeping them apart means at most one of them changes any number. This rules out squares in the rules, a bonus for shooting from above, a bonus from slopes, and players moving companions and crew step by step.

**Status:** accepted
