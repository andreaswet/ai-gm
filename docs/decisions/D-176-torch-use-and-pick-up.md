# D-176 · No red line for what is only story; torches

**Date:** 2026-12-17

**Decision:** From the human's Deepfall playtest:
- **An action that is no rules matter is told as story, not refused.** A ruleset raises `StoryOnly` (a kind of `IntentError`) when the AI asked for a rules action that doesn't fit what the player did: walking to a spot in the same place sent as a journey with no distance, using an item with no rule effect, picking up something that isn't a carried weapon. Outside a fight the turn then goes on as story, as any refused action already did, but the player sees no "Not possible now" line, because the story did happen. In a fight it stays a refusal (D-133). A real rule block, such as magic with metal in hand, stays an `IntentError` and still shows its reason (#559).
- **Using a light is lighting it.** A `use_item` on a torch, lamp or candle goes to the light rules: it lights it, or puts it out when lit. It is never refused as "no effect to use".
- **A torch or candle put out is spent**, like one that goes out by itself. A lantern keeps its body and takes new oil when lit again. So a put-out torch thrown away can't be picked up again.
- **A light is lit only while its bearer holds it** (in the pack or as the weapon in hand). Each turn's upkeep puts out a light that was dropped or given away, so it isn't "lit" again when picked back up.

**Why:** The narrator never sees a refusal, so a refused action was narrated as done while the screen showed false "Not possible now" lines for a torch the story had just used or picked up, and the sheet kept showing "Torch lit" after it was thrown away. Rules out: telling the narrator a misfit refusal (it would narrate a walk as impossible), and tracking a half-burnt torch's remaining time.

**Status:** accepted
