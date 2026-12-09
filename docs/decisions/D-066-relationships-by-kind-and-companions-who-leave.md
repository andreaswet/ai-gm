# D-066 · Relationships priced by kind of act; companions join by agreement and can leave

**Date:** 2026-12-09

**Amends:** D-032 (the relationship part: how a change is sized, the starting score), D-035 (companions: how they join, what they care about, and leaving, which D-035 left for "step 2, later").

**Decision:**

**Relationship changes (amends D-032).** The extractor no longer picks a number. It names the *kind* of act and a few facts about it; code sets the number from constants. Golden rule 7: the model proposes, code prices.
- **Kinds of act:** small help, real help, small harm, real harm, lie or theft found out, betrayal, defining act, amends. Harm is worth about double the same size of help.
- **How they knew:** seen with their own eyes counts in full, done to someone they care about ("their people") counts half, heard about from others counts a quarter. Plain words with nothing done count nothing.
- **Lies and theft** are priced when the character finds out, not when they happen.
- **Repeats wear off.** The same kind of kindness to the same character, with nothing new in it, counts nothing the second time.
- **Depth.** The same act moves the score less the closer the character already is. Closeness is earned slowly; a stranger warms faster than a friend grows closer.
- **Two rare kinds:**
  - **Betrayal**: a large drop that may go straight through Neutral to Hostile. Not limited by the per-turn size.
  - **Defining act** (saving a life, a great sacrifice): a large rise, once per kind per character, and only when the score is already at least Neutral. It can't turn an enemy into a friend in one turn.
- **Repair is slower than damage.** Apologies alone count nothing. The first real amends (something done or paid) wins back at most half of what was recently lost.
- **First meeting sets the start.** The score no longer always starts at 0. The extractor names how the character first meets the player: afraid, hostile, wary, curious or welcoming. Code turns that into a starting score (roughly −35, −55, −15, 0, +10; constants tuned after play-tests).
- **Unchanged from D-032:** one change per character per turn; when unsure, report nothing; the seven steps; the score affects the story only, never the dice.

**Companions (amends D-035).**
- **Joining needs agreement.** Someone becomes a companion only when both sides clearly agree to travel together beyond the current scene. Hiring for a job, a deal, a handshake or following the party for one scene is not joining. Code adds a companion only from such an agreement, reported with a required field naming who agreed.
- **What they care about.** Each companion has a short line of what they approve of and disapprove of, plus one personal goal. The goal can become a job (D-064).
- **Reaction ladder.** When the party does what a companion disapproves of, the companion reacts in steps: argue, go quiet, refuse to take part in that act, and finally leave. Code tracks the step; the AI plays it out in character.
- **Companions pushed too far leave.** On the last step, or when either side says they part ways, code removes the companion from the party. They stay in the world as a character, where they were left (D-032). This fills D-035's "step 2, later" for companions only; PCs leaving or turning on each other is still step 2.
- **Unchanged:** a companion never strikes a PC (D-035), even when leaving.

**Later:** promises kept and broken (a tracked bond), make-your-own people, and a per-turn state-of-mind line for each companion.

**Why:** Andreas wants relationships that feel earned and companions with a will of their own, including leaving when pushed too far. A model picking numbers drifts and inflates; naming the kind of act and letting code price it is golden rule 7 and keeps it consistent and replayable.

**Status:** accepted
