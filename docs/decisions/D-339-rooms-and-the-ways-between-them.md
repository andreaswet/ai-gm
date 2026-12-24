# D-339 · Rooms and the ways between them

**Date:** 2026-12-24

**Builds on:** D-184 (the trail), D-145 and D-183 (hard tasks and their traps), D-335 (walks and encounters). For issue #1089.

**Decision:**
- **A setting place may be a site with rooms.** Its `ways` say which two rooms, or a room and the outside, are joined and by what. The party gets from room to room only along them, and only through rooms it has stood in. Code refuses any other move, also a reported one, and a move to a place in the site that is no room and in none.
- **A hidden or shut way comes `after` a task.** The task is one of the site's own. Until it is done, neither the intent model, the narrator nor the player is told of the way. Seen from its far end it hides nothing, so whoever comes up a secret stair can use it.
- **The intent model and the narrator get the ways on from the party's room.** A room not entered yet is marked, so the narrator shows the door and not what lies beyond. A room no known way leads to is left out of all they are sent: the scene, the places, memory and foes heard nearby. The extractor still sees every place, so it can match names to them.
- **A room entered for the first time may hold someone.** d20_dr rolls one in six, from the nearest encounter table around the room; a table may now belong to a site as well as a region.
- **The Map tab draws the rooms found and the ways between them** while the party is in the site. A way to a room not entered yet is a short dashed line with no name. Nothing about hidden ways or unknown rooms is sent to the page. The map around the site is one link away.
- **d20_dr springs a task's trap:** a normal test of the ability, or the damage, which armor doesn't stop. The dice panel shows the test.

**Why:** a castle described in one paragraph let the story walk from the gate into the vault. Where the party can go is game state, so code keeps it (golden rule 7).

**Not in this decision:** a drawn floor plan, 3D rooms, tides, and rooms invented in play. A place the story adds to such a site has no way to it, so the party can't move there.

**Status:** accepted
