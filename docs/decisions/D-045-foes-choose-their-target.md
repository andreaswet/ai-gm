# D-045 · Foes choose which character to attack

**Date:** 2026-12-07

**Builds on:** D-036 (how foes choose), D-043 (the round log), D-044 (shared party rounds).

**Decision:**
- **Any character in reach.** When a foe attacks, it may go for any player character (PC) who is in the fight, present, alive and not out. With only one such PC there is no choice. Otherwise the AI as GM picks, following D-036's guidance; code still rolls the attack and the damage.
- **One short call per choice.** The pick is a call to the intent model (`prompts/foe.v1.md`), given the scene, the foe, the PCs it can attack and the round log so far (D-043), and it answers with one ID. An answer that isn't one of the IDs, or a failed call, gives the default: the PC whose turn it is. A failed call is logged with no text, so a replay makes the same pick.
- **Engine contract.** One new call, `Ruleset.foe_target(action, resolution, state, dice, phase)`: the next foe in this phase that has a choice and no pick yet, as a `FoeTurn` (foe, name, targets, log), or `None`. The pipeline asks it before each defence pause, on a copy of the dice like `defence_choices`, and writes each pick to `resolution.details["targets"]` in order. `resolve_attacks` reads them. Simple d6 returns `None`. The core still knows nothing about cards or reach (golden rule 2).
- **Defence for whoever is hit.** The defence pause goes to the PC the foe hits, and says who it is when it isn't the PC whose turn it is. Each PC's parry or dodge spends their own turn (D-044).
- **Picks in order, picks before defences.** A foe's target is picked when the attacks reach it, so a later foe's pick sees the earlier foes' results and any parry already made.

**Why:** The book lets a foe attack anyone in the fight; with foes tied to the PC whose turn it is, the other PCs were never in danger. The GM's choice is a judgement, so the AI makes it, but only the choice: the numbers stay in code (golden rules 1 and 7). One small call per real choice keeps the cost low (about $0.0002 a pick on the intent model). This rules out a code rule for targets (D-036 keeps it guidance) and picking all targets at the start of a round (later picks would be blind, against D-043).

**Status:** proposed
