# D-150 · One extractor tool every turn

**Date:** 2026-12-16

**Decision:** The extractor gets the same answer format (tool schema) on every turn. It holds
the optional fields too (bond acts, named finds, law, plan, focus, errands, freed, rumors),
each marked "leave this out unless the message lists it under fields open this turn". The
end of the extractor's message lists the fields open this turn. A field whose allowed values
change by turn (plan moves, the rumor on offer) is spelled out there in full. Code drops any
optional field that wasn't open, so the rest of the pipeline sees what it saw before.

**Why:** The provider caches the start of a request: tools first, then the system prompt.
Adding or removing a field changed the tool, which threw away the cached extractor prompt
(about 8k tokens) and wrote it again at double the input price, on most turns. A play-test
turn paid $0.057 for the extractor, about two thirds of the whole turn. This rules out
adding a field to the extractor's tool only on some turns: open it in the message instead.

**Status:** accepted
