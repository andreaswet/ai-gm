# D-020 · Testing mode on the play page

**Date:** 2026-12-01

**Decision:** The play page has two modes, switched by a toggle on the page.
- **Normal mode** (default) shows the story, the input box, the character sheet and the "Story so far" link.
- **Testing mode** also shows the turn cost, campaign total and average, cost by model role, what the narrator was sent and saw (D-018), **Scene now** (location and who is present after the latest turn), and dice details.

The choice is remembered in the browser (a cookie or local storage), applies to every campaign, and can be changed at any time. It only changes what is displayed. It never changes how turns are played, what is recorded or what is stored. Every view must still require login. Testing mode is not an access control.
**Why:** The play page was filling up with diagnostics that only matter while play-testing. "What the narrator saw" shows the scene at the *start* of a turn, which looked like scene tracking lagging one turn behind. Showing "Scene now" next to it removes that confusion. Keeping diagnostics behind one switch keeps normal play clean without losing the tools. It rules out removing the diagnostics or making them a per-campaign setting.
**Status:** accepted
