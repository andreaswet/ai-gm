# D-047 · Surprise at the start of a fight

**Date:** 2026-12-07

**Builds on:** D-035 (the AI as GM decides whether a fight starts with a surprise), D-044 (shared party rounds), D-046 (group cards, the first turn follows the cards).

**Decision:**
- **The AI as GM deems the surprise.** The intent answer has a new field, `surprise`: the characters who attack by surprise as a fight begins, player characters or foes. The model judges it like a GM from the clues in the scene and the last turn: someone who sneaked up on an enemy who hasn't noticed them. Lying in wait or in hiding and attacking as someone passes is an ambush (p. 43), a different rule, and the model is told to leave it out. No extra AI call.
- **Code checks it.** The pipeline keeps it only when the turn starts a fight (there are foes and no fight is on) and everyone named is on one side: present player characters, or foes. Anything else is dropped and logged. It reaches the ruleset as `Action.surprise`; Simple d6 ignores it.
- **Surprising player characters choose their round 1 card.** Before anyone acts, the turn pauses once for each of them, in the order named, with the cards still free. A skipped pause takes the lowest free card. The pause uses the defence pause the fight already has (D-035), so the engine needs no new kind of pause: the first picks of a fight that begins with a surprise by the party are the cards, the rest are defences.
- **Foes can surprise the party too.** The rule goes both ways (Andreas's ruling, 2026-12-07). Surprising foes take the lowest free cards, in the order named; a group of common foes (D-046) takes one card together. This is a GM choice made by code, not a book rule: the book lets them choose any card, and a GM springing a surprise picks the earliest. No AI call.
- **Ambush is separate.** Lying in wait and attacking as someone passes is the ambush rule (p. 43: each victim rolls Awareness, and those who fail get the bottom cards), left for the chapter 4 section 3 review.
- **Everyone else draws from the cards left,** seeded and logged as before. From round 2 everyone draws as usual. The narrator is told who attacked by surprise.

**Why:** Book p. 41: an attack the GM deems surprising lets each character taking part choose any initiative card in the first round, the others draw from the rest, and round 2 is normal. Whether an attack is a surprise is a GM judgement from context, so the AI makes it, while the cards stay in code (golden rules 1 and 7). Asking in the intent call that already reads the player's words costs nothing extra. This rules out treating an attack from hiding as a surprise, giving surprising player characters card 1 without asking (the book lets them choose any card), a surprise in a fight already under way, and a surprise list that mixes sides.

**Status:** proposed
