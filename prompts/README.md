# Versioned prompts

From the repository root, run `pip install -e .` to make the prompt files
available to the loader when working from source.

Load a template with `aigm.llm.load_prompt(name, version)`, then call
`.render(**slots)` for a list of system and user messages. Pass the version
as an integer, such as `1` for `narrator.v1.md`. Pass slot values as text and
serialize structured values such as the action schema to JSON first.

The first standalone `---` line divides the Markdown into system instructions
and the user message. Use `$slot` for substitutions in the user message and
`$$` for a literal dollar sign in the user message.

| Prompt | Required slots |
| --- | --- |
| `intent` v1 | `action_schema`, `actor`, `scene`, `player_input` |
| `intent` v2 | `action_schema`, `actor`, `scene`, `entities` (known entities: IDs, kinds, text attributes), `player_input` |
| `intent` v3 | same as v2; risky attempts become the ruleset's test with `odds` in words, see D-027 |
| `intent` v4 (default) | same as v2, plus `recent` (the last turn's narration); output adds `foes`, the present characters fighting the player, each with a `danger` word on its first fight, see D-033 |
| `narrator` | `player_input`, `scene`, `brief` (resolution brief), `memory` (retrieved memory); v3 marks `name` and `label` in memory, see D-025; v4 (default) narrates like a game master at the table, and memory always ends with the last two turns' narration, see D-026 |
| `extractor` v1 | `scene`, `entities`, `narration` |
| `extractor` v2 | same as v1; output adds a `scene` object (`location`, `arrived`, `left`), see D-019 |
| `extractor` v3 | same as v1; `scene` must include `came_along` (present characters who move with the player); new entities need a `name`, see D-021 |
| `extractor` v4 | same as v1; new characters and places need a `label`, and a `name` only when the narration gives one, see D-025 |
| `extractor` v5 | same as v4, with the four entity kinds, place hierarchy, and notable details from D-029 |
| `extractor` v6 | same as v5, with `arrived` limited to new people with the player at the end of the narration |
| `extractor` v7 (default) | same as v6, with three place scales and a short description for every new place, see D-030 |
