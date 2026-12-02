# D-027 · Rolls: the AI judges the odds, the ruleset sets the numbers

**Date:** 2026-12-02

**Decision:**
- **When to roll:** when the player attempts something risky or uncertain whose outcome matters, the intent model picks the ruleset's test action and the ability or skill. Ordinary actions (walking, looking, talking with nothing at stake) stay freeform, with no roll.
- **Odds in words:** the intent model may add `odds`: `easier`, `normal` or `harder`, judged from the scene. If it gives none, the odds are `normal`. It never picks numbers.
- **The ruleset turns the words into mechanics.** Simple d6 gives one extra die for `easier` and one die fewer for `harder` (never below one die), and needs 1 success. Dragonbane will use a boon and a bane. Every ruleset with tests accepts the same three words, and how it applies them stays in the ruleset (golden rules 1 and 2).
- **NPCs without stats** are treated as having the ruleset's default stats. The first damage stores their `hp` through a normal validated delta. Where a ruleset needs a display name, it uses the proper name, then the label (D-025), then the ID.
- **Amends D-010:** a target ID that doesn't exist is still an intent failure, with the message "…naming your target". Any other error while resolving is logged as an error with its real cause. The player then sees "The rules couldn't resolve that action, so it was narrated without dice."

**Why:** In live play on 2026-12-02, every attack on a story-created NPC crashed inside Simple d6 (missing `name`, then missing `hp`), and the player was wrongly told to rephrase. Risky actions were never rolled, because a test needed a difficulty number and the intent prompt forbids inventing numbers. Both block Milestone 1, point 4. At a real table, the GM judges how hard something is and the dice decide. D-003 still applies: the AI judges the odds, and the dice and code decide the outcome. This rules out the model choosing raw difficulty numbers or modifiers.

**Status:** proposed
