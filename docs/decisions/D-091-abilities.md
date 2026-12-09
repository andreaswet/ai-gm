# D-091 · Heroic and kin abilities

**Date:** 2026-12-09

**Builds on:** D-035 (buttons), D-038 (waiting roll), D-054 (foe sheets), D-055 (creation), D-058 (fear), D-067 (companions).

**Decision:**
- **Abilities are pack data run by code.** The rules pack lists each ability under `[abilities.<name>]`: a one-line `text` in our own words, its `wp` cost (left out for none), the skills it `requires` (any one of them) and the `level` needed, `kin = true` for a kin's innate ability, and an `effect` from a fixed list that code implements. Names and wording stay in the private pack (golden rule 5); code knows only the effects. A pack without `[abilities]` plays as before.
- **The sheet keeps the names.** A character's `abilities` list holds the names; kin and the starting heroic ability come from creation (D-055) or the pack's `[character] abilities`. The starting ability waives its skill requirement; an ability learned later (D-055 / experience) must meet it. Kin abilities can't be learned.
- **Passive effects** (`max_hp`, `max_wp`, `school`) apply once, when the ability is added: Robust and Focused raise the maximum and the current value by their `amount`.
- **Using an ability.** Each use costs its WP from the user's own WP; code refuses a use without enough WP or that doesn't fit the moment, and says why. Several abilities may be used in one action, each paid. An ability is used in one of four ways:
  1. **On a roll**: the intent names it on a test or attack (`abilities`), for effects that change that roll: a boon (`boon`), no roll at all (`no_roll`), another skill (`swap_skill`, with the GM's lenient say-so), a boon and a condition (`boon_condition`).
  2. **On an attack**: named with the attack, typed or with an "Attack with …" button in the fight panel: extra damage (`extra_damage`, `unarmed_dice`), a boon (`attack_boon`) or a sneak attack (`sneak`). The book lets extra damage be chosen after the hit roll; here it is named before, and costs its WP only when the attack hits, so the player loses nothing by naming it early and the damage is rolled once.
  3. **At the defence pause**: fitting abilities appear as extra defence choices (`free_parry`, `free_dodge`, `defence_boon`, `parry_ranged`, `redirect`), or at a foe's choice of target (`guard`), or at the round's start (`keep_card`, `two_cards`).
  4. **As its own action** (`ability` action, or the Use button): effects the GM tells or narrates (`gm`, with an optional roll code makes), and fight actions (`rally_cry`, `inspire`, `frenzy`, `mark_prey`, and the attack variants). Code spends the WP and records it; the narrator is told the ability was used and must honour it.
- **Abilities panel.** An "Abilities" button next to "Character sheet" opens a drawer with current WP and each ability: name, WP cost, its line, and a Use button for those used as their own action. Use is greyed with the reason when it doesn't fit or WP is short. Passive ones have no button. Abilities that fit a roll or an attack are named with it, or show up at the defence pause. Typing "I use …" works the same.
- **Abilities waiting on unbuilt rules** (magic, journeys, falls and water, crafting with prices) stay on the sheet and in the drawer, greyed with "needs …", until their rule exists. Each such rule's group builds its ability's effect.
- **NPCs hold abilities too.** Foe sheets, people sheets and companions can list ability names and have WP. Code uses an NPC's fitting ability on its own when the NPC has the WP: extra damage after its hit, a free parry or dodge when its own reaction is spent, a boon on its attack. One use per trigger, and code never spends below 0 WP. Abilities the GM tells (`gm`) are the AI's to narrate for NPCs, as for companions (D-067). Monsters' own special rules stay in their attack tables (D-054).

**Why:** All 48 heroic abilities and the kins' innate abilities are in the first version (agreed 2026-12-05). Keeping only effects in code lets the private pack carry the book's names and wording and keeps rules in code (golden rules 1, 2, 5). Naming abilities with the roll or attack and reusing the defence pause puts them where the agreed panel said they would be, without a new pause. Letting code use NPC abilities avoids an extra AI call per fight turn.

**Status:** accepted
