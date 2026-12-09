# D-092 · Buying, selling and haggling

**Date:** 2026-12-09

**Builds on:** D-055 (code keeps coins and items).

**Decision:**
- Buying and selling are ruleset actions the GM (intent AI) calls from the player's words, outside fights, with someone present. Code checks the price, the supply and the coins, then moves coins and items. The narrator only tells the result.
- Supply follows the book: common items from anyone, uncommon only from their maker, rare only as a special order, unique items are never sold.
- The GM may change a price for local supply or demand, as a percent (25 to 400) with a reason, shown in the result.
- A haggling roll before a deal sets the next deal's price with that trader: a success moves it by the pack's percent, a natural success halves it (or doubles it when selling), and a natural failure ends dealing with that trader until the next haggling roll.
- Selling pays the pack's percent of the price. The book gives no number, so the pack sets it.
- Services are paid like items. A paid healer's next care of the patient succeeds without a roll. Drinks past the pack's limit in a shift give a condition each.

**Why:** group 6 of the rulebook plan (#326). Keeping trade in code stops the narrator from inventing prices or coins (golden rule 7).

**Status:** accepted
