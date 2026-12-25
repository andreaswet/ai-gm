# D-360 · A fight remembers what class skills need to know

**Date:** 2026-12-25

**Builds on:** D-122 (Pirate Borg's features: code reads the numbers a pack gives, and the words are the pack's), D-254 (the chance shown is the roll made), D-357 (surprise). For issue #1159.

**Decision:**
- **About half of the class skills were only words.** The rules pack can now give each of them numbers, and code applies them. `features.py` lists what a pack can say. The skills already on a character's sheet work at once, because the numbers are read from the pack and not from the sheet.
- **The fight itself keeps the memory** (`bouts.py`): whom each has shot at, whom each has brought down, and who was struck at this round. It ends with the fight, and undo and a turn played again need nothing extra.
- **A gun is loaded one by one.** Someone who fires several in a turn draws the next loaded one from the pack, and "Reload another" loads the others while the one in hand is ready. Nobody else sees that button. It stands above the attack, whose open list of targets would push it out of view on a small screen.
- **The roll card names the skill**, under the roll for what it does to the difficulty. Under the damage it lists all that made up the number: the dice, each skill, a critical hit and armor. When foes lose heart, a card says who fled or gave up, and why.

**How we read the book** (easy to change):
- An ally "has attacked this turn" until the hero's own next attack, or until everyone in the party has had a turn. Allies strike after the hero, so a shorter time would never help the hero.
- A duel is one against one: no other foe and no ally still stands.
- Foes are "close" within the pack's `reach` on a board, and always without one.
- Two knives or three pistols need that many in hand and pack.
- Extra damage from a skill is added before a critical hit doubles it, like the skills that had numbers already.

**Why:** golden rules 1 and 7: rules are resolved in code, and what a fight has seen is state, which a model forgets. This rules out leaving these skills to the narrator.

**Status:** accepted
