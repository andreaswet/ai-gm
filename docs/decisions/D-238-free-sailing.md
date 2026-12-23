# D-238 · Ships sail freely, from exact point to exact point

**Date:** 2026-12-23

**Amends:** D-123 and D-217 (a voyage counted in map hexes, one day an action), D-212 (hidden hexes counted by the rules). Sea fights keep their hex board (D-123). Every other map keeps hexes for land types, rumours and quest sites (D-217).

**Decision:** The first step of Andreas's plan for continuous exploration, on today's flat Map tab.
- **Exact points.** A world map may carry a *chart*: a fine grid of the same map in the private pack, about 1.5 km a cell for the Caribbean. The party's ship has a point on it, in whole decimetres. Whole numbers, so a voyage replays the same on any machine.
- **A chart turns free sailing on.** There is no other switch. A map without a chart keeps the sailing day of D-123, and Dragonbane is untouched.
- **Code plans the way.** The player names a place or any water; code finds the way round land, and round reefs where it can.
- **Voyages run to the next event.** The server works out the whole way up to the first thing that needs the player (arrival, a meeting, a store running out) and the browser plays it back. The browser only says when the player stopped, never what happened; the server works it out again and saves it. Sailing calls no model and costs nothing.
- **A voyage is not a turn.** What was sailed since the latest turn is kept with that turn, and the narrator reads it on the next one. So everything counted in turns (the story so far, the recent turns the narrator sees, questions left open) goes on as if the ship had not stopped ten times. Undo takes back the latest stretch sailed first, then the turn. What is sailed before the first turn is kept the same way as a turn 0 of its own, so a new campaign can go straight to the map.
- **Stopping changes nothing.** A voyage stopped many times ends exactly as one sailed through. So what happens each day (stores, the encounter die) belongs to the calendar day, not to the order given: a day's dice are seeded from the campaign, the ship and the day.
- **The book's speeds.** The rules pack says how long the rules' own travel hex is (`hex` in `[sea]`; 50 miles in Pirate Borg). D-216 made the map's hexes half that size, and the sailing day counted those, so ships went at half the book's pace. Free sailing uses the book's length. Sailing at real historical speeds, about half the book's, was offered and turned down.
- **At sea is no land.** Out of port the ship is inside no region, so the narrator isn't told of the island it left; the map brief says where it is.
- **A meeting goes to the story.** After something is met at sea, the ship sails on only once a turn has been played.
- **A start may give a ship.** The setting pack names it; without one, a new party would have to win a ship in play before it could sail.
- **New campaigns.** As in D-034, a campaign at sea when its pack gains a chart is not converted.

**Why:** Andreas chose this step on 2026-12-23, as the cheapest way to learn whether free sailing is fun before new 3D work or a city. Positions and time in code keep golden rules 1, 4 and 7; seeding by the day stops a player from re-rolling a bad day by stopping early. This rules out: the browser or the AI deciding where a ship is, a fixed tick on the server, and dice drawn in the order the player happens to stop.

**Status:** accepted
