# D-026 · Narrator style: a game master at the table

**Date:** 2026-12-02

**Decision:**
- **Narrator v4** (`prompts/narrator.v4.md`) narrates like a good game master at the table. It keeps everything in v3 (D-022, D-025) and adds:
  - **Voice:** second person, present tense. The player character is always "you", never their name or "he", "she" or "they". Other characters may say the name in dialogue.
  - **Brevity:** plain, concrete language. The one to three most notable details, and the rest is left to the player's imagination; they can ask for more. Turns are usually 80–200 words. Arrivals, looking around and big moments may run longer.
  - **No repetition:** memory is for facts, not wording. No sentence or stock phrase is reused from an earlier turn. While the player stays in one place, only what's new or changed is described. Arriving somewhere, including somewhere visited before, or looking around gets a fresh description.
  - **Who acts:** only characters in the current scene act or speak. Newcomers arrive on the page, and only when the player's action or the scene makes it likely. The narrator never speaks, decides or feels for the player, and doesn't quote the player's words; it sums them up briefly if they matter.
  - **Situations, not a plot:** characters who matter want something and act on it. The want is shown through action or speech, never stated, and not restated once memory shows it. Background figures need none. The narrator never steers toward an outcome; the player's choices and the dice decide.
  - **Answer first, end on a hook:** narration opens with the result of the player's action and ends with something concrete to act on, never a question (D-022 stands). A truly unclear action gets a description of the choices in front of the player instead of a guess.
- **Dialogue format:** each spoken line is its own paragraph, `Speaker (manner): "Words."`, with the manner optional. The speaker is the proper name, or the label with a capital letter if there is no name yet ("The smith"). The UI may render these as dialogue blocks. Any paragraph that doesn't match is shown as ordinary prose.
- **Recent turns:** the narrator's memory always includes the last one or two turns' narration, so it can see what it just wrote. Before this, it saw only old turns that keyword search happened to find.
- **Amends D-015:** once play has shown what a character wants, the keeper keeps that want in the character's description. It is a lasting fact about them. Passing plans are still not recorded.
- **Measured in code (golden rule 7):** the play-test runner checks every turn for length, the player's name in narration, a closing question, sentences repeated from earlier turns, and speakers who aren't in the scene. v4 becomes the default only if it beats v3 on these checks without losing any state checks. If a problem persists, the next fix goes in code (for example, a structured reply format for dialogue), not in more prompt text.
- **Not yet:** tone and flavour come later with the ruleset or lore pack.

**Why:** Hand and scripted play-tests showed the narrator switching out of "you" (about 20 slips in 45 turns), averaging about 230 words a turn, repeating stock details, speaking for the player, and giving the book theme no way to tell who is speaking. The goal is the feel of a tabletop game with a human game master (Milestone 1, point 5). This rules out a fixed plot, novel-style prose, and narration that asks the player a closing question.

**Status:** proposed
