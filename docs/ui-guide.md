# UI guide: how the game shows things to the player

Every screen change follows this guide (D-132). The `ui-ux` agent in
`.claude/agents/ui-ux.md` plans and checks changes against it, and Codex reviews
against it. It builds on D-028 (book theme), D-065, D-076 and D-155 (dice), D-074
(theme tokens, light and dark), D-166 (the admin page) and the UI critiques of
8 and 10 December.

When a rule here and a decision in `docs/decisions/` differ, the decision wins.
Then fix this guide in the same PR.

## 1. The story comes first

- The story column is the game. Every other part of the page serves it.
- On a phone, the story keeps **at least half the screen height** in every
  state: a fight, a rest, a roll waiting for a choice, an open fold.
- Nothing floats over story text or over a button. Panels dock beside or below
  the story (D-035, D-040), never on top of it.
- One exception (D-155): right after the player sends a turn that rolled, one
  roll card with the spinning dice opens over the story. It shows one roll,
  closes on one tap or key, never opens with reduced motion and never opens on
  a plain page load.
- After a result, the player reads what happened first and acts second. A panel
  that reopens after each turn starts folded to one summary line on a phone,
  for example "Fight · Round 2 · your move".

- Another exception (D-421): on the new screens with a 3D map, panels lie on top of
  the map, never on each other. While a throw waits on a phone, the map takes some of
  the story's room so that the dice can roll.

## 2. Order of information

Each panel, card and sheet uses the same order, top to bottom:

1. **What just happened:** the result, damage, a changed condition.
2. **What I can do now:** the actions open to this player at this moment.
3. **Reference:** order of turns, past rolls, rules details, full lists.

Blows that code throws for companions and crew show as one line for each side a turn; each
throw is in the turn's rolls (D-432).

Within a sheet, the fixed order is: health (HP, WP, conditions), attributes in
one row, skills, abilities, weapons, then anything else. Settings and
uploads go last. Items and coins are the sheet's Items tab (D-175). Where the ruleset
gives slots (issue #582), the tab shows one line per item under its slot in the ruleset's words (such as worn, in hand, at hand, pack), then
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
  how much is inside: "More actions (7)", "Not possible now (12)".
- Actions that are not possible now are plain text with a short reason, inside
  their own fold. They are not disabled buttons.
- In a fight, orders to companions and crew are a group of their own, "Orders", folded on
  the old page. Once this round's order is given, one line says so.
- A fold remembers nothing between turns unless the player would be annoyed to
  reopen it every turn. Say which in the PR.
- One thing in one place. Show a value once per screen: one target picker that
  all actions share, one HP bar per creature.
- A portrait of someone the player has met opens that person's profile, a
  drawer of its own: the picture, name, role, last place, HP, relationship and
  "What you know". It shows only what the People page shows. A companion who
  travels with the party has a profile too.
- A hero's portrait picks who acts this turn: a thicker red frame marks the pick (D-203), and a
  note above the tool row names them ("Tamsin acts"). Tapping again goes back
  to whoever the words name. Modal drawers such as this one and the Sheet may cover the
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
| Inner scrolling | None for 8 items or fewer, except in a low, narrow window (section 10). Never two scroll areas stacked on a phone, except a folded result above the buttons (section 10). |
| Panel open by default on a phone | At most 40% of the screen height. |
| One line of a list row | Name, one number, one state word. Details open on tap. An ally's row in a fight starts with the order they follow. |
| Choice explanation | One line per choice. |
| Button sub-line | One line; reasons go in a fold (D-165). |
| Cut-off content | Never. If something can overflow, it scrolls with a visible edge, or it folds. |

Always check the **worst case**, not the usual one: 4 or more foes, 20 or more
actions, 14 skills, long names and long item notes, a party of several
characters.

## 5. Words the player reads

- Player words only. Never show internal keys or codes (`max_wp`, `kit1`,
  `new_place`), folder names, file sizes or raw field dumps.
- The "Packs and storage" page (`/admin`, D-166) is for the server's owner and
  is the one place that may show folder names, file sizes and storage figures.
  One error line, for that owner only, names the damaged file of players (D-410).
- Rules words come from the ruleset or the pack, never from core or a template
  (golden rule 2). A template shows what the ruleset gives it.
- Verb first, then the target: "Attack [Marsh orc]". When every button in a fight group aims at the same one target, the group heading names it once ("Attacks on Marsh orc") and the group is labelled by that heading for screen readers (D-200).
- Each choice says in one plain line what it does and what it costs. The safe
  or usual choice looks like the default button; the risky one does not.
- Each condition or effect says what it harms: "Worn: Might rolls".
- Name each thing the same way on every screen.
- A button press shows in the story as a small label ("Wren · Turn 3 ·
  Attack"), not in the big italic used for typed words.

## 6. Phone and desktop

- Check every changed screen at **390 × 844** (phone) and **1440 × 900**
  (desktop). The phone layout starts at `max-width: 43rem`. From
  `min-width: 80rem` the play page is an open book, with the place, opening and people
  on the left page and the story on the right; in a fight the people stay a narrow list
  so the fight panel fits beside the story (D-190).
- Buttons that open drawers sit in one row. No floating edge tabs: Dice is in the tool row
  on every screen (D-190).
- In the story, a turn's rolls open from a die button inside its result box; its name for
  screen readers is "Show the dice". Result boxes share one width so the die buttons line up.
  From 80rem a fight shows one "Turn order" section (one line per fighter: name and position,
  whoever acts now in red; HP stays in the rail beside it) above the buttons, and the fight
  sidebar is compact enough that every action fits on a 1280 x 900 screen; with three or more in the fight it
  moves under the buttons so the actions stay in view. Below 80rem the order is a one-line
  strip at the top of the panel (D-200).
- Maps and boards open full-screen on a tap on a phone.
- A land fight without cells (D-432) shows the part of the place where the action is, with
  a scale bar; full-screen shows all of it. Pieces and words keep their size on screen, the
  party is round, companions and crew are diamonds and foes are square, and the legend says what each kind of ground does. The
  area a hero can walk to shows only while they choose.
- A campaign's pages show the tabs Play, Sheet and Map (when there is a map) and a
  cogwheel in the top bar, not the campaign's name. The cogwheel opens the settings
  menu: "All campaigns", then People and Story, then the settings (D-175).
- When the server has a developer notes store, the settings menu also has "Write a
  note" (F1 on any signed-in page). It takes a picture of the page, then opens a
  modal drawer for the note (D-188). Players without a store never see it.
- The tool row under the story starts at the left. Out of a fight the ruleset's
  panel (such as Rest) is a button there that opens a drawer; with testing mode
  on, a "Data" button opens the turn diagnostics.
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
  A card's name keeps one line and may end in "…": the full name is in the
  note above the tool row once picked, the Sheet and the fight panel. Both are exceptions to "Cut-off
  content", so the story keeps half the screen whatever the names.

## 7. Light and dark

- Every colour, corner and shadow comes from the tokens at the top of
  `theme.css` (D-074). No new rule names a colour.
- The play page is an open book on leather (D-190): grain and a gilt double
  rule on the pages, the player's words as a red rubric, rolls as a tinted slip,
  framed upright portraits in one gilt frame (D-203). Words that sit on the leather use `--on-leather`.
- The new screens (D-419) have their tokens at the top of `front/shared/base.css`, light and
  dark. A game's `look/look.css` changes those tokens and nothing else. Besides colours and
  lettering they cover the grain and frame of a panel, the line under a place's name, the shape
  under a rolled number and the figure where a portrait is missing. The platform leaves most of
  them plain.
- Pirate Borg's look on the new screens is D-436: teal, old paper and one worn brass.
- Check every changed screen in both themes.

## 8. Readable and reachable

- Contrast (WCAG 2.1 AA): text 4.5:1, large text, field borders and icons 3:1,
  in both themes.
- Tap targets at least 44 px tall (`2.75rem`).
- Smallest text 13 px (`0.8125rem`) on a phone.
- Every control works with the keyboard and has a label. After a button
  press, focus goes to the latest turn, so its result is read out first.
- Headings sit outside clickable fold summaries.
- Respect reduced motion.

## 9. Before a screen change opens as a PR

The `ui-ux` agent checks this list and gives a verdict:

- [ ] Story keeps half the phone screen in every state the change touches.
- [ ] Order is: what happened, what I can do, reference.
- [ ] Length limits hold in the worst case.
- [ ] No internal words; rules words come from the ruleset.
- [ ] Each choice explains itself in one line.
- [ ] Phone and desktop, light and dark, all checked with screenshots.
- [ ] Contrast, tap size, text size and keyboard checked.

## 10. The new screens (D-402, D-419)

The browser version and the desktop app at `/play` share their parts, in `front/`. Sections 1 to 8
hold for them too. This is how the plain layout shows a campaign:

- **One column tells, one column shows.** The story, what the player can do now and the text box
  stand together. The party and the place stand beside them on a wide screen, and behind the row
  of portraits on a narrow one.
- **The text box never moves.** It is last, also when the story is folded, and it stays
  while the player waits: when it can't send, it says why.
- **One thing to do is marked.** A throw or a choice that a turn waits for takes the place of the
  other buttons. A player whose turn it isn't sees who the game waits for.
- **The other players' screens follow.** Their turns arrive without moving what you are reading.
  A line says that there is something new below.
- **Everything can be lost for a moment.** While the connection is gone the screen keeps what it
  has and says so. A turn that didn't reach the server stays in the text box.
- **In a low, narrow window the story gives way** to what the player can do, not the other way
  round. On a phone lying down (from 35rem wide) the place, the portraits and the story stand on
  the left, with the way to the current version under them. What the player can do stands on the
  right, with the text box at its foot. An upright phone with its keyboard up keeps one column.
  When hardly any height is left, only the story, the buttons and the text box stay.
- **On a phone, buttons or a folded result that outgrow their place scroll,** and a line at their
  foot shows while more lies below. The open story scrolls without that line.
- **Everything scales together.** All sizes are in rem, and the root grows with the height of a
  large screen: a fifth at 2560 x 1440. "Text size", last beside the party, enlarges it further on
  this device. A phone stops at the middle size, so that the story keeps its room.
- **The story's width is the player's.** On a wide screen its right edge can be dragged, or moved
  with the arrow keys, between 28 and 64rem. The device remembers it.
- **A rolled number stands on a seal** beside its result when one die decided it. Two equal dice
  show no number, since the card doesn't say which one counts.
- **A long place name** takes two lines at most over the story. The side panel gives it whole.
- **A large first letter marks a new place** and the story's start, and nothing else.
- **A name on a plate is the hero who acts.** A hero's health turns red at a third or less. Foes'
  never does, since red means danger to the player.
- **The journal finds what was said.** Its button, or J, opens a sheet that searches every turn for
  all the words asked for, newest first, and leads to each one's place in the story. It opens empty each time. Below 60rem the button beside it
  is called "Fold" or "Show", so that the header keeps its height.
- **The app has one screen of its own so far:** the server's address or an invitation link, with
  what is wrong said under the field. Where the browser says "in the current version", the app
  says "in the browser", since today's pages open there (D-428).
