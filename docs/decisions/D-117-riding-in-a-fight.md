# D-117 · Riding in a fight

**Date:** 2026-12-10

**Builds on:** D-035 (the AI as GM picks a foe's target), D-045 (foe target picks), issue #373 (mounts as items).

**Decision:**
- **Mounts stay items** (issue #373). Riding one is a field on the rider (`riding`); its HP, when hurt, is kept on the rider too (`mount_hp`). A mount is not a fighter with its own card.
- **Getting on or off is an action in a fight** (`ride`). Only a `trained` mount can be ridden in a fight.
- **The rider** moves with the mount's movement, attacks with the lower of the riding skill and the weapon skill, and dodges and breaks away from melee with the riding skill. Without the pack's saddle these rolls get a bane. A lance needs a trained mount.
- **Foes:** a humanoid foe's target pick offers the rider's mount as well as the rider; a blow on the mount rolls the foe's attack and its weapon damage, with no parry or dodge. At 0 HP the mount dies, is taken off the rider's items, and throws the rider prone. A melee attack from the ground on a rider has a bane.
- **Healing:** a rest heals the rider's mounts as it does a player character: a die on a stretch, all on a shift.
- **Saddle bags** add rows on an animal, at most two bags an animal.
- **Riding outside fights** stays a plain Riding test the GM calls for a hard move; riding slowly needs none.

**Why:** Book pp. 44 and 78 give fixed rules for riders, mounts and lances (golden rule 1). Keeping the mount on the rider avoids a second fighter per rider in the turn order, which the book doesn't give a mount.

**Status:** proposed
