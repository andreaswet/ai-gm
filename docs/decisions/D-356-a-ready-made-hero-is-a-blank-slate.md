# D-356 · The pirate game's ready-made hero is a blank slate

**Date:** 2026-12-25

**Builds on:** D-055 (character creation, with ready-made characters for d20), D-122 (Pirate Borg's creation), D-201 (details the player added), D-354 (no suggested actions). For issue #1149.

**Decision:**
- **One hero, mostly open.** Andreas turned down three heroes with a finished past: "I'm thinking that they're mostly a blank slate for the player. Standard video game protagonist material. Maybe they're young, witty, and feisty." The look, the class, the gear and an attitude are given. The name, the past and what they believe in are the player's.
- **A woman and a man are the same hero.** Same numbers and gear, two looks.
- **The GM never speaks for the hero.** It knows that they are quick with words and slow to back down, so that others can react to it. The jokes are the player's own: the game offers no lines to pick (D-354).
- **A question instead of a backstory.** The hero wakes after a shipwreck with something in their pocket that isn't theirs. What it means is found out, or decided, in play.
- **How packs do it:** `[creation.ready."<title>"]` in a `d20_dr` pack. What a pack leaves out stays open, and nothing forces the player to fill it in, except a name. Everything else is checked when the pack loads. What is true of the hero from the start is kept where the player's own details are (`player_facts`), so the GM reads it and the sheet shows it.
- **The hero itself is in the private pack,** as names and stories of a setting always are (golden rule 5).

**Why:** a finished tragedy leaves the player little to decide. This rules out giving this hero a fixed past later, and a GM that writes the hero's lines.

**Status:** accepted
