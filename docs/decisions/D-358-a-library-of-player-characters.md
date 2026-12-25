# D-358 · A library of player characters, kept apart from the campaigns

**Date:** 2026-12-25

**Builds on:** D-066 (uploaded portraits), D-276 (an optional creator page for every ruleset), D-348 (the light copy of a character for the browser).

**Decision:**
- **The game keeps a library of player character models.** The player browses it when making a new character, for ideas or to pick one, and can always make a new look instead.
- **Every player character model that is made goes into the library by itself.** It stays when its hero dies or its campaign is deleted, and can be picked again. Only the player removes one.
- **A look belongs to the library, never to a campaign.** Looks live in `AIGM_DATA_DIR/looks/<look id>/`, beside the campaigns and the packs. A character holds only the look's ID, so several characters may share one.
- **Player characters only.** People met in the story, monsters and things stay out.
- **A look is only a look:** a portrait, a model once there is one, a group to filter by, and a few words on what is seen. It has no name, class, numbers, gear, past or personality. Those are the player's, and the GM never assumes them.
- **The portrait stands in until the model exists,** in the same frame, so nothing moves on the page when the model arrives. A portrait the player uploads for one hero lies over the look and leaves the library as it is.
- **The picker is one optional creator page** for every ruleset, shown only when the library has looks for that game. "No look" is the first card and is chosen from the start. Filters appear once there are enough looks to need them.
- **The library in the game holds the light copy (D-348).** The full model and its recipe stay in the project files with the other 3D work.

**Built in this order:** the library and the picker with portraits (#1149), turning a model in the picker (#1170), and saving a newly made model by itself (#1171).

**Why:** Andreas said on 2026-12-25: "Eventually, I want a library of PC models to browse when creating a new character", "This way, generated 3D models don't instantly get lost or something" and "PC models only though". Earlier that day we tried heroes with a finished past, and a hero with a set class and gear; both were dropped, because "only the look is set". This rules out keeping models in a campaign's folder or in a rules pack, where they would go with a deleted campaign or a replaced pack.

**Status:** accepted
