# D-209 · Nothing is gained out of nowhere

**Date:** 2026-12-21

**Amends:** D-055 and D-092, for the extractor's `gained` change. Issue #826.

**Decision:**
- **The rules count first.** What the rules already gave a character this turn (a purchase, plunder, a craft) is counted against a `gained` row for the same item, as coins already were, so nothing arrives twice.
- **Otherwise a gain names its giver.** A `gained` row gives the `id` of whoever gave or paid it in `from`: someone present who is not a player character. When the giver carries enough, it comes out of what they carry; when they don't, it is theirs off the sheet, since most people's belongings aren't listed.
- **With no giver, one ordinary item a turn, never coins.** A rope or a stick the narration hands the hero still works. Money and valuables found lying about come only from a place's `items`, a beaten foe, the treasure deck or other rules.
- Extractor prompt v26 says so.

**Why:** In the gameplay review (2026-12-21) one freeform turn gave the hero 5,000 crowns and 20 healing potions "found under the bed": code checked who was present and the counts, but not where things came from. Prices, haggling, inns and gear choices only matter while money is scarce, and golden rule 7 puts that in code. Andreas chose "every gain needs a source" on 2026-12-21. This rules out coins appearing without a payer, and a stack of goods from nowhere.

**Open:** how much a person without listed coins can pay is still the narrator's call. If play shows lavish payments, give people a purse by code.

**Status:** accepted
