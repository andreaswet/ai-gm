# D-033 · Make it a game first: combat, an opening, and a 60-turn check

**Date:** 2026-12-04

**Amends:** D-032 (order of work only), D-027 (default stats for characters who fight) and Milestone 1 (point 4, new point 11; reopens the list D-032 closed at 10).

**Decision:**
- **Simple combat.** The world can hurt the player, decided by code, never by the AI:
  - **One exchange per turn.** No turn order and no separate combat mode. The player acts, then each enemy fighting them gets one attack back, unless the player's action took that enemy out or got the player away.
  - **Enemies come from the story.** The AI brings in enemies when the scene makes it likely, like any other character. There are no random encounter tables.
  - **Who attacks, in words.** The AI names the present characters fighting the player this turn and, the first time each one fights, how dangerous it is: `weak`, `normal` or `tough` (like the odds in D-027). The AI never picks numbers.
  - **Each enemy has its own numbers, set once.** The first time a character fights, the ruleset gives it its own HP and damage and saves them on that character:
    - **From the danger word:** the ruleset rolls the HP within the word's range, with seeded dice, so two enemies of the same kind can differ.
    - **From a rules pack (D-024):** when the enemy matches a creature in the pack, the AI names the pack entry, code checks that it exists, and its stats are copied in. A pack entry gives a fixed HP or a range. Anything not in the pack uses the danger word.
    - From then on the numbers are kept by code: the AI can't re-judge a tough enemy as weak next turn, and damage carries over between turns and visits. Characters with stats already keep them. (Amends D-027's default stats for characters who fight.)
  - **Damage and defeat in code.** The ruleset rolls every attack with seeded dice and applies the damage. At 0 HP a character is down. The narrator's brief gives each attack (who, hit or miss, damage) and everyone's state after the rolls (unhurt, wounded, down), so the story matches the numbers and a downed enemy stays down.
  - **The player is defeated, not killed.** At 0 HP the player is captured, robbed or left for dead (the story decides which) and comes to with 1 HP. The campaign goes on.
  - **A way back.** Resting when no enemy is fighting the player restores HP.
  - **Fleeing** is a risky action; if it fails, the enemies get their attacks.
  - **A failed risky action outside a fight** can also cost the player, as the ruleset defines.
  - **What the player sees:** the turn's roll slip lists every attack, the player's and each enemy's, with hit or miss and the damage dealt. "In this scene" shows an HP bar with numbers for the player and for every present character who has HP.
  - Not yet: armour, weapons, initiative, death rolls. They come with the d20 ruleset.
- **New order of work.** Replaces D-032's order; D-032's rules about people still apply.
  1. **Combat in Simple d6**, including the ruleset contract change and the display, so it can be played right away. Danger words only; no pack.
  2. **The d20 ruleset** (D-024) with the same combat shape, creatures from the rules pack, and character creation from the ruleset (kin, profession, attributes), not just a name.
  3. **Opening scene.** A new campaign starts with a narrated opening: where you are, what's going on, and something to act on, built from the start place's description. A setting pack may give an `opening` hook of a line or two (for example, "a caravan arrives with a wounded guard"), and the AI writes the scene from it. Packs don't need one: without a hook, or without a setting, the AI makes up a situation that fits the start place.
  4. **Quick fixes, in one small PR:** memory search finds word forms ("goblins" finds "goblin"); the README stops claiming that plot threads are stored.
  5. **60-turn play-test.** One scripted scenario of 60 turns, including a fight. Its report shows cost per turn and errors. The human runs it once now, then once after every 5 merged PRs that change game code (docs-only PRs don't count). One run each time is enough to catch crashes and rising cost; signing off a milestone point still needs 4 of 5 runs.
  6. **Then D-032's steps:** #41, the Dragonbane setting pack, and the relationship + People tab issue.
- **Later, not in this order of work:**
  - **Character progression**, as each ruleset defines it (for the d20 ruleset: skill improvement), after the 60-turn run. No shared XP system: progression belongs to the ruleset (golden rule 2).
- **Milestone 1:**
  - Point 4 becomes: "**Rules and combat:** risky actions and enemy attacks are rolled by the Dragonbane rules, failure or a hit can hurt me, I can be defeated, and the story follows the result. I see each attack's damage and everyone's HP. I create my character with the rules."
  - New point 11: "**Opening:** a new campaign starts with a scene I can act on."
- **Working rules:**
  - No new decision unless a play-test or a played evening shows the need.
  - Don't change a decision in the same week it was made unless a play-test shows it fails.
  - Every milestone point says what the player notices.
- **Out of scope:** the wait between turns. This is a one-player personal project; it isn't worth the work now.

**Why:** A review on 2026-12-03 found that the parts that make it a game are the ones not built: nothing could hurt the player, every campaign opened on a blank page, characters had only a name, and nothing had been tested past 7 turns while the milestone asks for 60. Decisions on places and people changed four times in two days. Combat goes into Simple d6 first because it is small and playable this week, and the d20 ruleset then reuses the same shape. Each enemy's numbers are set once and kept so a fight stays consistent from turn to turn (golden rule 7); rolled HP keeps fights from being predictable, and pack creatures keep the published numbers (pillar 1, faithful rules). Defeat instead of death keeps a 60-turn evening going. The opening hook is optional because campaigns without a setting need an AI-written opening anyway, and existing packs have none. Progression waits because a 60-turn evening gives little room to improve, and each game handles it differently. This rules out the AI deciding harm, defeat or an enemy's numbers, random encounter tables, a shared XP system, and new decisions without play-test evidence.

**Status:** proposed
