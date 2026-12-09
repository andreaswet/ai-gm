# D-083 · Places remember the player's crimes

**Date:** 2026-12-09

**Decision:**
- **Where it lives.** A crime is kept on the place where it happened, under `crimes`, which only code writes. Each has a number, `what` (at most 15 words), the `victim` when saved, `known_by` (character IDs or `common in <place ID>`, as D-070's secrets) and a `status`: suspected, wanted or settled.
- **How it changes.** The extractor reports `crimes` (with `seen_by`, or "nobody", and `guard` when a guard saw it), `crimes_told` (someone was told, or it became common talk; `guard` when a guard was told) and `crimes_settled` (with a one-line reason). Code checks the place, the people and the word limits. A crime a guard saw or was told about becomes wanted. A crime changes once a turn, and a settled one stays settled.
- **What the narrator sees.** When the player is in the place or inside it, the brief lists its wanted crimes and the ones that are common talk there. Under each present person, People here lists the open crimes they know about. A crime seen by nobody is listed nowhere. A witness may still lie or keep quiet in character.
- **Story only.** No dice change. How a victim feels stays with D-067's acts.

**Why:** Andreas wants a town and its guards to remember the player's crimes, not only the person harmed (issue 306). Keeping them on the place stops a theft from 20 turns ago fading from memory (golden rule 7).

**Status:** accepted
