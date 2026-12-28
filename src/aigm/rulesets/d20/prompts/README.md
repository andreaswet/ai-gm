# Prompt fragments of this game

`hoard.py` and `maneuvers.py` add these to the platform's prompts (D-399). The rules in `prompts/README.md`
hold here too.

| Fragment | Slots |
| --- | --- |
| `find` v1 | `item` (the special find's name in the items list), `what` (its category and what code knows of it). A fragment: code adds it to the narrator's brief while a special find the party can see has no name yet (D-134). |
| `moves` v1 | none. Code adds it below the list a foe picks from when that offers more than plain attacks (issue #409). |
| `named` v1 | `finds` (each special find here without a name, with what is still open). A fragment: code adds it to the extractor's message, with the `named_finds` field, while such a find is here (D-134). |
| `tell` v1 | `what` (what the trap lies on). A fragment: code adds it to the narrator's brief on the turn a trap's tell is first shown; the trap springs only on a later turn (D-196). |
