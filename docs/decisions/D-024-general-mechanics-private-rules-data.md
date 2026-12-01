# D-024 · Dragonbane: general mechanics in the repo, rules data off GitHub

**Date:** 2026-12-01

**Decision:**
- **General ruleset in the repo.** Add a general "roll a d20 equal to or under a skill" ruleset, written in our own words: attributes, skills, boons and banes (roll two d20 and keep the better or worse; they cancel each other), a natural 1 and a natural 20 as special results, damage dice, HP and WP, and conditions. No book text, and no Dragonbane name in code or docs.
- **Rules data pack off GitHub.** Everything setting- or product-specific (skill list, weapons, armour, monsters, later spells and abilities) is a **rules data pack**: a data file or folder the general ruleset loads. Packs load from a folder under `AIGM_DATA_DIR` (the Fly volume in production). The Dragonbane pack lives only on the human's computer and the volume, never on GitHub. The human makes it locally from their own book, with AI help if wanted.
- **Sample pack in the repo.** A small made-up pack in the same format is used by tests and the play-test button (D-023).
- **Campaigns record their ruleset and pack**, so resume and replay (D-011) use the same rules.
- Golden rule 5 is unchanged. This replaces the earlier plan for separate private ruleset repos (closed #33–#36).

**Why:** The milestone "Playable evening" uses Dragonbane rules. If the whole ruleset stayed on the human's computer, agents couldn't build or test it, and neither could the play-test button. Game mechanics aren't book text, so they can live in the repo in our own words. The product-specific content stays off GitHub. It also keeps the engine rules-agnostic: another d20 roll-under game is a new data pack, not new code.
**Status:** accepted
