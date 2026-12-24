# D-335 · Day and night, and walking takes time

**Date:** 2026-12-24

**Amends:** D-204 ("a clock without names (d20_dr's hours) shows no marks"), D-128 (when an encounter is rolled) and D-180 (a place's foes are placed once). For issue #1085.

**Decision:**
- **d20_dr's day has six named parts** from dawn on, four hours each: morning, midday, afternoon, evening, night and late night. They show in the words and marks D-204 made. Its hours stay for the rules.
- **A ruleset says which parts are dark** (`ClockUnit.dark`). For d20_dr these are the last three, twelve hours from dusk, the same night its "once a night" powers count. d20 marks its night. Only code and the narrator use this: no sign on the screen beyond the word itself.
- **A map can be to scale.** A setting place with a map says how many miles it shows (`size_miles`). Code then measures a walk between two places on it in a straight line, and the ruleset says how long it takes (`Walks`). d20_dr walks 2 miles an hour, in whole hours, one at least. Moves inside one place, to a place that needs a boat (`by_boat`) and on maps without a scale take what the story says, as before.
- **The walk's time is added by code** when the party arrives. The narrator is told how long the way is and what time it will be, so it can tell of dusk on the road.
- **On such a walk, one in three meets something** from the region's encounter table, if it has one.
- **A place's foes and an encounter row can be for `day` or `night` only.** Such foes leave the scene when their hours are over and come back when they return, unless dead, with the party, or in a fight. On a clock that doesn't tell day from night they are always there.
- **The Map tab says "2 hours on foot"** in a place's panel, and the turn that arrives there says it too. No text names an hour of the clock.

**Why:** an island whose dead walk at night needs a night, and a night that comes by itself needs walks that take time. The time of a trip was the extractor's guess, so it often took none (golden rule 7).

**Not in this decision:** routes along roads, travel by night being slower, and rest. Straight lines are short by a little, and the slow pace makes up for it.

**Status:** accepted
