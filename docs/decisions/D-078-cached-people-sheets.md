# D-078 · People sheets go to the narrator in their own cached block

**Date:** 2026-12-09

**Supersedes:** the part of D-070 that lists a person's sheet under them in People here, for narrator v12 and later. The rest of D-070 stands. Mind lines, what each person knows and the secrets they hold stay under each person, and nobody gets anyone else's hidden fields.

**Decision:** Narrator v12 opens its user text with "People's sheets", the sheet of each named person present, by ID. A `=== cache ===` line follows it, and the per-turn sections come after. The Anthropic adapter caches everything above the mark with the 5-minute cache, after the system prompt's 1-hour cache. The block changes every few turns (19 times in tonight's 60-turn evening scenario), and a 5-minute write costs 1.25x input against 2x for an hour. The 1-hour cache only pays off if pauses over 5 minutes come more often than about one per three block changes. A sheet is sent without its secret (still listed under whoever holds it), without who knows the secret, and without its public fields (looks, public life, voice, fighting, temperament), which the person's description already gives. Andreas asked for any field that adds nothing to play to be cut. Only these duplicates and bookkeeping qualified. Narrator v8 and the intent call still get the sheet under each person.

**Why:** Sheets change only when people come or go. Once cached they cost about 5% of their full price, which saves roughly 0.3 cents on turns with people present. Andreas chose this on 2026-12-09, with one paid play-test to compare v12 against v8.

**Status:** accepted
