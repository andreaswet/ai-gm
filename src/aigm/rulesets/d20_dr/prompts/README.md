# The pirate game's own prompts

The rules for prompt files are in `prompts/README.md` at the top of the repository. The
prompts of the captains, nations and works explain themselves in their own files.

| Prompt | Required slots |
| --- | --- |
| `hold` v2 | `name`, `kind`, `slots` (the captured ship, its type and how many of its cargo slots are full). A fragment: code adds it to the narrator's brief while a captured ship lies at the party's side and nobody has said what it carries (D-264). v2: code may know how full she is (D-268). |
| `hold_seen` v1 | `name`, `kind`, `rides` (how deep she lies), `goods` (what she carries, once picked). A fragment: code adds it to the narrator's brief for each ship in sight with a hold; the goods stay a secret that may be hinted at (D-268). |
| `hold_aboard` v1 | `name`, `kind`, `goods`. A fragment: code adds it to the narrator's brief while a captured ship whose cargo is known lies at the party's side (D-268). |
| `hold_report` v2 | `ships` (each ship whose goods are still to pick, with its slots and what its kind tends to carry). A fragment: code adds it to the extractor's message, with a `cargo_found` field and the ruleset's list of trade goods; the ruleset checks the goods against the list and the ship's slots and refuses people as goods (D-264, D-268). v2: ships in sight too, and several at once. |
| `papers` v1 | none. A fragment: code adds it to the narrator's brief on the turn a captain's cabin is searched; it asks for what the document there says (D-268). |
| `captured` v1 | none. A fragment: code adds it to the narrator's brief on the turn the party takes a beaten ship's crew prisoner (D-290). |
| `keepsakes` v1 | `who` (each beaten person here with a personal item that has no name yet). A fragment: code adds it to the narrator's brief once the fight is over (D-291). |
| `keepsakes_report` v1 | `who`. A fragment: code adds it to the extractor's message for the same people, with a `keepsakes` field; the ruleset refuses money, gear, relics, powers and people (D-291). |
| `let_go` v1 | `ships`. A fragment: code adds it to the extractor's message while ships that hunt the party lie alongside, with a `let_go` field; the ruleset takes only those (D-298). |
| `sailed` v3 | `lines` (what the party sailed since the last turn, one line a passage, with what was met). A fragment: code adds it to the narrator's brief when the ship sailed on the Map tab between two turns (D-238). |
