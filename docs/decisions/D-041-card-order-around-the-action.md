# D-041 · A round runs in card order around the player's action

**Date:** 2026-12-07

**Decision:**
- **One turn is one round for the acting player character.** The cards are drawn as before. Foes with a lower card than the character's act first, then the character's own action, then the rest of the foes (D-035: everyone acts in card order, the player's character included).
- **Two engine calls instead of one.** `Ruleset.resolve_attacks` and `Ruleset.defence_choices` take `phase`, `"after"` by default. With `"before"` the ruleset plays only the foes who act ahead of the character, writes who has acted into its own fight state, and the pipeline then resolves the character's action on the state that results. `"after"` plays the rest and ends the round. A ruleset with no card order (simple d6) returns nothing for `"before"` and is unchanged.
- **Reactions.** The defence pause before the character's action is the only moment Parry and Dodge are offered at full strength. Using one spends the character's action for the round: the typed or pressed action is not rolled, and the turn says why. The ruleset refuses that character's other mechanical actions for the rest of the round through `cannot_act`.
- **Picks carry their phase,** so a turn replays: each recorded defence pick says whether it answered a foe before or after the action.
- **Not yet:** Wait (swapping cards) and surprise. Several player characters in a fight still act one per turn; the others stay passive (D-036).

**Why:** The book resolves a round by card order, and a parry or dodge costs the character's turn. With the player always acting first, foes with an earlier card never got to hit before the action, and a parry cost nothing. The `phase` argument keeps the engine's contract small and rules-agnostic (golden rule 2): the core only knows that some attacks come before the action and some after. This rules out the pipeline knowing about cards, and a separate "initiative" call per foe.

**Status:** partly superseded by D-044 (one turn is one round)
