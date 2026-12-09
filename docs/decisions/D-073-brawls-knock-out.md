# D-073 · Brawls knock out instead of kill

**Date:** 2026-12-09

**Builds on:** D-035 (fights), D-052 (unarmed attacks). Agreed with Andreas on 2026-12-09 (issue #226).

**Decision:**
- **A brawl** is a fight whose first blow is with bare hands or something to hand. A rules pack marks such weapons with `brawl = true` (fists, a club). When the player strikes first, their weapon decides. When the foes strike first, it is a brawl only if every person among them holds such a weapon. Code keeps the mark on the fight.
- **In a brawl**, a blow that takes someone to 0 HP knocks them out instead of killing them, player characters included. A knocked-out character makes no death rolls and can't die outright. Nobody attacks someone who is already down. When the fight ends, everyone knocked out comes to with 1 HP. The narrator hears "knocked out".
- **A brawl ends** when a person attacks with a weapon that isn't a brawl weapon. Code tells the narrator in one line who turned it. From then on, blows count in full.
- **Animals and monsters never brawl.** They don't start a brawl, their blows don't end one, and their blows count in full.
- **Weapons against beasts.** Attacking an animal or monster with a weapon doesn't end a brawl, and those blows count in full.
- **Peacekeepers** capture rather than kill. A foe sheet marks them with `peacekeeper = true` (the sample's reeve). Their blows knock out instead of kill, they don't hit anyone already down, and they don't end a brawl. They use deadly force only on someone who has attacked a person with a weapon in a fight they are part of; code keeps that list on the fight as `deadly`. Peacekeepers fight monsters and raiders as usual.
- **Companions** brawl bare-handed. In a brawl a companion's attack on a person uses fists, unless the intent sets `armed` because the player's words send them in with weapons. Spells will end a brawl once magic exists.
- Simple d6 has no knockout rule and is unchanged.

**Why:** Fistfights in taverns should be survivable, and a punch shouldn't end a campaign. Keeping the mark and the outcome in code means the narrator can't turn a scuffle into a killing (golden rules 1 and 7).

**Status:** accepted
