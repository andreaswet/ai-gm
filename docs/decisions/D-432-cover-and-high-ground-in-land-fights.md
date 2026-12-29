# D-432 · Cover and high ground count in land fights

**Date:** 2026-12-29

**For:** Pirate Borg. Dragonbane keeps its own rules.

**Decided by Andreas (29 December 2026):** land fights have cover and high ground. This replaces "no bonus for cover or high ground" in D-430. The rest of D-430 stands: stepping away is free and gives no free attack.

**Recommendations in the plan** (our own rules, since a search of the rulebook's text found none; easy to change):

- **Both are a step of 2** on the number a player needs, a step the rulebook often uses elsewhere.
- **Cover is against shots and throws only.** It comes from something up to chest height on a square that shares a side with the target's (not a corner), crossed by the line of the shot. The square the shooter stands on doesn't count. Attacking someone in cover is 2 harder. Defending from cover is 2 easier. A shooter's own cover never hinders them, and people give no cover.
- **High ground is for close fighting only.** Whoever stands on something at least half a square high (about 0.75 m), such as a table, stairs or a raised deck, hits and defends 2 easier against someone standing lower, who gets 2 harder. Sloping ground never counts, since Nassau's shore slopes everywhere.
- **Height changes nothing for shots.** Low cover works against a shooter who stands higher too.
- **Something too tall to shoot over** closes its squares and stops shots, like a wall.
- **Climbing onto something low is hard ground.** Anything higher needs stairs or a ladder.
- **One pirate in the first fight has a pistol,** so cover can be tried from both sides.
- **The same rules hold for every side,** companions and crew included. The screen says why a number changed.

**Building may start.** Andreas said yes to the whole land combat plan the same day (29 December 2026): start with the rules on the flat board, and bring back the code from the undone week for squares, enemy aims and crew. That is the request D-398 asks for, and it ends the wait in D-430. The 3D part waits. Heights, half walls and lines of sight are in the history at `7eb18b3e` (`src/aigm/core/sight.py` and `board.py` there, decisions 236 and 241).

**Why:** cover makes shooting a matter of where you stand, and height does the same for close fighting. Keeping them apart means at most one of them changes any number. In a rough simulation (one hero and two average sailors against three weak pirates without guns, no squares) a hero who always stands higher is left standing in 92% of fights instead of 88%, and one who always stands lower in 83%. Cover was not simulated. This rules out a bonus for shooting from above, a bonus from slopes and cover in close fighting.

**Status:** accepted
