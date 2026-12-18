# D-193 · A stalled scene gets one move, from real game state

**Date:** 2026-12-17

**Amends:** D-071 ("nothing is made up to fill it" and "no invented danger"). Both stay true: a move is never made up, and a quiet scene the player chooses stays quiet. D-147's `quiet` answer is now asked every turn.

**Decision:**
- **Code counts stalls.** The intent step says every turn whether the turn is quiet (D-071's quiet moments). Code counts turns in a row that are not quiet and have no roll, no move to another place and no fight. Any of those sets the count back to nothing. So does a turn of talk (#782, Andreas's follow-up on 2026-12-18): the intent step also says every turn whether the player's character speaks with someone present, and quoted words in the player's message count too, but only while a living character who is not a player character is in the scene. A conversation is a scene going on, never a stalled one; only drifting turns, such as looking around or waiting, count.
- **At three, one move.** The brief then asks the narrator for one move this turn and the count starts again. Three is a constant in code, to be tuned in play.
- **Only from state.** Code builds the list the narrator chooses from, out of what the game already holds: someone present acting on what they want, an appointment or a job's deadline coming closer, news or a trace from the hidden plan, an unheard rumour, a danger code already keeps here, or an opportunity with a price. When state offers nothing else, only the first and the last are listed.
- **A soft move.** It shows something and leaves the choice with the player. It never harms, decides for the player, or pulls the scene off the player's business (D-148): it comes through the person or thing the player is dealing with when it can.

**Why:** Andreas approved this on 2026-12-17 after the research report. D-071 was right to drop "end on a hook", which made the narrator invent trouble, but it left nothing in its place: outside prepared places no rule let the stakes rise, and play had long stretches where nothing was at risk. Game masters are taught the opposite: when everyone looks to you, make a move. Counting in code (golden rule 7) tells a chosen quiet scene from a stall, which the narrator can't. This rules out bringing back hook endings and letting the narrator invent danger.

**Status:** accepted
