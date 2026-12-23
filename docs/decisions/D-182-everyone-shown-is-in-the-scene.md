# D-182 · Everyone the narration shows is put in the scene by code

**Date:** 2026-12-17

**Decision:** Any person or creature the narration shows with the player must be a character in the scene before the player acts again. The extractor's scene report has a required `shown` list: every being the narration shows with the player when it ends, named or not, each as an ID (existing, or one it creates), a short `label` and a `count`. Code puts each one in the scene. When the extractor named a being but didn't create it, code creates it from the label. A `count` above 1 stands for a group of alike unnamed beings ("four robed figures"): code makes that many characters, `<id>`, `<id>_2` and on, with the same label. The dead, the player characters, places, and anyone the same report says left stay out. A setting place's waiting foes (D-180) are matched against beings made this way, as against the extractor's own.

**Why:** Andreas asked for it after the Fiendish Altar play-test (issue #725). Who is present is game state kept by code (golden rule 7). Until now, a being entered the scene only if the extractor chose to create it and list it as arrived, which it did reliably only for named people. Unnamed figures and groups the narrator described couldn't be talked to or attacked ("I couldn't resolve that action"). This rules out leaving presence to the extractor's judgement.

**Status:** accepted
