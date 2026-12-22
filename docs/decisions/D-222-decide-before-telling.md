# D-222 · Decide before telling: moves, payments and gains

**Date:** 2026-12-22

**Amends:** D-008 (turn pipeline) and D-191 (cast before telling), which this extends from arrivals to moves, payments and gains. Issue #870.

**Decision:**
- **The intent step proposes, code rules, then the narrator tells.** Besides arrivals (D-191), the intent step may propose a scene move, payments and gains for the turn. Code checks them before the narrator runs, with the same checks the extractor's proposals get today: a foe in reach holds the party, far places need a journey, gates, blocking tasks, barriers and waypoints, and gains need a source (D-209).
- **Accepted** changes are applied before the narration and shown in the brief. **Refused** ones go into the brief with a reason and a way that would work (#867), and the narrator shows the player stopped.
- **The extractor stays as the net.** It still reports new facts and anything the intent step missed, with the same checks.
- One set of refusal checks serves both steps; there is still one way to block a route.

**Why:** Andreas chose this on 2026-12-22 after the review "Does ai-gm run games like a human GM?". The narrator wrote first and code refused afterwards, so the story could say "you run to the mill" while the game kept the hero in the fight (PR 827's own note), or show a payment the hero couldn't afford. The d20 evening play-test refused 36 proposals in 60 turns. A human GM rules before speaking (D-221). This rules out a story and a game state that disagree.

**How it is built (#870):** the intent step answers `goes_to` (a place) and `hands_over` (coins or items the character pays, gives, lends, uses up or drops, in the extractor's row form). Code runs the move checks and the item checks on them after every change before the narration; refusals go into the brief with their reason. Only what is sure to be refused is stopped: finds, gifts and pickups depend on what the story shows and stay with the extractor; a gate a piece hidden here could open is left to the extractor's check; for items, only not carrying enough of something that can't come to hand this turn is ruled; who is there to take a payment is for the story. An allowed move or payment is still recorded from the extractor's report after the narration, with the same checks, so it is never applied twice. A reason told before the narration is not told again on the next turn (#867).

**Status:** accepted
