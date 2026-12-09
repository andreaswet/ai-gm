# D-079 · Promises, favours and debts are kept by code, but nobody is made to keep them

**Date:** 2026-12-09

**Amends:** D-064 (a done job's reward), D-067 (fills its "later: promises kept and broken").

**Decision:**
- **Where it lives.** A promise between the player and a non-player character is kept on that character's record, under `promises`, which only code writes. Each entry has:
  - a number;
  - who promised (`them` or `player`);
  - `what`, in at most 20 words;
  - a `status`: open, kept or broken;
  - the turn it was made.
  
  A favour owed or a debt is a promise too.
- **How it is made.** The extractor reports `promises_made`. A player's promise needs the player's own words this turn as `quote`. Theirs needs words from the narration. The person must be present, and has at most 4 open promises; a job's reward is added even past that.
- **Hidden intent.** When a character promises, code rolls their intent with the turn's dice, after that turn's people sheets are written so a new person's personality counts: they mean it (80%), plan to pay less (12%), or plan to renege (8%). A Schemer's odds are 40%, 30% and 30%. An Innocent, Caretaker or Penitent always means it. The player never sees the intent. The narrator does, and plays them to it.
- **A reminder, not a guarantee.** Open and broken promises are listed under the person in People here whenever they are present, so a promise doesn't fade with time. Nothing forces anyone to keep one. Coins and items still change hands only when the story shows it (D-055).
- **Kept or broken.** The extractor reports `promises_kept` and `promises_broken` by number, each with a one-line reason.
  - A promise the player breaks counts as a "lie or theft found out", seen, toward that person (D-067). It is reported when they find out. If the extractor already reported an act for that person this turn, that act stands instead.
  - When they break a promise to the player, it stays listed as broken. The narrator plays them guilty or wary, and the player decides how to feel.
- **Job rewards.** When a job is done and its giver promised a reward (anything but "nothing said"), the reward becomes the giver's open promise to the player, with its own rolled intent. This replaces issue 302's first idea of a "reward owed" flag on the job.

**Why:** Andreas wants promises remembered both ways without anyone being forced to keep them (issue 302). Keeping them in code stops a favour from 40 turns ago dropping out of memory (golden rule 7). A rolled, hidden intent lets people keep or break their word in character, with seeded dice, so the turn is still replayable.

**Status:** accepted
