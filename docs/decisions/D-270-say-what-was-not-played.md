# D-270 · The game says which part of a message was not played

**Date:** 2026-12-24

**Amends:** D-222 (decide before telling), which covers moves and payments.

**Decision:**
- **Several acts in one line are asked about first.** When a typed line holds more acts than one turn plays, a pop-up opens after Send and before anything is rolled: what this turn plays, what is left out, and two buttons, Play this turn or Edit my words, with the line still in the text box. What belongs together in one go, such as walking over and talking, is one act and opens nothing. Going on uses the same reading, so the small model is paid once. Editing the line means it is read again.
- **The intent step says what it left out.** `later_acts` copies the player's own words for further acts that need a turn of their own, and `not_read` for what it can't make out. Talk, manner and ordinary acts the story can tell are never listed.
- **Code checks and adds.** Only words the player really wrote are kept, at most three parts. Another hero's action that code dropped, or could not play in a fight, is added. Orders to companions keep their own answer in the story (D-146).
- **The player sees it in their own line, with nothing added.** The skipped words are faded with a dotted underline where they stand. A tap or click opens one short line: not played, send it on its own. A screen reader reads that line with the words. Andreas turned down a first version that listed the parts under the message, because it cluttered the screen. It is read from the turn's saved intent answer, so it stays after a reload and needs no new storage.
- **The narrator is told** not to tell those parts as done or tried.

- Play-tests and the command line go on without asking.

**Why:** Andreas asked for the pop-up on 2026-12-24. A dropped part was only written to a log, so a player who wrote two acts saw one happen and had to guess about the other, or read a story that told it without its roll. Voyage+ shows its reading while the player types; ours is made by a model, so that would cost a call for each draft. Showing it with the turn costs nothing extra.

**Status:** accepted
