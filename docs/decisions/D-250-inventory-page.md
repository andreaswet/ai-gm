# D-250 · A full-screen Inventory page, where the ruleset knows the body

**Date:** 2026-12-23

**Amends:** D-175 (items are the sheet's Items tab). That stays for rulesets without this page, such as Dragonbane.

**Decision:** Andreas asked for a dedicated, full-screen inventory for Pirate Borg, inspired by Avowed and Divinity: Original Sin 2.
- **A page of its own.** A ruleset that can say what sits on the body gives a `gear_page`. The campaign then has an Inventory tab, and the sheet no longer repeats items. The screen knows no game: places, groups, numbers and buttons all come from the ruleset.
- **One look.** What is worn is on the left, on a ship's figurehead that wears it. The whole pack is in the middle, as pictures with names. The chosen thing is on the right, with how it compares to what is worn now.
- **The places are the rules' own.** d20_dr has a head, a chest and a hand, because its rules have a hat, clothes or armor, and a weapon. No boots, rings or belts are drawn for show.
- **Moving things costs no turn.** Wearing, putting away, giving and dropping are decided by code, call no model and roll no dice. They are kept with the latest turn, as stretches sailed are (D-238), and the narrator meets them in the changed sheet on the next turn. Undo takes back the last one. Undoing a turn, or a stretch sailed, takes back what was moved after it.
- **In a fight it is the hero's action.** Only a weapon or a hat can change then, and it plays the turn. Armor, gifts and dropping wait until the fight is over.
- **Taking armor off repairs nothing.** The lost tiers are kept with the armor (`item_wear`) in the pack, and go with it when it is given, dropped or picked up. A gun out of the hand keeps how ready it is the same way, so a loaded gun is still loaded in someone else's hand.
- **Pictures by word, not by item.** A thing's picture is found from the words in its name (`web/item_art.py`), so what the story invents has one too, and no published list is in the repo. The pictures were modelled and rendered for this project. The figure's body and coat start from MakeHuman's free (CC0) models; nothing comes from another game.
- **Made to be re-dressed.** The colours and cloth are tokens, and the pictures are one folder. The figure is a stack of pictures in one element, which a 3D hero can take over later.

**Why:** A hero's things were a list behind a sheet tab: hard to scan, with nothing to compare and no way to hand a thing over except by writing it. This rules out: a grid of unnamed icons, slots the rules don't have, moving things in the browser and telling the server afterwards, and pictures copied from other games.

**Status:** accepted; amended by D-361
