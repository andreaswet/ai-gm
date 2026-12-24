# D-261 · A boarding is fought across both ships' decks

**Date:** 2026-12-24

**Builds on:** D-236 (boarding lays two deck plans side by side), D-239 (the map format), D-249 (places keep their map), D-255 (what becomes of a captured ship). For issue #920.

**Decision:**
- **One file of deck plans in the setting pack** (`decks` in `setting.toml`), a plan for each ship type, written like any board. Both ships need a plan. Otherwise the fight begins as before.
- **The ruleset says which ships are lashed and how they lie; core lays the map.** The party's bow points left on the map. The other ship lies on the side it lay on at sea, with its bow the same way or the opposite way, whichever is nearer. How it lies is kept in the ship's block when it is boarded.
- **Code lays the planks,** two or three where there is room, where both ships have an open side at about the same height. So nobody can hold the only way over. The water between can't be entered.
- **Hull damage shows as debris** on the ship that took it, more the more hull is lost.
- **Each side starts on its own ship.** A party that is on the other ship already, as in a second fight, starts there.
- **Every made map is checked:** both holds and every deck can be walked to, and the water can't. It is made again if not. One logged roll makes all of it.
- **The dead among the foes are taken off their ship's crew,** each once, whether or not there is a map. Heroes and companions were never part of a crew's number, so their deaths don't change it. The prize panel shows the crew.
- **When the fight ends, the party is on the ship the acting hero stands on.** Code sets it, not the story.
- **The map is kept on the ship that was boarded,** for as long as the same two ships lie the same way. It is not offered for a fight on one of the ships alone.

**Not in this:**
- A fight on a single ship's deck, such as a beast that climbs aboard. The plans could serve for it later.
- Swimming between the ships, and swinging over on a rope. Neither has a rule yet.
- More foes on deck than the GM names. The crew's number is told to the GM when the ship is boarded, and code doesn't turn it into fighters. (The party's own crew does join, D-296.)

**Why:** Boarding is what pirates do, and until now it had no map. This rules out one ready board for each pair of ships, deck plans drawn by a model, and the narrator keeping count of a crew.

**Status:** accepted
