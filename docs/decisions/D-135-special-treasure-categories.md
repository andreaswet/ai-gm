# D-135 · Any item can be special treasure, within six categories

**Date:** 2026-12-15

**Amends:** D-134 (the short list of qualities a special find may have). Agreed with Andreas on 2026-12-15 ("any weapon, any anything"; "I don't want to railroad things in the game but there must be guardrails for the AI to work within"), issue #569.

**Decision:** Any item that makes sense in the setting can be special: any weapon (bows and shields too), any armor, any worn or carried item. A special treasure card in a pack names the item and its category. Code allows only that category's effects, and the AI names the item within them (D-134).
- **Weapon:** any weapon the ruleset knows. Mastercrafted, holds one spell, or a small bonus (+1 damage).
- **Armor:** any armor, helmet or shield. Mastercrafted, holds one spell, or a small bonus (+1 armor).
- **Worn item:** a ring, amulet, cloak, boots, belt and the like. Stores willpower for spells, holds one spell, or a boon to one skill.
- **Carried item:** a staff, wand, tool, instrument, book, scroll and the like. Holds one spell, or a boon to one skill. A scroll is used up after one use.
- **Potion:** heals, cures poison or a condition, or works like one spell once.
- **Clue:** a map, key or letter that leads to a place in the adventure. It has no rules effect; code links it to the place it points to.

**Guardrails, not a script.** A card may name only a category ("a special weapon"). Then the AI picks an item that fits the setting and the scene, and one effect from that category's list. Code checks the item is one the ruleset knows, the effect is on the list, and there is one effect per item, and refuses anything else.

A spell held by an item must be one the ruleset knows, and is used by its magic item rules (identified by a roll, costs willpower unless the item stores it). A pack can't add a category or effect code doesn't know.

**Why:** The core box's treasure cards have no magic items, so a fantasy game felt thin. Categories with fixed effects let the pack add magic loot without writing every item by hand, while effects stay in code (golden rules 1 and 7). Rules out: free-form magic effects written by the AI.
**Status:** accepted
