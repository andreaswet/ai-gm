# UI guide: how the game shows things to the player

Every screen change follows this guide (D-132). The `ui-ux` agent in
`.claude/agents/ui-ux.md` plans and checks changes against it, and Codex reviews
against it. It builds on D-028 (book theme), D-065, D-076 and D-155 (dice), D-074
(theme tokens), D-361 (dark only), D-166 (the admin page) and the UI critiques of
8 and 10 December.

When a rule here and a decision in `docs/decisions/` differ, the decision wins.
Then fix this guide in the same PR.

## 1. The story comes first

- The story column is the game. Every other part of the page serves it.
- Nothing floats over story text or over a button. Panels dock beside or below
  the story (D-035, D-040), never on top of it.
- One exception (D-155): right after the player sends a turn that rolled, one
  roll card with the spinning dice opens over the story. It shows one roll,
  closes on one tap or key, never opens with reduced motion and never opens on
  a plain page load, nor after a press settled without a test (D-305).
- The pop-up about a line with several acts (section 6, D-270) covers the story too. It opens
  once, as the answer to a sent line, never on a plain page load.
- The 3D fight page has no story column: there the board takes its place, and the words
  stand on panels at its edges (section 6, D-259).
- On the pirate game's play screens (D-354) the world fills the window and the story is a pane
  over its right side, about 29% wide and never under 26rem. Nothing covers the pane but a
  drawer or pop-up the player opened. The party and the bar stand on the world's edges, and
  drawers, pop-ups and the roll card open over the world, beside the pane. The player may fold
  the pane: the text field, the latest result and the latest sentence stay. It opens by itself
  only when a roll waits or the campaign has ended.
- After a result, the player reads what happened first and acts second.

## 2. Order of information

Each panel, card and sheet uses the same order, top to bottom:

1. **What just happened:** the result, damage, a changed condition.
2. **What I can do now:** the actions open to this player at this moment.
3. **Reference:** order of turns, past rolls, rules details, full lists.

Within a sheet, the fixed order is: health (HP, WP, conditions), attributes in
one row, skills, abilities, weapons, then anything else. Settings and
uploads go last. Items and coins are the sheet's Items tab (D-175). Where the ruleset
says what sits on the body, they have a page of their own instead, Inventory (D-250): what
is worn on the left, the pack in the middle, the chosen thing and its buttons on the
right. Where the ruleset gives slots (issue #582), the tab shows one line per item under its slot in the ruleset's words (such as worn, in hand, at hand, pack), then
coins; the load is in the sheet's top band. A weapon in hand or at hand carries its Take in hand or Put away button
on its row; a pack weapon row carries Take in hand behind a tap, inside the row's
details, so a long pack shows no row of buttons. In a fight pack rows have no
button: the fight panel's Pick up does it and says why it can't.
The character sheet (D-157) draws only what the ruleset's `sheet_view` gives it:
a top band, attribute boxes in one row, then the ruleset's sections. With a
party it shows one hero at a time, behind a row of name tabs. Below the boxes, the
sections, Bonds and Portrait sit behind tabs, one at a time (D-168).

## 3. Shown or folded

- **Show** what the player needs to decide this turn.
- **Fold** reference and rarely used actions behind a labelled fold that says
  how much is inside: "More actions (7)", "Not possible now (12)". On the pirate play screens what
  can't be used stays in its row, dimmed, and says why when pointed at.
- Actions that are not possible now are plain text with a short reason, inside
  their own fold. They are not disabled buttons. On the pirate play screens, a picture in a fight's
  bar that cannot be used now stays in its place, hatched, and says why in the line above the bar.
- A fold remembers nothing between turns unless the player would be annoyed to
  reopen it every turn. Say which in the PR.
- One thing in one place. Show a value once per screen: one target picker that
  all actions share, one HP bar per creature. What stands beside the mouse on the 3D fight
  board, or above the bar after a tap, may repeat a name and its HP (D-259, D-265).
- A portrait of someone the player has met opens that person's profile, a
  drawer of its own: the picture, name, role, last place, HP, what they
  remember and "What you know". It shows only what the People page shows. A companion who
  travels with the party has a profile too.
- A hero's portrait picks who acts this turn: a thicker red frame marks the pick (D-203), and a
  note above the tool row names them ("Tamsin acts"). Tapping again goes back
  to whoever the words name. On the pirate play screens, where red means only harm and foes, the
  pick is a second ring in the look's own colour, and the note shows only for a pick. Modal drawers such as this one and the Sheet may cover the
  story while open.
- With a party of two or more and no fight or waiting roll, an Orders button
  opens a drawer with one field per hero ("Send orders"). The orders go as one
  turn, one "Name: order" line each; a hero left empty does nothing (#181).

## 4. Length limits

These are limits, not targets. A screen that hits one must change its layout
(group, fold or move content), not shrink the text. One exception (D-203):
the Sheet's two skill columns on a phone use 0.875rem text, and a label
breaks between words unless one word is wider than the column.

| What | Limit |
|---|---|
| Buttons shown at once in one panel | 6. More go into groups or a "More actions (N)" fold. |
| Inner scrolling | None for 8 items or fewer. |
| One line of a list row | Name, one number, one state word. Details open on tap. |
| Choice explanation | One line per choice. |
| Button sub-line | One line. Reasons show where the button opens its targets, or in a fold for buttons pressed directly (D-287). |
| A job in the Jobs list | One line: goal, state and steps done; a pinned one adds its next step (D-287). |
| The story pane (D-354) | The latest exchange from its first line, or the last two when both fit. |
| The bar at the foot of the world (D-354) | 6 buttons, then one fold with its count. |
| Cut-off content | Never. If something can overflow, it scrolls with a visible edge, or it folds. |

On the Inventory page a tile's name keeps three lines and may then end in "…": the full name
is beside it, with the chosen thing.

Always check the **worst case**, not the usual one: 4 or more foes, 20 or more
actions, 14 skills, long names and long item notes, a party of several
characters.

## 5. Words the player reads

- Player words only. Never show internal keys or codes (`max_wp`, `kit1`,
  `new_place`), folder names, file sizes or raw field dumps.
- The "Packs and storage" page (`/admin`, D-166) is for the server's owner and
  is the one place that may show folder names, file sizes and storage figures.
- Rules words come from the ruleset or the pack, never from core or a template
  (golden rule 2). A template shows what the ruleset gives it.
- Verb first, then the target: "Attack [Marsh orc]". When every button in a fight group aims at the same one target, the group heading names it once ("Attacks on Marsh orc") and the group is labelled by that heading for screen readers (D-200).
- Each choice says in one plain line what it does and what it costs. The safe
  or usual choice looks like the default button; the risky one does not.
- Each condition or effect says what it harms: "Worn: Might rolls". By a hero's name on the
  pirate play screens stands only what it is called; the Sheet says what it does.
- Name each thing the same way on every screen.
- A button press shows in the story as a small label ("Wren · Turn 3 ·
  Attack"), not in the big italic used for typed words.
  A press in a fight that the GM has not told yet has the rules' result in plain words
  under that label, then its dice (D-253).

## 6. Desktop first

- Design for a desktop browser (D-234) and check every changed screen at
  **1440 × 900**. A phone's size or speed is never a reason to drop or shrink
  something on desktop.
- In the desktop program (D-394) the screens are drawn by Godot from the same rules, at the sizes
  of the page. Everything but the 3D world grows with the window's height from 900 pixels up, and
  the smallest window is 1280 × 720. Check every screen there at **1280 × 720**, **1440 × 900** and
  **2560 × 1440**. A button that opens today's page instead ends in "· in the browser".
- What works on a phone today stays for now. Give a changed screen one quick look
  at **390 × 844**: it opens, the story can be read, the main buttons can be
  reached. A new feature may be desktop only; the PR says so.
- The phone layout starts at `max-width: 43rem`; there the fight panel starts
  folded to one summary line after each result (D-163). From
  `min-width: 80rem` the play page is an open book, with the place, opening and people
  on the left page and the story on the right; in a fight the people stay a narrow list
  so the fight panel fits beside the story (D-190).
- The character creator's Figure page shows whole figures on one plain ground: cards on the left,
  one 2:3 frame on the right that never changes size, with its button in view (D-358). "No figure"
  comes first and is the way back. Cards show no name, since the name is the player's. Filters
  appear from 9 looks in two or more groups. Small pictures of a figure show its head, which stands near the top and in the middle.
- Buttons that open drawers sit in one row. No floating edge tabs: Dice is in the tool row
  on every screen (D-190).
- On the pirate play screens that row is the bar at the foot of the world: Sheet, Inventory, Map,
  Abilities, Jobs and the ruleset's panel, as pictures whose names show when pointed at or
  focused, and always on a touch screen. There are no tabs: People, Story, Dice, Data and Undo
  are in the menu, and Orders stands above the text field. With more than one play screen, the
  menu picks it, one choice per browser. Below 64rem the world is drawn only in a fight, and else
  the pane is the page.
- A land fight there is the same page (D-354): the 3D board fills the world, the turn order stands
  in one row at its top, and the bar holds the fight's actions, at most six pictures with the last
  one for the rest. What a picture does, its chance and its cost stand in one line above the bar
  while it is pointed at, focused or open; a finger's first tap shows the line and the second does
  it. The ring round End turn is the movement left, and the part a way pointed at would use is
  marked on it. Keys 1 to 9 press the pictures. While the figures act the bar leaves; a close shot
  shows only the die, the damage and the target's health. Each press swaps the page in place. On a
  phone the board keeps the upper half, or the left one when it lies on its side.
- In the story, a turn's rolls open from a die button inside its result box; its name for
  screen readers is "Show the dice". Result boxes share one width so the die buttons line up.
  From 80rem a fight shows one "Turn order" section (one line per fighter: name and position,
  whoever acts now in red; HP stays in the rail beside it) above the buttons, and the fight
  sidebar is compact enough that every action fits on a 1280 x 900 screen; with three or more in the fight it
  moves under the buttons so the actions stay in view. Below 80rem the order is a one-line
  strip at the top of the panel (D-200).
- Maps and boards open full-screen on a tap on a phone, except a map with the ship's panel, which
  zooms in place.
- A fight board with several floors shows them under each other, the highest first, each
  behind its own fold ("Floor 1 · 3 here"). A floor starts open when someone stands on it
  or can walk there. Heights are numbers, never a tint. The legend names only what the
  board has, and "On this map (N)" lists objects, ladders and
  the bodies of an earlier fight with their squares (#933, D-249).
- A boarding is one board with both ships on it, named after them, with up to three floors: the
  holds are the lowest (D-261).
- A fight on a square board can open as a 3D page of its own from the Board fold, in any browser
  with WebGL 2; the flat board is the fallback (D-236, D-259). There the board takes the story's place:
  words stand on opaque panels at the edges (the result top centre, the GM's telling left, the
  turn order right, the actions at the bottom), and the spinning roll card does not open. While
  a result is acted out, the action bar gives way to "Skip to the result". Every click on the
  board has a control beside it for the keyboard. Below 80rem the panels stack over and under the
  board, or stand left and right of it on a phone on its side, with the order and the telling
  shut. A tap points, with its words above the bar, and a second tap on the same thing acts
  (D-265).
- A sea fight there is the same page too (D-295, D-354). Its hexes are drawn as water seen aslant
  from above, north up, and framed on the ships, clear of the strip, the party, the bar and the
  folded story's last lines; a coast runs on past the board, a reef is pale shallows and rocks
  stand out of the foam. A ship is a picture in her own heading, on a ring with a point at her
  bow: brass for the party's, broken red with a letter or a number for an enemy. One that sails
  nowhere has her sails down. A beast is a dark shape under the water. After a round the ships
  sail to where they lie now, unless motion is reduced. The wind and where the land lies stand in
  the top left corner (D-252).
- Each hull shows once: the party's ship stands before its crew with hers, and the enemies are the
  strip at the top, nearest first, with the same letters. A word that always shows says who is
  derelict, has surrendered or lies at anchor; how far off she is, on which side and whether
  "guns bear" shows when pointed at, and so does "Fights worse: …" on the party's ship. On a
  touchscreen a tap says it in a line below the strip, as in a land fight.
- The bar has at most six actions, each a whole round, so there is no End turn: Broadside, Close
  in, Board and Ram, then Repair and Break away. Only the first two carry a number, the chance to
  hit. A line on the water runs to the ship that a press pointed at is aimed at. A click on the
  water does nothing.
- In a site with rooms the Map tab shows its plan instead of a picture (D-339): a box per room
  found, a line per way, and a dashed line ending in a ring for an unexplored way. The
  party's room has a red frame and the pin, and the room being read about is dark. Its panel
  lists the ways on. Rooms not found and hidden ways are not in the page at all. On a phone the
  plan scrolls sideways in its frame and starts at the party's room.
- On a map with a chart the Map tab is where the party sails its own ship (D-238). From 80rem the
  map and the ship's panel sit side by side, so the whole map and the main button show without
  scrolling. One main button changes its words (Set sail, Pause, Sail on, Back to the story) and
  keeps the focus. Clicks plot, also inside a vague rumor's circle, whose entry opens too (D-257),
  and where dots overlap the one whose middle is nearest is picked (D-303);
  a drag moves the map, the wheel zooms. What was sailed shows under the latest turn as "At sea",
  with earlier stretches folded; what was sailed before the first turn shows under the opening, on
  the Play and Story tabs. On a touch screen one finger drags the map when it is zoomed in, two
  fingers zoom it and a tap plots; a phone opens the map zoomed in on the ship. Points on the
  water need a mouse or a finger: they are extras, and a place's dot can be chosen with the
  keyboard.
- Other ships in sight stand in the ship's panel as "In sight (N)", nearest first: a number, a
  name, and below it how far off and in which direction, and what it is seen to do (D-248).
  Picking one plots a course that closes in on it. The same numbers mark the ships on the map,
  which opens near enough to tell them apart; markers that would overlap show as one, "×3".
  Ships that sail as one stay one marker: the list tells them apart. Only four show at once, a
  pick from under the fold among them. Any other course keeps away, so there is no button for it.
- Today's weather at sea stands last among the ship's stores ("Weather: Fog"). When a storm is
  coming the ship stops as the day begins with a line that says so and one that names both choices: shelter in a port, or sail on.
  The arrival on the course line follows the weather while the ship sails (D-251).
- The People page starts with the setting's nations, if it has any: name, one word for how
  it stands with the party, then up to five short lines, each only when true: what its standing does (D-256), the price on
  your head, its letter of marque, the silver it owes you, and whom it is at war with (D-376).
  They have no portrait and
  no profile. Groups the story names are not listed. A ship's flag is part of its name.
- The ship's hull, crew and cannons stand first, each with its most ("Hull: 14 of 30", "Crew: 9 of
  10", "Cannons: 5 of 8 · weaker broadsides"), with a few words only when a broadside is weakened. A
  boat without cannons has no such line (D-266). "Fights worse: no rum, low spirits" follows only
  when it is so, the worst reason first and without numbers (D-295). Then come the stores,
  each in days; water and food that are gone say "none, deaths in 3 days" or "none, the crew is
  dying" (D-299).
- On a ship the party serves on, two lines come before the hull: "Captain: Vex" and "May sail to:
  Thorn Landing". Without an order in the captain's home port that line says "nowhere until an
  order", and the Map tab says why the ship stays. The map offers only those ports, and its hint is
  "Choose a port the captain allows." In port the tool row keeps "Wounds" and has no "Port", since
  the captain sees to the ship. On the card of a beaten ship "Bring her in" and "Take command" stand
  last, dimmed, with whose choice it is, or that the captain is dead (D-382).
- With ships alongside and no fight they stand where a sea fight has them: along the top, and the
  party's own before her crew. The card in the story pane has "Attack", or "Board" for one that has
  given up (D-295). A ship that hunts the party says "Hunts you" under her picture; then "Break
  away" follows with the chance as its one number ("65% to escape"), the rests are gone, and the Map tab says in one sentence why it won't sail (D-298).
- The strip of a round at sea has a row per volley, in order: "Broadside: hit · 7 damage",
  "Fluyt 1's small arms: miss", "Fluyt 1: surrenders". Rows of a strip without a test stand
  under each other.
- The opening text leaves the Play tab once the party has sailed; the Story tab keeps it (D-295).
- The ship's hold stands after her stores ("Hold: 5 of 6 full · sugar 3, rum 2"), the most first.
  A ship that carries no cargo has no such line (D-264).
- A party with a price on its head sees what all nations pay together, after the ship's stores and
  before the weather ("Price on your head: 1,150 silver · hunted"). At 0 it is not shown
  (D-376).
- Before the ship leaves, the course line says how far, how long and when it arrives. When people
  who don't travel with the party are in the scene, "Who sails with you?" lists them unticked, and
  the main button says "Leave them and set sail" until all are ticked.
- When the ship arrives or something stops it, the GM tells it at once, with no button to press
  (D-242). The player lands on that turn, which shows no words of the player's, since they said
  none. A stop of the player's own tells nothing.
- In a fight a press shows its result at once. When the round ends, or something big happens,
  the GM tells it with no button to press (D-253): "The GM tells what happened…" stands under
  the result, where the passage will come, and the roll card stays open until the player
  closes it. The told presses then fold above the passage as "Step by step (N)". If the
  telling fails, the same place says so with a "Let the GM tell it" button, and nothing is
  sent again by itself.
- After a break of six hours or more, a "Last time" card sits in the story column just
  above the turn where play stopped: the story so far, then up to three accepted jobs,
  then "Play on". It scrolls with the story, never floats, and never takes focus on load
  (D-224).
- A line that starts with "?" asks the GM a question instead of playing a turn. The
  answer shows under the latest turn as "You asked the GM", in the story column, until
  the next turn; Help in the settings menu says so, not the composer (D-223, D-290).
- Words of the player's that were not played stand faded with a dotted underline in their
  own line; a tap opens one line that says why. No list and no notice (D-270).
- A typed line with more acts than one turn plays opens a small pop-up before anything is
  rolled: what is played, what is left out, "Play this turn" and "Edit my words" (D-270).
- A campaign's pages show the tabs Play, Sheet, Inventory (when the ruleset has one, D-250)
  and Map (when there is a map) and a
  cogwheel in the top bar, not the campaign's name. The cogwheel opens the settings
  menu: "All campaigns", then People and Story, then the settings (D-175). On Play,
  "Plot: Full" there opens a drawer with how hard the hidden plot pushes (D-277).
- Before a campaign's first turn a new browser gets one small card under the opening: "New
  here? A short tour shows the page.", with "Show me" and "Skip". It never takes focus and does not
  come back. "Help" in the cogwheel menu has the tour, short answers and the ruleset's words. On the Sheet a
  word with a dotted underline says what it means on a tap, in one line under the boxes (D-281).
- When the server has a developer notes store, the settings menu also has "Write a
  note" (F1 on any signed-in page). It takes a picture of the page, then opens a
  modal drawer for the note (D-188). Players without a store never see it.
- The tool row under the story starts at the left. Out of a fight the ruleset's
  panel (such as Rest) is a button there that opens a drawer; with testing mode
  on, a "Data" button opens the turn diagnostics. A panel the ruleset marks as a
  decision that is waiting (`docked`, such as a captured ship) is a card in the story pane, right
  above the text field and as wide, also when the story is folded (D-354). It has one heading, with
  Orders beside it, and at most six buttons, two to a row, then "More actions (N)". A button with
  several options, or one that is hard to take back, opens in the place of the others with "Back";
  the latter says in a sentence or two what it does and asks with a "Yes, ..." button (D-255). What can't be
  done now stands after the rest, dimmed, and its reason shows at the card's foot when it
  is pointed at, focused or tapped. The portraits pick whose buttons they are.
- A captured ship's panel is as short as it can be (D-290). Its buttons are "Take cargo",
  "Capture crew", "Let prisoners join", "Search cabin", "Take command", "Cast off" and "Scuttle".
  Only the first three have a second line, a number that helps the choice ("Room for 2 of 3 slots"). A button goes once its
  thing is taken. "Take cargo" opens one row per kind of goods with its slots and what they are
  worth, the dearest first (D-264, D-268). Above them is "Take everything", or "Take the most
  valuable" when not all fits; it opens a pop-up that lists what the player gets and the total,
  with "Cancel" and "Take". The questions before taking
  command and scuttling say only what is lost. "Cast off" asks whether to
  bring her in, with her state, what she sells for and how many of the crew it takes; when it can't be done it
  is one press, and the reason stands with a dimmed "Bring her in" (D-293).
- Taking cargo, capturing the crew and searching the cabin are settled with no words from the GM
  (D-305). The result is the turn's strip in the story, never a line in the panel beside it, and the
  focus is on that turn. A document found is "unread" in the strip: the next told turn, usually
  "Cast off", "Take command" or "Scuttle", says what is in it, and the looting folds above it.
- While the party's ship lies in port the tool row has "Port" instead of "Wounds" (D-292). Its
  drawer opens with one line, "Silver: 1,240", and a button for each thing the ship can use
  now, six at most: "Sell cargo" ("Sell prize", or "Sell" when there are both; D-293), or "Carry
  freight" when there is nothing to sell, "Buy" ("Take
  on stores" or "Buy cargo" when there is only one; D-355), "Mend ship" (hull, armor and cleaning),
  "Upgrade ship", "Crew" and "Wounds". "Buy" ("Stores for 12 days · 1 of 2 slots free") has the
  stores and a row for a slot of each good on sale, "Sugar" with "200 silver · cheap"
  while the port still has it cheap. A press buys one slot at once, with no pop-up, and the list it
  was picked from is open again when the drawer comes back. "Carry freight" ("1 silver a mile · half
  now") lists the ports by name, without a price each, since the way is only worked out when one is
  picked; the strip then says the miles, what the party got and what waits "On delivery". In that
  port the sell button is "Deliver freight" ("1 slot", "111 silver"), or "Sell or deliver" with cargo to sell
  too. Under "Not possible now" it says "Carrying freight for Far Quay" or "No freight for 12 more days" (D-397). "Crew" ("8 of 10 · low spirits") holds "Let prisoners join",
  "Hire hands", "Shore leave", "Take hands ashore" ("4 fight beside you") or "Send hands back",
  and the two ways to share the silver, only those of use now (D-297, D-340). Hands
  ashore count as crew: "9 of 10 · 4 ashore". A button with nothing to do is not there; one that costs too much
  is under "Not possible now" with its price. Every row to pick says what it costs or brings. A
  pop-up lists the goods, an upgrade's effects or who gets what before it happens, its last row
  is the sum, and its button says "Sell", "Buy" or "Share". After a press the turn shows a strip with what the
  ship got and "Paid 2,000 silver". What takes no time is settled with no words from the GM and comes back to the
  open drawer, with that strip's words as its first line; mending takes days, so the GM tells it at once (D-294).
- Loot lies under the latest turn: a line per owner with what they leave, then "Take all". One owner
  has a button per thing beside it; with more owners those sit behind "Take one thing (6)", since the
  lines already say it all (D-190, D-291).
- Text that only repeats what a button's name says, or that explains a key or a gesture anyone
  knows, is left out. Andreas: "Too much superfluous text here." (2026-12-24)
- A turn that finds or takes something without a test shows a strip with only that ("Captured 9
  crew"), no "Test" and no "Result" (D-290).
- The ship's own list has a line for prisoners aboard ("Prisoners: 9 of 10 · 3 would join"), after
  her cannons and only when there are any (D-290). A prize that sails along has the next line
  ("Prize: The Raven · damaged · 150 silver"; D-293). Selling her opens a pop-up with her state, her
  cargo if there is any, and one price.
- While some prisoners would join, a captured ship's panel has "Let prisoners join" once
  "Capture crew" is done or not possible, never both, so it keeps to six buttons. Its second line
  is "3 would join" or "Room for 2 of 3" (D-297).
- On a phone, the Play page's top shows the party as portrait cards (portrait,
  HP bar, the ruleset's first other bar such as WP, name). The story then opens
  with one small line with the time and place, above the place's description,
  unless a turn on screen arrived there: then the description shows in that turn,
  before its narration (D-177).
  Companions and others in the scene follow the party in the same row, drawn
  like the party cards; foes stay in the fight panel (D-175).
  The place line shows the time and the two nearest places on one line, and may
  end in "…" (never in the time, which a ruleset may draw as marks for the parts
  of the day before the words, D-204): the full chain is on the Map (when the setting has one) and is
  read out as the page heading.
  After a walk on a map to scale, the arriving turn's small heading adds how long it took,
  "Alderbank · 2 hours on foot", and a place's panel on the Map tab says the same under its
  name (D-335). No screen names an hour of the clock.
  A card's name keeps one line and may end in "…": the full name is in the
  note above the tool row once picked, the Sheet and the fight panel. Both are exceptions to "Cut-off
  content".
- A port with its own prices has two short lines under its description on the Map tab, "Cheap:
  Barley" and "Pays well for: Beeswax" (D-352). An island with one such port says the same; one with
  several leaves it to each port. They name goods only; silver shows in the Port drawer.

## 7. Colours and looks

- Every page is dark (D-361). There is no light version and no switch.
- Every colour, corner and shadow comes from the tokens at the top of
  `theme.css` (D-074). No new rule names a colour.
- The book, where Play still shows it, lies open on leather (D-190): grain and a gilt double
  rule on the pages, the player's words as a red rubric, rolls as a tinted slip,
  framed upright portraits in one gilt frame (D-203). Words that sit on the leather use `--on-leather`.
- The Inventory page is a sail hung on a ship's wall (D-250). Its surfaces, brass and cloth
  are tokens of their own at the top of `theme.css`, and its item and figure pictures are in
  one folder, `static/items/`, so either can be replaced without touching the page.
- The play screen is The Binnacle (D-354, D-361), and Black Ink will be the other one to pick.
  Their shared arrangement is in `stage.css`; each look keeps its colours and lettering at the
  top of a file of its own. Play still falls back to the book for the games other than the
  pirate game, until The Binnacle shows those too (#1152).
- The pirate game's other pages get a look of their own as they are rebuilt (D-322). Each one uses
  one flat panel material, tarred canvas, with no leather, gilt or scrolls. Brass marks only the
  chosen thing, the focus and the main button; red only harm and foes. IM Fell English is for
  names and headings, Source Serif 4 for the story and every number. Only icons and buttons have
  outlines. A page not yet rebuilt keeps the rules above, and so do the other games.
- Shape as well as colour tells who is who on the 3D board: a double ring for the hero who
  acts, a single one for friends, a broken one for foes (D-322).

## 8. Readable and reachable

- Contrast (WCAG 2.1 AA): text 4.5:1, large text, field borders and icons 3:1.
- Tap targets at least 44 px tall (`2.75rem`). Words tapped inside a sentence are as tall as
  their line (D-270).
- Smallest text 13 px (`0.8125rem`) on a phone.
- Every control works with the keyboard and has a label. After a button
  press, focus goes to the latest turn, so its result is read out first.
  Three exceptions: a press in the Port drawer that comes back to it, where the focus is on the line
  that says what it did, and on the latest turn once the drawer closes (D-294); a press that only walked, with the hero still to act and no dice rolled,
  goes to the fight board (D-244), or on the 3D fight page keeps the focus where it was; and a change on the Inventory page needs no turn, so focus
  stays on the thing and a status line says what changed (D-250). A telling that arrives by
  itself takes no focus on the 3D fight page (D-259).
- Headings sit outside clickable fold summaries.
- Respect reduced motion.

## 9. Before a screen change opens as a PR

The `ui-ux` agent checks this list and gives a verdict:

- [ ] The story comes first, and nothing covers it beyond the exceptions in sections 1 and 3.
- [ ] Order is: what happened, what I can do, reference.
- [ ] Length limits hold in the worst case.
- [ ] No internal words; rules words come from the ruleset.
- [ ] Each choice explains itself in one line.
- [ ] Desktop checked with screenshots; one quick look on a phone.
- [ ] Contrast, tap size, text size and keyboard checked.
