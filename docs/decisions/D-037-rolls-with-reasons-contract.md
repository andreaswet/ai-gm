# D-037 · Rolls with reasons: intent failures and roll-slip rows

**Date:** 2026-12-07

**Amends:** D-027 (which ruleset errors count as intent failures).

**Decision:**
- **What the intent step may choose comes from the ruleset's `action_schema()`.** For the d20 ruleset a test takes a `skill`, `boons` and `banes` as lists of short reasons, one `helper` and an `opponent` (`id`, `skill`, `open`), each described in the schema. The intent prompt (v5) stays rules-agnostic: it tells the model to fill each parameter as its schema description says and to write reasons in plain words, never numbers. Simple d6 keeps the odds words.
- **`IntentError`** (in `aigm.ruleset`) is raised by a ruleset when the action chooses something it doesn't offer: an unknown skill, reasons that aren't a list of texts, or a helper or opponent who isn't a character present in the scene. The pipeline counts it as an intent failure, like an unknown target ID (D-010, D-027). Other resolve errors stay "the rules couldn't resolve that action".
- **Roll-slip rows.** A ruleset may put `details["slip"]`, a list of `[label, text]` pairs, in a test's resolution. The roll slip shows them under the test, in order, after escaping. The engine doesn't know what the rows mean. The d20 ruleset sends each boon and bane with its reason, the roll against its target, and both sides of an opposed roll.
- **The chance an NPC has in a skill its sheet doesn't list** comes from the rules pack (`npc_skill`), not from code. An NPC with the skill's attribute on its sheet uses the base chance instead, like a player character.

**Why:** D-035 makes the intent AI choose a roll's parts with reasons and shows every reason to the player. Putting the guidance in the schema keeps the core prompt free of one game's words (golden rule 2), and a generic slip keeps the web page rules-agnostic. An unknown skill or an absent helper is the model's mistake, not a rules bug, so the player should see "try rephrasing" rather than a rules error. This rules out per-ruleset prompt files and roll-slip code that knows about boons and banes.

**Status:** proposed
