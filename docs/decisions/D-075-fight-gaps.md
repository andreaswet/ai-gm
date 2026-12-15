# D-075 · Fight gaps: lone heroes, crowds and side changes

**Date:** 2026-12-09

**Builds on:** D-035 (fights), D-045 (foes choose their target), D-067 (companions). Agreed with Andreas on 2026-12-09 (issue #227).

**Decision:** All of these are code, not prompt text (golden rule 7).
- **Fighting alone.** When only one player character or companion is on their feet, at most two foes attack in a round. The rest circle, waiting for an opening. Otherwise at most five foes attack in a round, which also covers crowds. The fight keeps who has attacked this round as `struck`.
- **Foes who leave.** A foe who is no longer in the scene is dropped from the fight on the next turn that names foes. A turn that names none ends the fight. So a foe who left can't keep a fight going.
- **No accidental side changes.** During a fight, a newcomer the intent names as a foe joins only if the player attacks them, or if a foe of the same sort (a person, or an animal or monster) is still up. When nobody from the old fight is up, someone who was looking on doesn't turn on the party, but a new arrival may start a new fight. The fight keeps the onlookers as `bystanders`. Nobody joins the party as a companion during a fight. Party members are never foes, and a companion is one only when the player's own action targets them.
- **Not fighters.** Places, items (a weapon, a body part) and factions are never foes.
- **Reach.** The d20 rules have no ranged attacks yet: a foe always closes in to its own reach before it attacks. Shooting from a distance comes with ranged weapons.

**Why:** Play showed fights going wrong in these ways: lone heroes swarmed, bystanders and helpful animals switching sides, and objects named as fighters.

**Status:** accepted; the "names none ends the fight" rule is amended by D-133
