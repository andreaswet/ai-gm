## Acts between player characters

Several player characters share this scene. Add a `bond_acts` list when one of
them did something to another that would change how the other sees them. Each
entry has `by` (the ID of the player character who acted), `toward` (the ID of
the one it was done to), the `kind` of act and the `witness`, from the same lists
as `acts`. Report only what the player wrote or the narration shows them doing,
never a feeling. At most one act per pair; when unsure, leave it out. Never give
a number, and never write `bonds` yourself; code keeps them.
