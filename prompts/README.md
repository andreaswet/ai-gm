# Versioned prompts

From the repository root, run `pip install -e .` to make the prompt files
available to the loader when working from source.

Load a template with `aigm.llm.load_prompt(name, version)`, then call
`.render(**slots)` for a list of system and user messages. Pass the version
as an integer, such as `4` for `narrator.v4.md`. Pass slot values as text and
serialize structured values such as the action schema to JSON first.

The first standalone `---` line divides the Markdown into system instructions
and the user message. Use `$slot` for substitutions in the user message and
`$$` for a literal dollar sign in the user message.

Only the version each role loads is kept; git has the history of earlier ones
(D-034). Add a new version instead of editing a prompt in place (D-009).

| Prompt | Required slots |
| --- | --- |
| `intent` v11 | `action_schema`, `actor`, `scene`, `entities` (known entities: IDs, kinds, text attributes), `recent` (the last turn's narration), `people` (under each named person present: last turn's mind line, what they know of the player, their own sheet and the secrets they hold, D-070), `player_input`. Also writes `minds`: one `mind` line (at most 25 words) and `stance` per named person present (D-070). Risky attempts become the ruleset's test with `odds` in words (D-027), or with the other choices the action schema describes, such as reasons for boons and banes, an opponent and a helper (D-037); the output adds `foes`, the present characters fighting the player, each with a `danger` word, a `creature` word and, when the action schema lists `foe_kinds`, a `kind` on its first fight (D-033, D-049, D-054), `also`, the other player characters' actions in the same message, in written order, and `surprise`, the characters who attack by surprise as a fight begins, all on one side (D-047). Judges when no roll is due: one roll per goal outside fights, hiding only when someone could notice, no roll for an unbelievable lie, an unreasonable request or a search of the right spot (D-052). |
| `narrator` v7 | `player_input`, `scene`, `brief` (resolution brief), `people` (under each named person present: this turn's mind line, what they know of the player, their own sheet and the secrets they hold; a person acts only on what is listed under them, D-070), `memory` (retrieved memory, with `name` and `label` marked, D-025, always ending with the last two turns' narration, D-026). Narrates like a game master at the table; quoted player words are used exactly (D-036). A failure leaves a way forward, a successful knowledge roll gives a useful fact, and a no-roll retry, unbelievable lie or unreasonable request fails (D-052). |
| `extractor` v12 | `player_input` (to tell whether the player founded a faction, D-059), `scene`, `entities` (full records for the scene, its places and memory search hits; every other entity as a short line, D-032), `narration`. Keeps each non-player character's `description` and hidden `notes`, rewritten with `set` only on a lasting change, and recognises returning characters (D-032). Adds a `faction` only when the player's input founds and names it, and keeps its `description` and `members` (D-059). Proposes new entities of three kinds (character, place, item; D-029, D-032), each character and place with a `label` and a `name` only when the narration gives one (D-025), places with a scale and a short description (D-030), and a `scene` object with `location`, `arrived`, `left` and the required `came_along` (D-019, D-021). Reports `knows` (met, introduced, heard, with a `first_meeting` word the first time) and `told` (a secret told to a character or common in a place) for code to keep (D-070), and `acts`: the kind of act and the witness, which code prices into a relationship score (D-067). |
| `judge` v1 | `scene`, `player_input`, `question` (the ruleset's `judge` question), `option` (the picked option's label), `answer` (the player's text). The intent model, as GM, judges the player's answer at a waiting roll and returns `accept` and `reason` (D-038). |
| `foe` v2 | `scene`, `foe` (the foe's name), `targets` (one `ID: name` line per player character in reach, the default first), `waits` (one `wait:ID: name` line per character the foe may let go first, D-049), `log` (the round so far, D-043). The intent model, as GM, picks whom the foe attacks or whom it waits for, and returns `target`, one of the IDs or `wait:` choices (D-045, D-049). |
| `anthropic-respond` v1 | none: appended to the system prompt when Anthropic can't force the tool call (D-017). |
| `sheet` v1 | `person` (the character's record), `seed` (the personality type and the ruleset's picks, such as kin and profession), `setting` (the person's place chain with descriptions, and one line per saved person and faction there), `narration`. The extractor model writes a step 1 people sheet; code checks every field, its word limit and the `roots` IDs (D-068). |
| `sheet_more` v1 | `person` (the record with its sheet), `characters` (every other saved character, ID and name), `narration`. The extractor model adds step 2: `trusted`, `teaches`, `likes`, `dislikes` and a `link` to another character (D-068). |
| `foe_choice` v2 | `scene`, `foe`, `question`, `options` (one option ID and label per line), and `log` (the round so far). The GM returns the ID of an offered combat choice as `target`. |
