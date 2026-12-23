# D-157 · A character sheet that looks like one

**Date:** 2026-12-16

**Decision:** The Sheet drawer is laid out like a printed tabletop sheet with a game's character screen on top, in the book theme:

1. A **top band**: portrait, name, one line from the ruleset ("Mallard · Mage · Old"), the HP bar and the ruleset's other bars (WP, Load, Luck), then each active condition with what it harms ("Angry: bane on INT rolls").
2. **Attribute boxes** in one row, framed like the boxes on a paper sheet: the short label, the value, and an optional figure under it such as the damage bonus ("+D4"). A box whose attribute a condition weighs on gets a red frame and a dot.
3. **Sections** from the ruleset, each a ruled heading over label-and-value rows with dotted leaders. Skills are grouped under the attribute they use, in two columns, with a mark for skills above their base chance and for skills marked to improve. Tapping a row with a note opens it (how the value is made, or what a feature does).
4. "Bonds (N)" and "Change portrait" are folds at the end (now tabs, D-168).

With a party, a row of name tabs at the top shows one hero at a time, starting with the hero picked to act. Without scripts, all heroes show one after another.

- **The ruleset lays out the sheet.** A new optional protocol, `SheetLayout.sheet_view(character) -> SheetView`, returns the line, conditions, boxes (`SheetBox`) and sections (`SheetSection` of `SheetRow`), all in the ruleset's own words. The template only draws them; the core knows no attribute, skill or condition name (golden rule 2). It replaces `SheetFacts`: d20_dr shows its old facts as a "Notes" section, and d20 shows the damage bonus under the attribute that gives it.
- **No raw fields.** The sheet no longer lists every key of the stored character. What a ruleset does not put in its view is not on the sheet, so bookkeeping such as `max_wp` or `luck_die` never shows. A ruleset without `sheet_view` gets the top band only. Items and coins stay in the Items drawer, and ability details and Use buttons stay in the Abilities drawer.
- **A special find in use** shows by its name with a "Special" badge, as before (D-136).

**Why:** The human asked for the character sheet to look like a real RPG character sheet, drawing on printed sheets and video game character screens. The old drawer dumped raw fields in a three-column grid ("Max_wp", skills as one comma list). The layout follows issue #450 and the RPG screen patterns report of 15 December. Keeping the layout in the ruleset keeps the core rules-agnostic and lets Dragonbane and Pirate Borg each show their own sheet. It rules out a template that guesses which keys are attributes or skills.

**Status:** accepted
