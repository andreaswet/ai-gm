# D-140 · Expanded weapon and armor rules from purchased supplements

**Date:** 2026-12-15

**Amends:** D-135 (special treasure categories): a special find may now carry several effects. Asked for by Andreas on 2026-12-15 ("This is hugely important for what I wanted to accomplish with items"), issues #595 to #601. Andreas chose on 2026-12-15 that the AI may stack powers too.

**Decision:** The Dragonbane ruleset takes in two purchased third-party supplements on weapons and armor. Their tables, names and texts go only into the private dragonbane pack (golden rule 5); code gets generic mechanisms the pack switches on and fills in.
- **Code learns mechanisms, not items.** New weapon features (small, penetrating, wounding, heavy, articulated, entangling, inferior, reload), boons and banes on damage rolls, weapon materials, armor properties, two-mode helmets, armor oils, special ammunition, new special attacks and new ability effects are all read from pack rows. A pack can't name a feature, property or effect code doesn't know.
- **Optional rules are pack switches.** Armor damaged by a demon on a parry or dodge, time to put armor on, refitting armor for another kin, and armor on mounts each run only when the pack turns them on. The dragonbane pack turns them all on.
- **Special finds get more choices.** The armor category may use the armor properties (more armor with an initiative bane, one armor bane removed, spikes, decoration), and body armor may be mastercrafted in the sense of removing one bane. The weapon category may use a weapon material. Each is an effect on the category's code-checked list (D-135).
- **A find may stack powers.** Any special find, a hand-written legendary card in the private pack or one the AI fills in, may carry several effects. Code checks that each effect is on the find's category list, that no effect appears twice, and that each spell or skill it names is one the ruleset knows; anything else is refused. This replaces D-135's "one effect per item". Effects a card fixes stay fixed; the AI only fills in what the card leaves open.

**Why:** Andreas wants items to be varied and to matter, inside the guardrails of D-134 and D-135. Mechanisms in code keep rules out of prompts (golden rules 1 and 7); content in the pack keeps purchased text off GitHub. Rules out: weapon or armor stats in code, and any effect not on the category's list.
**Status:** accepted
