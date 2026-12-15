# D-134 · Special treasure gets a name and a code-checked quality; ordinary finds stay plain

**Date:** 2026-12-15

**Amends:** D-087 (places hold items) and D-127 (hidden place notes). Chosen by Andreas on 2026-12-15 ("I want the treasure to feel unique", "Special loot only", "a really special sword or piece of armor in a dungeon. Otherwise it's just Iron armour or something similar"), issue #569.

**Decision:** What a treasure *is* and *does* comes from pack data and code; what it is *called* comes from the AI and is then kept by code.
- **Two kinds of finds.** Ordinary finds stay plain: "chainmail", "a longsword", a pouch of coins, with no name or story. Special finds are the rare prize, above all a sword or armor that stands out, plus a few rare objects (a grimoire, a gemstone, a strange bottle). Only special finds get a name and history.
- **Qualities from a short code-checked list.** A special item is a normal item the ruleset knows plus one or more qualities the ruleset can apply: for Dragonbane, *mastercrafted* (less STR needed, more durability, already in code) and *magic* (holds a spell the ruleset knows, used by its magic item rules: identified by a roll, costs WP, may store WP). A pack can't add a quality code doesn't know.
- **Where it comes from.** A rules pack may hold a private `treasures` deck of such cards; a card may say what to roll (which weapon, which gem), and code rolls it with `aigm.dice.Dice` (golden rule 3). A place in a setting pack may say how many cards lie there (`treasure = 2`), as the adventure books do, or list hand-placed named treasures for the book's set pieces. Code draws the first time the place is entered and puts them in the place's `items` (D-087). Deck and lists live in private packs, never on GitHub (golden rule 5).
- **The AI names each special find once.** When a special treasure is first found, the narrator gives it a name and a one-line history ("Varga's Thorn, the sword that broke the siege of ..."). Code stores both on the item, and they never change. Name and history are flavour only: effects and worth come from the card.
- **Unique stays unique.** A drawn special card does not come back in the same game; ordinary cards go back, as in the book.

**Why:** Andreas wants a find in a dungeon to feel like a real prize. The AI used to invent finds freely, so their effects and worth were unchecked (golden rule 7) and a find had no lasting identity. This follows the book (treasure cards placed in adventures, ch8 p. 108; unique gear only from treasure, ch6 p. 73; magic items, ch5 p. 59), keeps rules in code, and lets the AI's story make each item one of a kind. Rules out: the AI making up an item's effect or worth, and random treasure tables written into code.
**Status:** accepted
