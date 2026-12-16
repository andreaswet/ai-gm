# D-143 · The law answers crimes

**Date:** 2026-12-16

**Amends:** D-083 (crimes stay on their place; this adds what happens next).

**Decision:**
- **Who keeps the law.** A setting pack place may say who keeps the law there: a short `law` text (a watch, a lord's guards) or `law = "none"` for a place with no patrols. A place without it uses the nearest place it is inside. With no keeper anywhere, nobody comes, but crimes are still remembered (D-083).
- **How bad.** The extractor gives each crime a `kind` from a short fixed list (theft, damage, assault, killing, kidnapping, fraud, bribery, other). One act may be two crimes. Code maps the kind to a size (minor, serious, grave); the ruleset gives a fine for each size in its own coins (`aigm.coins`).
- **The law comes.** When a crime is wanted in a place with a keeper and the party is there, code tells the narrator the law arrives this turn or the next. During a fight the law waits until it ends; in a town with a keeper, a fight that runs past a few rounds brings them. The player chooses: come quietly (pay the fine, or sit in the cells for a time on the game clock, D-084), run (the crime stays wanted and people who know of it may recognise the player later), or fight (a normal fight, and a new crime). Giving up in a fight counts as coming quietly.
- **Owing the fine.** Let go without the full fine, the rest becomes a debt with a due date (D-079, D-084). Unpaid by then, the crime turns wanted again.
- **Found out later.** A crime seen by nobody can come to light: once a day on the game clock, code rolls with the turn's seeded dice (golden rule 3) for each open unseen crime in the place, and on a hit it becomes common talk there (D-083).
- **Code decides, the narrator tells it.** Fines, time in the cells, status changes and the discovery rolls are code (golden rules 1 and 7). The narrator only describes them.
- **Rules-agnostic.** Kinds, sizes and the flow are core; amounts come from the ruleset; keepers come from the pack. No setting names in code (golden rules 2 and 5).

**Why:** Andreas chose this on 2026-12-16 after seeing a similar feature in another AI game master. Today crimes are remembered but nothing follows from them, so a theft in town has no cost. Building on D-083's records keeps it small. This rules out bounties, trials and a reputation score for now.

**Status:** accepted
