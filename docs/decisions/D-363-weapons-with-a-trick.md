# D-363 · Weapons with a trick, and conditions that hurt

**Date:** 2026-12-25

**Builds on:** D-122 (code reads the numbers a pack gives), D-236 (moving on a fight board), D-254 (the chance shown is the roll made). For issue #1160.

**Decision:** A `d20_dr` pack says what is special about a weapon in fields that code reads: armor counts a tier lower, more damage on a critical hit, something that befalls the target on the lowest number of the damage die, another ability to attack with, an easier shot up close, and a throw. A condition can take HP and lower armor.

- **Throwing is a choice of its own.** A weapon that can be thrown gets a second button, "Throw the ...", with its own chance to hit, and a player who writes that they throw it does. An attack never turns into a throw by itself, because the hero loses the weapon from the hand.
- **A thrown weapon leaves the hand**, hit or miss, and goes back to what they carry. Taking it up again costs a turn, like any other weapon. Code doesn't track where it lies. A fumble loses it, as with any weapon. A thing that goes from hand to pack no longer shows as an item gained.
- **A DR on a weapon is the rulebook's number against an ordinary foe.** Someone harder or easier to hit stays that much harder or easier.
- **HP go at the start of a turn:** a foe's just before it acts, the party's all at once when their side's turn begins. A condition for two rounds hurts twice, whichever side goes first. Armor doesn't help. It happens only in fights, because only fights have rounds. Each loss has a line under the turn and a card in the dice panel, so HP never go without a reason shown.
- **Extra damage on a critical hit isn't doubled.**

**Why:** These weapons were only words for the narrator, so they played like any other weapon. Golden rule 1: rules are resolved in code. This rules out telling the narrator to remember a burn or a net.

**Status:** accepted
