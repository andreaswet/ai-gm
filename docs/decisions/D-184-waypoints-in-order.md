# D-184 · A mission's waypoints are reached in order

**Date:** 2026-12-17

**Amends:** D-179 (it left out a set path order) and D-167 (new places in a region).

**Decision:** A setting place may say `path = { after = "<place>", unknown = N }`. Code then lets the party into that place only after it has stood at `after`, and after that at `N` places the pack doesn't describe (the waypoints the patron can't see, made in play from the region's new-place table). The campaign record keeps a `trail`: each place the party has stood at, in the order it first got there, written by code at the end of each turn; the place the party stands at counts even before it is saved, so a campaign that starts at a waypoint can go on. The trail holds each place once, so it never needs trimming. A move that would skip a waypoint is refused, whether it comes from the rules or from the extractor. A place on the trail stays open, so the party can always go back. While the party is on a stretch of the path, the intent model and the narrator are told what comes next (the `path` prompt fragment): how many unknown waypoints are left before the next known one, or its name. Packs without `path` work as before and keep no trail.

**Why:** The solo booklet has the hero go through each mission's waypoints in the order given and resolve each before the next, and in play the AI let the hero walk from the hub straight to a mission's last room. Golden rule 7: code keeps the order, not the narrator's memory. Counting places made in play is the smallest way to make the unknown waypoints real without writing them into the pack. Rules out: unknown waypoints written as pack places, and a path order kept only in place notes.

**Status:** accepted
