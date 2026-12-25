# D-324 · Major assets start from real references

**Date:** 2026-12-24

**Builds on:** D-322 (true shapes, painted surfaces, real light), D-323 (the graphics phases) and D-235 (models and pictures stay off GitHub).

**Decision:** Before anyone builds a new major asset for the pirate game, they study the real thing. That covers buildings, ships, plants, weapons, furniture, terrain and other objects the player will look at closely. Andreas's seven steps, 24 December 2026:
1. **Gather** real references where they exist: photos, museum pieces, plans, and drawings from the time.
2. **Study** how the thing was built, its proportions and materials, and what was used in the Caribbean around 1690 to 1720.
3. **Let the real thing settle** what a concept picture leaves out or gets wrong.
4. **Build it as real geometry** with fitting materials.
5. **Compare it with its references** from several sides.
6. **Judge it close up and at playing distance.**
7. **Improve it** until it reaches the quality of the benchmark harbour (D-323).

**What wins when two sources disagree:** the reference decides shape, size and construction. D-322 decides how the surface is painted. The setting decides what is supernatural or out of its time. An asset that leaves history on purpose says so in its notes.

**The reference library** is `reference-library/` in the project files, not in this repository. Each kind of thing has a study sheet with sizes, construction and common mistakes. `sources.csv` lists each picture with its maker, licence and link.
- **Stored:** pictures that are public domain, CC0, CC BY or CC BY-SA. Anything else is only linked.
- **Used in the game:** nothing by default. Shapes and textures are our own work. Only a public domain or CC0 picture may become part of a texture. Art from published games may be looked at for mood, but no model or texture copies it.
- New pictures are added with their source in the same step, never later.

**Concept pictures are a help, never a condition.** `CONCEPT_ART_REQUESTS.md` in the same folder is the one list of pictures Andreas may make when it suits them. Each request has a name, the reason, the views, a finished prompt and a priority. Related requests are grouped, and ordinary objects are not on the list. Nobody waits for a picture or asks Andreas to approve routine artistic choices. A picture that arrives later is used in the next round of that asset.

**Why:** Andreas asked for this after seeing the benchmark harbour. Generated pictures look convincing but often get construction wrong, such as rigging that holds nothing or palms with leaves in the wrong places, and a 3D model has to answer what the picture hides. One shared library saves each thread from doing the same search, and the licence list keeps other people's work out of the game. This rules out modelling a major asset from a generated picture alone, pictures without a known source, and work that stops until a concept picture arrives.

**Status:** accepted; extended by D-386 (every 3D asset, 3D scans, textures from Poly Haven)
