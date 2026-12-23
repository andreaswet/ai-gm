# D-156 · Solo starts, and rumors handed out in order

**Date:** 2026-12-16

**Amends:** D-127 (prepared adventures: rumors are shuffled) and the starts of issue #233.

**Decision:**
- **A start may be solo.** A setting pack's `[[starts]]` entry may say `solo = true`. The new-campaign form marks it "One hero only", and code refuses to create a campaign that uses it with more than one player character. The solo rules the ruleset already has (one more heroic ability for a lone hero, D-108) apply as for any one-hero campaign. Companions met in play are still allowed.
- **Rumors may come in order.** A pack may set `rumors_in_order = true`. Code then keeps the listed order instead of shuffling, opens one rumor at a time, and opens the next once the one before has been told and the party has then reached its site. Reaching a site early skips no mission, and a mission removed from the pack is passed over. This lets a pack hand out a series of missions, such as a patron's briefings, without the AI keeping track of which one is next (golden rule 7). Packs without the flag work as before.
- **Solo adventures are their own setting pack.** A published solo adventure goes in its own private pack (golden rule 5), with its places, people, hidden notes and missions, even when it is set in a land another pack already covers. That keeps another campaign's background, goal and given pieces (D-127) out of the solo game.

**Why:** Andreas asked to play the Dragonbane solo adventure as a start only for one hero (2026-12-16). The booklet is a chain of missions given one at a time by a patron, each leading to the next. Shuffled rumors would hand out the last mission first. Putting the adventure inside the Misty Vale pack would also have given the hero the vale campaign's statuette piece and secrets. Rules out: mission order kept only in the AI's notes, and per-start backgrounds or goals (more code than this needs).

**Status:** accepted; its third bullet (solo adventures in their own pack) is relaxed by D-161.
