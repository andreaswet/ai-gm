# D-159 · A session ends when the party finishes a goal

**Date:** 2026-12-16

**Amends:** D-099 (when End session is offered) and D-156 (missions in order).

**Decision:**
- **One "goal finished" trigger, kept by code.** A job is finished when code marks it done; code keeps the turn as `done_turn`. A mission from a pack's in-order rumors is finished when the party has reached its site and is then back, away from the site, at the place where the briefing was given (the location-scale place, so any room of the same inn or town counts). Code keeps the turn in the rumor record's `finished`.
- **End session follows goals.** It is offered at once after a finished mission ("Mission done: End session"), and after a finished job once the session has lasted the pack's `turns` ("Job done: End session"). With no goal finished, it is offered after twice the pack's `turns`, so a game without jobs still advances. The player still presses it; nothing ends on its own.
- **Solo marks.** A rules pack may set `experience.mission_marks`. When a session ended by a mission has one player character, that hero gets that many marks on skills the player picks, instead of the questions. Dragon and demon marks, and the two marks for overcoming a weakness, still count. Without the setting nothing changes.

**Why:** Play happens in short bits whenever the player likes, so stopping is a poor measure of a session. Andreas chose this on 2026-12-16 (#687, #692), after a solo-play book's advice that a session ends when the hero achieves a significant goal, and a lesser goal counts only if it has been a while. Golden rule 7: code, not the narrator, knows when a goal is done. Rules out: a "Mission done" button the player presses, and ending sessions by turns alone.

**Status:** accepted
