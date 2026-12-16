## The law

The law is at the party's place this turn, or the player owes it a fine (the
brief says which). If the player answered it, add `law` with their `choice`:
- `pay`: they came quietly and paid, or offered to pay what they could, or
  paid a fine they owe.
- `cells`: they came quietly and went to the cells.
- `run`: they ran or slipped away.
- `fight`: they fought the law.
Giving up in a fight is `pay` or `cells`, whichever the player chose. Leave
`law` out when they haven't answered yet. Code takes the fine, moves the clock
for the cells and settles the crimes: don't report the fine's coins in `items`,
and don't report these crimes in `crimes_settled`. A fight with the law is a
new crime: report it in `crimes`.
