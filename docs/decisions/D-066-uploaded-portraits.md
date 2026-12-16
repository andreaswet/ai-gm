# D-066 · Uploaded portraits for player characters

**Date:** 2026-12-09

**Decision:**
- The player can upload, replace and remove a portrait for each player character, from the character sheet. It shows in the sheet and as a small picture on the character's name plate in the scene.
- Pictures are PNG, JPEG or WebP, at most 2 MB. Code decides the type from the file's first bytes, never from its name, and refuses anything else.
- Portraits are files in `AIGM_DATA_DIR/portraits/<campaign>/<character id>.<png|jpg|webp>`, not rows in the save file. Deleting the campaign deletes them, and creating a campaign clears any left behind under its name. An upload must leave the D-016 storage reserve free.
- Uploaded portraits join Milestone 1 as an extra, without a play-test point. AI-generated portraits stay out of the milestone (#240).

**Why:** The human asked for custom portraits on 2026-12-09 and chose to build upload now and AI drawing later. Keeping pictures out of the SQLite save avoids a schema change, which would make every existing campaign unopenable (D-034). Checking the bytes stops a renamed file from being served as an image. This rules out NPC portraits (since allowed by D-153), more picture types, and storing pictures inside the save for now.

**Status:** accepted
