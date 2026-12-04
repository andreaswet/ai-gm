# D-034 · Old campaigns aren't kept, and campaigns can be deleted

**Date:** 2026-12-04

**Amends:** D-033 (order of work: its step 4 quick fixes move up, before step 2).

**Decision:**
- **Old campaigns aren't supported.** Code that exists only so campaigns saved under earlier versions still open, display or replay is removed. A campaign made before the cleanup may fail to open; the human deletes those.
- **From now on, keeping old saves is a choice, not a default.** A change that breaks existing campaigns says so in its PR, and needs no compatibility code unless its issue asks for it. This holds until the human says campaigns must be kept again (for example, once a long campaign is worth keeping).
- **A campaign can be deleted** from the Campaigns page, after a confirmation step, because it can't be undone. Deleting removes the campaign's save file and anything stored only for that campaign. Setting packs are never deleted with a campaign.
- **Unused parts are removed:** plot threads (never written by the game), old prompt versions (git keeps their history), and faction as an entity kind.
- **Order of work:** the delete button first, then one cleanup PR that also carries D-033's step 4 quick fixes. Then D-033 step 2 (the d20 ruleset) as the human works through the book.

**Why:** The human plays alone and doesn't need old campaigns. Compatibility code for earlier saves has piled up in the ruleset, the session, the display and the save-file setup, and every new feature had to keep it working. Removing it makes the code smaller before the d20 ruleset is built (golden rule 8). Plot threads were promised in the README but never written, so the narrator was always sent "(none)". Deleting campaigns had no button, so the Campaigns page only grew. This rules out compatibility code for old saves by default, and deleting a setting pack together with a campaign.

**Status:** proposed
