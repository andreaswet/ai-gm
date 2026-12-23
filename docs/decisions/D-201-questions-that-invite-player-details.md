# D-201 · Now and then the GM asks the player to add a detail

**Date:** 2026-12-18

**Amends:** narrator v14's "never end with a question to the player", on the turn code asks for one question.

**Decision:**
- **Code decides when.** A question is due only on a turn with no fight, no roll the player saw and no stall move due (D-193), after the first few turns, a set number of turns since the last question, and at most once per visit to a place. The numbers are constants in code, to be tuned in play.
- **Code picks what about.** By turns, the acting player character (their past, people they knew, what they believe) or the place the party is in (its customs, history, what it is known for). Code never asks about a person the game already plays, so a pack's sheets and secrets stay true.
- **The narrator asks in the story.** The brief asks for one short question, in its own last paragraph, spoken by someone present when that fits, otherwise as a game master at the table would. It never asks what the player does next and decides nothing.
- **Easy to skip.** The player answers in their normal next move, or not at all. The question stays open for that one turn only. Code checks that the narration's last paragraph is a question before it counts as asked.
- **Answers are facts code keeps.** On the next turn the intent step may report the answer as one plain line. Code checks its length and adds it to the subject's `player_facts`, which only code writes. The narrator sees them with the entity, so the game doesn't contradict them later.
- **Shown to the player.** A small marker beside the open question on the play page says it is an invitation, not a choice with consequences. The character sheet lists the details the player added.
- **Prep grows from them.** The prep step (D-195) gets the player's details and may grow the next adventure out of one.

**Why:** Andreas approved this on 2026-12-18. Human game masters ask players to add details, which gives a long campaign depth the AI could not invent alone and makes the player a co-author. Keeping when, what about and what is saved in code (golden rule 7) stops the narrator from asking every turn or forgetting the answers. Rules out: pop-ups or forms, questions in a fight, and questions that decide the scene for the player.

**Status:** accepted
