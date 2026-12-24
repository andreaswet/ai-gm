# D-344 · A setting's side stories come to an end

**Date:** 2026-12-24

**Builds on:** D-337 (endings) and D-336 (what a pack can wait for). For issue #1120.

**Decision:**
- **A pack can list side stories** (`[[side_stories]]`), written just like endings: what brings each to its end, and what it changes in people, places and standing.
- **Code sees the end, once.** It does not matter whether the main adventure is still on, over, or never ran. A side story never ends the main adventure.
- **It changes people even when the party is there,** unlike the main adventure's endings: the text says what became of them. Who dies is dead at once. Who goes somewhere lives there from now on, and leaves the party in the story's own time.
- **It can need people alive** (`needs`), as a plan's move can. Once one of them is dead, the story never comes to this end. The main adventure's endings may use it too.
- **The narrator is told on that turn.** Two that end together both do so then: by the next turn, what brought one about may no longer hold. What the first changes counts for the second.
- **No list of open side stories is shown to the player.** They hear of them from people and rumors, as before.

**Why:** a small story, such as bringing two people back together, only ended if the AI remembered to end it, and nothing in the world changed. The same check as for the adventure's own endings solves that with little code.

**Not in it:** rewards. What someone gives in thanks is told and taken in the story, or lies in a place as treasure.

**Status:** accepted
