# D-175 · Play screen: a Sheet tab, items on the sheet, tools on the left

**Date:** 2026-12-16

**Decision:** From the human's phone playtest:
- **Top tabs are Play, Sheet and Map** (Map only with a map). People and Story move into the cogwheel menu, after "All campaigns". The Sheet tab opens the sheet drawer on the Play page, on the hero picked to act; from another page it goes to Play and opens it.
- **Items are a tab of the sheet**, after the ruleset's sections, with the load, slots, Take in hand and Put away, and coins. The separate Items drawer and the Sheet button go. This changes D-157's "Items and coins stay in the Items drawer".
- **The sheet no longer lists abilities or spells**; the Abilities drawer has them with their Use buttons. The d20 "Gear" section goes too, since the Items tab shows the same slots.
- **The tool row starts at the left.** Out of a fight the ruleset's panel (Rest) is a button in that row opening a drawer; in a fight it stays the fight panel above the text box. With testing mode on, the turn diagnostics are a "Data" button and drawer instead of a fold in the story.
- **On a phone, people in the scene who are not in the party show in the portrait row**, drawn like the party cards; foes stay in the fight panel.
- Smaller details: the place description is 14 px; the Play tab bar sits as high as on other pages; an opening that starts with a one-letter word keeps both lines beside the initial lined up; play.js and dice.js carry the asset version so a phone never runs yesterday's script.

**Why:** The Items button did nothing on the human's phone (most likely a cached old script), the bottom row was crowded on the right, and the sheet repeated what the Abilities drawer and the Items list already show. Rules out: separate Items and Sheet buttons, and a second abilities list on the sheet.

**Status:** accepted
