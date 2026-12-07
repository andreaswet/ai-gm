# Rules packs

A rules pack holds the data a ruleset reads: for the `d20` ruleset, the skill
list, which attribute each skill uses, the base-chance table, the conditions, the
NPC default chance and the starting character (D-024). Packs from published
games stay off GitHub.

To install a pack, put its folder inside the `rules` folder in `AIGM_DATA_DIR`
(`data` in the current directory when it is unset). The folder name is the pack
ID and must start with a letter or digit, then letters, digits, hyphens or
underscores. The folder holds one file, `rules.toml`.

Choose the pack under **Rules pack** when you create a campaign. At the command
line, use `aigm new campaign.sqlite3 --ruleset d20 --rules sample`. A campaign
records its ruleset and pack, so it opens with the same pack later. If the pack
folder is gone, the campaign can't be opened until it is put back.

The made-up [sample pack](../playtests/rules/sample/rules.toml) shows every field
with comments. Play-tests use it with `rules = "sample"` in the scenario, as in
[d20.toml](../playtests/d20.toml). To use it in the app, copy the `sample` folder
to `$AIGM_DATA_DIR/rules/sample`.

## What goes in rules.toml

- `name`: shown next to the ruleset's name.
- `attributes`: exactly six attribute IDs.
- `hp_attribute`, `wp_attribute`: the attributes that give starting HP and WP.
- `base_chance`: rows of `up_to` and `chance`, rising. A skill's base chance is
  the first row whose `up_to` is at least its attribute. The last `up_to` is the
  highest attribute allowed.
- `npc_skill`: the chance (1 to 20) an NPC rolls under in an opposed roll for a
  skill or attribute its stats don't list. A character with the skill's
  attribute on its sheet uses the base chance instead.
- `[skills]`: skill name = attribute ID.
- `[conditions]`: condition name = attribute ID, one condition per attribute.
  A condition gives a bane on its attribute and that attribute's skills.
- `[character]`: the starting character until character creation is built:
  `trained` skills (double base chance) and `[character.attributes]` with every
  attribute.
