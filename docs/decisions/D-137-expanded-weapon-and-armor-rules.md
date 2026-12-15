# D-137 · Expanded weapon and armor rules from purchased supplements

**Date:** 2026-12-15

**Amends:** D-135 (special treasure categories). Asked for by Andreas on 2026-12-15 ("This is hugely important for what I wanted to accomplish with items"), issues #595 to #601.

**Decision:** The Dragonbane ruleset takes in two purchased third-party supplements on weapons and armor. Their tables, names and texts go only into the private dragonbane pack (golden rule 5); code gets generic mechanisms the pack switches on and fills in.
- **Code learns mechanisms, not items.** New weapon features (small, penetrating, wounding, heavy, articulated, entangling, inferior, reload), boons and banes on damage rolls, weapon materials, armor properties, two-mode helmets, armor oils, special ammunition, new special attacks and new ability effects are all read from pack rows. A pack can't name a feature, property or effect code doesn't know.
- **Optional rules are pack switches.** Armor damaged by a demon on a parry or dodge, time to put armor on, refitting armor for another kin, and armor on mounts each run only when the pack turns them on. The dragonbane pack turns them all on.
- **Special finds get more choices.** The armor category may use the armor properties (more armor with an initiative bane, one armor bane removed, spikes, decoration), and body armor may be mastercrafted in the sense of removing one bane. The weapon category may use a weapon material. Each is still one effect from the category's code-checked list (D-135).
- **Legendary items are hand-written.** A legendary card written in the private pack may carry several effects, each one code knows. Finds the AI names keep exactly one effect (D-135). The AI never adds an effect to a legendary card.

**Why:** Andreas wants items to be varied and to matter, inside the guardrails of D-134 and D-135. Mechanisms in code keep rules out of prompts (golden rules 1 and 7); content in the pack keeps purchased text off GitHub. Rules out: weapon or armor stats in code, and the AI stacking effects on a find.
**Status:** accepted
