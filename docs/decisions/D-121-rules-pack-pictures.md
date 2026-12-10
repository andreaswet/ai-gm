# D-121 · Pictures in a rules pack, matched to creator options by name

**Date:** 2026-12-10

**Decision:**
- A rules pack may hold a `pictures` folder beside `rules.toml`. Each picture is a PNG, JPEG, GIF or WebP file whose name is lower-case letters, digits and hyphens, for example `pictures/hunting-fishing.webp`.
- The character creator shows a picture for an option when the pack has a file named after the option: the option's name in lower case, with every run of other characters turned into one hyphen (`Hunting & Fishing` becomes `hunting-fishing`). `<name>.<type>` is the large picture on the detail page. `<name>-card.<type>` is the small picture on the option's card; without it the card shows the top of the large picture. An option without a picture keeps its large initial, and so does one whose file fails to load.
- Nothing is added to `rules.toml` or to the `Ruleset` protocol. The match is by name, done by the session and web layers, so it works for every ruleset that reads a rules pack, and the core still knows no ruleset (golden rule 2).
- The web app serves a pack's pictures only to signed-in players of a campaign that uses the pack, with the same checks as setting pack pictures: a plain file name, a known type whose first bytes fit, no symbolic links.
- Pictures stay in packs, off GitHub (golden rule 5). The repo's tests write a few bytes with a PNG header instead of a real picture.

**Why:** Andreas wants pictures in the creator, as in his reference images (issue #475). Matching by name means he only drops files into the pack: no table of file names to keep in step with the rules, and no new field on `CreationOption`. Two options with the same name in different steps share a picture; that is accepted for now. This rules out pictures made or picked by a model, and pictures stored in the repo.

**Not decided here (for later):** uploading a rules pack, with its pictures, from the web app; pictures elsewhere, such as the character sheet or the People tab.

**Status:** accepted
