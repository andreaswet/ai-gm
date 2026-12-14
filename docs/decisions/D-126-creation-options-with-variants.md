# D-126 · Creation options with variants share one card

**Date:** 2026-12-14

**Amends:** D-121 (rules pack pictures): a variant without its own picture uses its group's picture.

**Decision:**
- `CreationOption` has an optional `variant_of`: a shared name for options that are one choice with variants. The creator shows them as one card named after it, and the facing page lists the variants to pick from, each with its first sentence.
- The d20 ruleset fills it from a profession's optional `group` key in the rules pack. The Dragonbane pack sets `group = "Mage"` on its three mage professions, so the creator shows one Mage card with the three schools as variants.
- Picking a variant still picks that option id; the rules underneath do not change.
- A variant's name is shown without its group's name in front ("mage-animist" under "Mage" shows as "animist").

**Why:** Andreas wanted the mage as one profession, with the schools of magic as sub-choices on the opposite page, like the lineages in his reference picture. Keeping each school a profession of its own means no rule, roll weight or saved character changes. Without this note a future agent might merge the mage professions in the pack and break the school rules (D-101).

**Status:** accepted
