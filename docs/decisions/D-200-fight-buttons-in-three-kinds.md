# D-200: Fight buttons in three kinds, and a smooth change into and out of a fight

**Context:** Andreas found the fight panel cluttered: a dozen identical buttons, with attacks, defence and everything else looking the same. He also found the jump between the open book and the fight layout jarring.

**Decision:**
- `Button` gets an optional `group`: `"attack"`, `"defend"` or `""` (anything else). The ruleset decides which is which; the engine only sorts by it and styles it. A ruleset that sets no group shows its buttons as before, in one list with no headings.
- The fight panel lists the groups in order under small headings: Attacks (red edge, red tint), Defence (lapis edge and text), Other moves (quiet tinted chips with no edge). Every button keeps the same shape (D-190).
- d20 groups attack, shoot, topple, weak spot, disarm and grapple as attacks, and move away, dash away, crouch and break free as defence. d20_dr groups its attacks and break free the same way.
- Page changes into the play page use a cross-document view transition: the left page and the fight panel move and fade instead of jumping. Other pages don't animate; reduced motion turns it off.

**Why:** Grouping is a rules question (what counts as an attack), so it belongs to the ruleset, not to the web code (golden rule 2). One optional field is the smallest change that lets the screen tell the kinds apart.

**Status:** accepted

**Later (round four):** when every button in a group aims at the same single target, the group heading names it once ("Attacks on Cutpurse") and the buttons drop it; an attack button is one line with its roll at the right. Other moves have a plain edge so they read as pressable. The play heading shows the place large with the wider places small above it, as on the left page. Loot buttons drop the owner when there is only one. "Show the dice" is a small die icon. On wide screens the fight order is the one-line strip at the top of the panel.

**Later (round five):** buttons are slightly rounded rectangles (`--radius`) instead of pills, on the whole play page. The fight order strip shows full names and HP, and the one acting now is filled red with a pointer. The play heading puts the wider place and the time on one line above the place name, with little space below it. A turn's dice button sits inside its result box. Defence and other moves keep their labels on one line in an even two-column grid; a lone last button spans both columns. The loot line says "Loot from Cutpurse" when one owner has a button per thing.

**Later (round six):** on wide screens the fight order is one "Turn order" section above the buttons: "▶ Wren · 15/15 HP" per row in turn order, the one acting now in red, each row's position (moves left, distances) on a quiet line under it; the round log folds inside it. The one-line strip stays only below 80rem. Hit is red, miss and no damage are muted, damage dealt is ink. Every fight button has the same thin edge. The place description is centred, italic and small in both modes.

**Later (round seven):** the wide turn order drops HP (the rail beside it shows HP) and is one line per fighter, name left and position right. Panel rows in the d20 ruleset leave out "unhurt" and "wounded", since the HP beside them already says so. The wide fight sidebar is compact so every action fits at 1280 x 900. Result boxes share one width so the die buttons line up. A long position drops to its own right-aligned line; from three fighters the order goes under the buttons.
