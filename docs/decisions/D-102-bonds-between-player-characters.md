# D-102 · Bonds between player characters

**Date:** 2026-12-10

**Amends:** D-067 ("PCs leaving or turning on each other is still step 2": this adds how PCs feel about each other, not leaving).

**Decision:**
- **Starting bonds.** At creation, each PC gets one line (at most 25 words) about each other PC already in the party: shared history, a debt, or a tension. The player writes it or picks the AI's suggestion. A PC who joins later gets one then.
- **Living bonds.** Code keeps, for each ordered pair of PCs, a feeling on a short word ladder: rival, strained, uneasy, neutral, trusting, close. It reuses D-067's machinery: the extractor names the *kind* of act (small help, real help, small harm, real harm, lie found out, betrayal, defining act, amends) between two PCs, and code moves the step. A bond moves at most one step a turn, except betrayal or a defining act.
- **The AI never decides how a PC feels.** A bond records what happened between the characters. The player can change it on the sheet at any time, and the narrator never writes a PC's feelings or choices from it.
- **Sent only when it matters.** A bond goes to the intent and narrator briefs only when both PCs are in the scene. The extractor gets the bond-act field only on turns where at least two PCs are present and one acted toward another. Otherwise bonds cost nothing.
- **Bond scenes.** Like a weakness (p. 26), the GM now and then sets up a moment that tests a bond (a choice between two PCs' wants, an old debt called in). At most one such setup per session, chosen by the GM; code records that it happened.
- **Session end (house rule).** A sixth session-end question: "Did a bond between your characters change?" A justified yes gives one advancement mark to each PC in that bond, on the same terms as the other questions (D-099).
- Shown on each PC's sheet. Companions have no bonds with PCs here; their feelings stay on the D-067 relationship score.

**Why:** Andreas wants to explore how their characters relate to each other (2026-12-10). The rulebook has no bond rules, so this follows the nearest ones: weakness for scenes that tempt, the session-end questions for the reward. Prices and steps live in code (golden rule 7). Sending a bond only when both PCs are present keeps the cost of a turn about the same.

**Status:** partly superseded by D-104 (the bond levels)
