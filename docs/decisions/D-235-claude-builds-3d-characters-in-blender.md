# D-235 · Claude builds the 3D characters in Blender from pictures

**Date:** 2026-12-23

**Amends:** D-230's recommendation "Character art is a kit". Where they differ, D-235 wins. Draft PR #908 proposed another kit with models from paid 3D services; it was never merged, and this decision replaces it.

**Decision:**
- **Every setting's fighters are 3D models that Claude builds with Blender scripts.** Dragonbane's are built from full-body front and back pictures. The Dark Caribbean's people start from free MakeHuman bodies, and its monsters are built from pictures. A character may have a unique model. No paid 3D service is needed.
- **The script is the master copy.** What is kept is the script and the pictures it reads. A new coat or a lost hand is a small change and a rebuild. The model file is only its output.
- **Skeletons and moves are shared.** Each body plan has one skeleton, and every two-legged character uses the same bones. Each setting has its own set of moves on them: lively in Dragonbane, heavy in the Dark Caribbean.
- **Each setting keeps its own look.** Colours, shading and light belong to the setting. Cel shading, if Andreas picks it after the test, is for Dragonbane only.
- **Textures hold colour, not light.** Shadows painted in the source picture are taken out of the texture, because the game's own light adds them. Edges between colours stay sharp, and baked dark corners stay faint.
- **Limits.** At most 30,000 triangles close up, with lighter versions of 12,000 and 4,000, and at most 100 bones.
- **Two looks before a model is used.** Andreas sees the still model from the front, side, back and face before it gets moves, and the moves before it joins a pack.
- **Never during a fight.** Models are made in advance or between scenes. A flat standee cut from the portrait stands in for anyone without a model.
- **The models draw only.** Code keeps who is where, what they carry and what happens to them (golden rules 4 and 7). The AI game master never makes or changes a model.
- **Models and their pictures stay in the setting packs,** off GitHub (golden rule 5). Shared build scripts name no setting.

**Not decided here:** the final look of the Dark Caribbean's monsters, which is untested, and where the builds run, since the game server is too small for Blender.

**Why:** Andreas tried it on 2026-12-23 with a human hero, and three rounds of tests followed with a mallard, a wolfkin, a crab and code-made pirates. He found that converting illustrated characters into 3D works, that the characters stay recognisable and look like one game, and said he would commit to this direction and refine the pipeline. A paid 3D service would cost more and give one-piece models that must be remade whenever gear changes. This rules out models generated whole by an outside service, and shading painted into textures.

**Status:** superseded by D-398
