# D-217 · The game reads the map, and code places the quest sites the AI makes up

**Date:** 2026-12-22

**Amends:** D-030 (travel, routes and distance were left for later), D-097 and D-123 (the GM names a journey's or voyage's length), D-199 (new sites with no position).

**Decision:**
- **Map data, not the picture.** A setting pack may hold map files in one general format: a hex grid, a land type per hex (sea, shallows, reef, coast, forest, hills and the like), named features with the hexes they cover (islands, reefs, channels, bays), and who holds each port or fort. Core knows only the format, never a place name (golden rule 2); the files stay in the private pack (golden rule 5). The AI never looks at the map picture.
- **Several maps in one setting.** A pack may hold more than one map file, each for a region with its own grid and hex size. Inside a map, code works out distances and routes; between maps, it uses links the pack names. Without a link, the AI names the distance, as beyond the map (D-141).
- **Code does the geography.** From the grid, code gives the distance, the compass heading, the shortest route around land and reefs, what the route passes, and the travel time from the ruleset's speeds. The AI gets a few short lines each turn (where the party is, known places within about two days, hazards on the way) and code answers when the player asks about a place or a direction. A journey or voyage to a place on the map takes its length from code, not the AI.
- **Quest sites placed by code.** When the AI makes up a rumour or job, it may propose up to three sites, each with a name, one place type from a fixed list (camp, cove, wreck, cave, ruin, watchtower, shrine, hut, village, cache), a one-line description and a rough area. Code picks the hex with seeded dice (golden rule 3): one whose land fits the type, inside the area, not on another place; otherwise it refuses and the AI tries another area. The site is saved like any place, with its position, and stays for good; later quests may reuse it. The AI may name an unnamed islet, but never adds land.
- **Made when told.** A rumour's sites are made when the rumour is told, so the teller's directions are real and the same if asked twice.
- **Vague rumours and exact leads.** Code keeps which kind each rumour is. A vague rumour names an area the map holds and shows as a soft circle over it, not centred on the spot. An exact lead names one place and shows as a pin. A vague rumour becomes a lead when the extractor reports, quoting the narration, that the party learned the spot, or when the party reaches it.
- **Leads can be wrong.** Code rolls in secret, about one time in six, that a made-up rumour or job is false. A false lead still points to a real place, but what was promised isn't there, has moved, or is a trap. The AI is told in secret and leaves signs a careful party can find.
- **On the map.** A site shows with the generic model for its type where one exists, otherwise as a named marker. Until the Map tab hosts the 3D map (D-214), sites show as dots on the flat map.
- **Caribbean first.** It is built for the Dark Caribbean first, starting with the Bahamas region (D-216). The Misty Vale may follow from the same code.

**Why:** Andreas wants a rumour or quest heard in a port to create places that fit the map and are remembered, and the AI to know island names, features and distances (2026-12-22). Today the AI makes up every voyage's length, and the places it invents never get a position. A model reading a picture can't measure, misses small islands and changes its answer; code over map data can't. Andreas chose the Caribbean first, two kinds of rumour, and generic models for quest places. "Made when told", "stays for good" and the one-in-six false lead are recommendations taken while he decides, and are easy to change. This rules out the AI reading the map picture, AI-chosen positions, and new land made up in play.

**Status:** accepted
