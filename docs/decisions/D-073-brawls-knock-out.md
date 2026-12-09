# D-073 · Brawls knock out instead of kill

**Date:** 2026-12-09

**Builds on:** D-035 (fights), D-052 (unarmed attacks). Agreed with Andreas on 2026-12-09 (issue #226).

**Decision:**
- **A brawl** is a fight whose first blow is with bare hands or something to hand. A rules pack marks such weapons with `brawl = true` (fists, a club). When the player strikes first, their weapon decides. When the foes strike first, it is a brawl only if every person among them holds such a weapon. Code keeps the mark on the fight.
- **In a brawl**, a blow that takes someone to 0 HP knocks them out instead of killing them, player characters included. A knocked-out character makes no death rolls and can't die outright. Nobody attacks someone who is already down. When the fight ends, everyone knocked out comes to with 1 HP. The narrator hears "knocked out".
- **A brawl ends** when a person attacks with a weapon that isn't a brawl weapon. Code tells the narrator in one line who turned it. From then on, blows count in full.
- **Animals and monsters never brawl.** They don't start a brawl, their blows don't end one, and their blows count in full.
- **Still to come (#226 part 2):** peacekeepers who capture rather than kill, and companions fighting bare-handed unless the player sends them in armed. Spells will end a brawl once magic exists.
- Simple d6 has no knockout rule and is unchanged.

**Why:** Fistfights in taverns should be survivable, and a punch shouldn't end a campaign. Keeping the mark and the outcome in code means the narrator can't turn a scuffle into a killing (golden rules 1 and 7).

**Status:** accepted
