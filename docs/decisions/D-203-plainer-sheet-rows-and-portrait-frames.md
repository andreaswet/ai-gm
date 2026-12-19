# D-203 · Plainer sheet rows and portrait frames

**Date:** 2026-12-19

**Amends:** D-157 (point 3, "label-and-value rows with dotted leaders") and D-190 ("party portraits ... in a gilt double frame").

**Decision:**
- **No dotted leaders.** Character sheet rows show the label on the left and the value on the right with no dotted line between them. The thin rule under each row guides the eye across.
- **Smaller text where words don't fit.** In the two narrow skill columns on a phone, labels and values are 0.875rem, and a label breaks between words rather than with a hyphen, so names like "Hunting & Fishing" usually fit on one line and the value stays on the label's line. A single word too long for the column still wraps, so nothing runs into the value. This is the one exception to the ui-guide rule "not shrink the text".
- **One gilt frame on play-screen portraits.** Party and cast portraits keep their 2px gilt border and drop shadow, but lose the cream ring and the second gold ring outside it. A picked hero gets a thicker (4px) red frame instead of an outer ring, so nothing sits outside the box to be clipped; a foe shows by its frame colour and its "Foe" tag.

**Why:** The human found the dotted lines ugly, and on a phone they ran into hyphen-broken skill names ("Hunting & Fish- ing") with a stray dot beside the value. The outer rings on the portraits were clipped by the page on a phone, leaving a cream outline and a curved gold edge on one side only, and the human asked for both to go.

**Status:** accepted
