# D-064 · Jobs made up in play

**Date:** 2026-12-09

**Decision:**
- **Jobs, not plots.** The game gets quests in one form first: jobs that people in the world offer during play. Quests written ahead in a setting pack come later and reuse the same format. No scripted triggers or quest chains for now.
- **Code keeps every job** as a `job` entry (golden rule 7):
  - `giver`: ID of the character who asked.
  - `asked`: what the party was asked to do, in one or two sentences.
  - `goal` and `steps`: one goal and one to four steps, each with a short "done when" line: the simplest state that settles it, with no added trip back to the giver (for example "dealt with = killed, captured, driven off or talked down").
  - `reward`: what was promised, as text. Coins or items change hands only when the story shows them handed over, through the normal inventory rules (D-055). A promise is not payment.
  - `status`: offered, accepted, done, failed or dropped.
- **Offering.** When a present character asks the party to do something for them, the extractor may propose a job. Code accepts it only if the giver is an existing character present in the scene. At most three accepted jobs at a time (a code constant).
- **Accepting.** A job becomes accepted only when the player's own input in a turn agrees to it (the same pattern as D-059). A job, deal or handshake is not joining the party (companions stay as in D-035).
- **Progress.** For accepted jobs the extractor may mark a step done or the job failed, naming the step and giving a one-line reason. Code accepts only steps of accepted jobs, and only one change per step per turn. The job is done when every step is done. The player can drop a job.
- **What a good job looks like** (narrator and extractor guidance, own words): the giver has a personal reason; one detail makes it this job in this place; something is not quite as expected; it can be solved by fighting, talking or sneaking; rewards are on a local scale; it does not repeat an active job; it uses places that already exist unless the party found a new one; a simple offer gives a simple job; danger comes from the world, not scaled to the party; no stock twists (a mysterious figure, a prophecy, "the real threat was bigger").
- **Guard rules while the party is away:** nobody dies offscreen, nothing gets settled without the party, and nobody pays before handing the money over.
- **The player sees a Jobs list** with each job's giver, goal, steps and status.
- **Rules-agnostic.** Jobs live in the core and memory, not in a ruleset. They never change dice.

**Why:** The human wants quests. Jobs made up in play work in every setting without writing content first, and keeping their state in code stops the AI from forgetting or inventing progress. Tying acceptance to the player's own words and giving the AI only narrow, checked changes follows golden rule 7. D-034 removed plot threads because no code ever wrote them; this is a new, smaller feature, not a return of them. This rules out, for now, pack-written quests, triggers that start quests by place or flag, quest chains, and experience as a quest reward.

**Status:** accepted

**Implementation note (#234, 2026-12-09):** The player drops or turns down a job with a turn in their own words; the Jobs list's button sends "I drop the job: <goal>." and the extractor reports it, checked like acceptance. The good-job guidance and the genre-neutral kinds of job are `prompts/jobs.v1.md`, which code adds to the narrator's brief with the open jobs and the setting's optional `job_examples`, whenever someone present could offer a job or one is open, and never during a fight.
