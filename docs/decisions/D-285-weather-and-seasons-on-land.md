# D-285 · Code keeps the weather and the season on land

**Date:** 2026-12-24

**Builds on:** D-251 (weather at sea), D-039 (the game clock).

**Decision:**
- Code rolls the weather with seeded dice. It holds for six hours to a day, then moves at most one step between clear, some clouds, overcast, light rain and heavy rain with wind. Rain passes sooner than it comes. The narrator is told in one line, on every turn.
- A setting pack may name its `climate`: warm, temperate or cold. Then the season follows the calendar, 90 days each from a season rolled as the campaign starts, and code adds how warm it is and turns rain to snow when it freezes. A warm land has no named season and no snow.
- Without a climate only the sky is told. Code can't guess it, and snow in the tropics would be worse than no season.
- A party with its own ship on a chart gets the ship's weather, on land too, so the map and the story never differ.
- Nothing is shown on screen, no rule depends on it, and no model call is added.

**Why:** the narrator made the weather up, and it could change from one passage to the next.

**Status:** accepted
