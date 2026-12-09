# D-060 · NPC combat choices

**Date:** 2026-12-09

**Builds on:** D-035 and D-045.

**Decision:** Rulesets can offer a bounded GM decision for a player action.
For d20, this is a foe's contingent reaction to a strike. Code checks whether
the foe still has a card available and offers the legal equipment and defence
options. An attempted defence spends the card on a hit, even if the defence
roll fails. The decision stays with that strike. A miss does not spend the card.
A foe's critical effect uses the same GM decision prompt during its turn. The
GM can pick a free strike only against a different reachable character.

**Replay:** The turn logs the GM's response with the other foe choices. Replay
uses that response and the original seed. Missing or invalid responses use the
first offered option. The default reaction is to take the blow, and the default
critical effect doubles the weapon dice.

**Why:** The GM needs to make choices for the foe. The ruleset keeps control of
eligibility, initiative, the dice and resulting damage. Other rulesets can
continue to resolve player actions directly.

**Status:** accepted
