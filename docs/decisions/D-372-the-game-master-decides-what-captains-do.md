# D-372 · The game master decides what captains do, and code keeps the facts

**Date:** 2026-12-25

**Amends:** D-364 and D-369 (code decided with seeded dice, and no model call was needed). **Builds on:** D-371, D-273 (people remember deeds), D-277 (the Plot setting).

**Decision:** Andreas on 2026-12-25:
- **"Remove the random rolls that determine captain behaviour and give the AI GM full responsibility for simulating their actions autonomously."** Each acts from personality, ambitions, relationships, circumstances and what they know. "Even a handful of meaningful, unique developments can make the world feel alive."
- **"I'd consider it world-building."** So golden rule 1 stands: it is about what the heroes try. Tests, fights and damage keep the ruleset's dice.
- **"It should feel relevant to the player somehow,"** and "nobody cares that some captain captured a ship" far away. Offstage events are preparation, never news.
- **Look at how RimWorld's narrator works.** We take its sense of timing, not its list of events.

**How we do it** (easy to change):
- Once three of the plot's days have passed, one call gets all captains, what each knows, the open deeds, the heroes' world and how the heroes are doing. It answers with a few developments, or none. A long absence is one call, too.
- Code refuses a development whole when it is impossible: the dead or busy act, somebody acts on what they can't know, or silver and ships come from nowhere.
- At most a third may have nothing to do with the heroes' world. The others leave a sign where the heroes may come, without a name, or send a captain to them in person.
- Anybody who remembers a hero's deed can become a captain, however long ago it was. The dead stay dead.

**Why:** dice and tables gave events that could happen to anybody. This rules out weighted tables for what captains choose, a fixed list of events, news of far-off captains, and one kind of comeback, such as revenge, as a pattern.

**Status:** accepted
