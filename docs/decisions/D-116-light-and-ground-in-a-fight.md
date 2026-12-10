# D-116 · Light and ground in a fight

**Date:** 2026-12-10

**Builds on:** D-035 (the AI as GM sets terrain, code applies it), D-111 (blinded fights as in darkness).

**Decision:**
- **The AI as GM names the fight area's light and ground** on an attack or a move: light is good, dim or dark; ground is open, cramped or rough; each with a reason. Code keeps them in the fight until the GM names them again. Good light and open ground clear them. No extra AI call.
- **Code applies the rules for everyone in the fight, foes included:** dim light is a bane on shots; in darkness no one shoots or dashes, and each melee attack first needs an Awareness roll (not an action); cramped ground is a bane on melee except with piercing and subtle weapons; rough ground calls for a footing roll on each move, and a failure is a fall: prone, the rest of the movement gone, the action kept.
- **Monsters see in the dark** unless their sheet says `dark_blind`.
- **A leap** is part of a move: up to half the movement; a quarter or less needs no roll, more needs the footing roll.
- **The footing skill** is a pack field (`[combat] footing_skill`), the evade skill when left out.
- **Not here:** light sources (torches, lamps, candles), which come in their own change.

**Why:** Book pp. 43 and 83 give these as fixed rules for a place, so the place belongs to the fight's state, not to each roll (golden rule 7). Keeping it in the fight lets foes' turns, which code runs without a GM call, follow the same light and ground.

**Status:** proposed
