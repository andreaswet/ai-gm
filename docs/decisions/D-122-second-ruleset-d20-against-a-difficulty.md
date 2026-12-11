# D-122 · A second ruleset: d20 plus an ability against a difficulty

**Date:** 2026-12-11

**Amends:** nothing. Follows D-001 (rules-agnostic engine) and D-024 (general mechanics in the repo, rules data off GitHub).

**Decision:**
- **What.** Andreas wants a second solo game, Pirate Borg, run by the same engine (2026-12-11). It gets its own ruleset, `src/aigm/rulesets/d20_dr/`, written in our own words. The d20 ruleset is not reused: that game rolls under a skill, this one has no skills and rolls d20 plus an ability modifier, equal to or over a difficulty rating (DR). No product name appears in code, tests or prompts.
- **The mechanics in code.** Five ability modifiers; tests against a DR; HP; the 0-HP roll and death below 0; rests; reaction and morale rolls; fights where only players roll (attack and defend); natural 20 and natural 1; armor as a die subtracted from damage, dropping a tier on crits and fumbles; guns that reload, run out of shot and ignore armor; a luck pool spent after a roll; levelling up by rolls at moments the GM names; classes with features; relics, rituals and their mishaps; daily prayers and spells; ships (D-123). Code implements a fixed set of effect kinds; pack rows pick an effect kind and give its numbers, as D-097 does for journey mishaps.
- **The book's words in the pack.** Andreas wants the book followed word for word (2026-12-11). The private rules pack holds the book's own text for every rule, class, feature, table row, relic, ritual, prayer, spell, mishap, foe and ship, beside the numbers code needs. The game shows that text to the player and gives it to the narrator. GitHub holds no book text (golden rule 5).
- **Pack format.** `rules.toml` with a top-level `ruleset = "d20_dr"`. Each ruleset refuses a pack made for another, so an uploaded pack (D-121's upload) is matched to the right ruleset. A made-up sample pack for tests lives in `playtests/rules/d20_dr-sample/`; the contract test loads each ruleset with its own sample.
- **Open answers, changeable by Andreas** (he did not answer them; these are the defaults):
  - Death follows the book exactly. The luck pool is the only safety net. No softer solo rule.
  - Levelling up: the AI as GM may name a milestone from the pack's list (the book's: taking a prize, raiding a port, dividing the plunder, burying treasure, exploring a temple), with a reason. Code checks it is on the list and applies the rolls.
  - The two optional classes come after the six main ones, in the same build.
  - The book's plot generators (jobs, rumors, pirate and island generators, treasure maps, derelicts) are GM aids, not rules, and are left out as in D-072. Tables that are rules (the 0-HP roll, mishaps, reactions, sea events, weather) are in.
- **Setting and adventure.** The Dark Caribbean is a private setting pack like any other. The book's adventure, The Curse of Skeleton Point, is an adventure, not a setting (Andreas, 2026-12-11); the engine has no adventures yet, so that gets its own decision later.
- **Build order.** Decision files; ruleset core (tests, HP, the 0-HP roll, rests, reaction, morale); fights; character creation; ships (D-123); relics, rituals, prayers, spells and levelling up; the private pack; then adventures. Each step is an issue and a PR.

**Why:** A second game proves the engine is rules-agnostic (D-001). The mechanics differ too much from the d20 ruleset to share its code; a separate package keeps both small and keeps golden rule 2 (core knows neither). Keeping the wording in the pack lets the game follow the book exactly without putting published text on GitHub. This rules out a combined "d20" ruleset with switches for roll-under and roll-over.

**Status:** accepted
