# Setting packs

A setting pack supplies places for a new campaign. To install a pack, put its
folder inside the `settings` folder in `AIGM_DATA_DIR`. The app uses `data` in
the current directory when `AIGM_DATA_DIR` is unset. The folder name is the pack
ID. Use letters, digits, hyphens, or underscores, starting with a letter or digit.

The made-up [Brackenreach sample pack](../playtests/settings/brackenreach) contains
`setting.toml` and `map.png`. Copy the whole `brackenreach` folder to
`$AIGM_DATA_DIR/settings/brackenreach` to use it in the app. Choose the setting
when you create a campaign, or leave **Setting** on **None**. At the command line,
use `aigm new campaign.sqlite3 --ruleset simple_d6 --setting brackenreach`.

## What goes in setting.toml

This excerpt from [Brackenreach's manifest](../playtests/settings/brackenreach/setting.toml)
shows a region and one of its towns.

```toml
name = "Brackenreach"
start = "alderbank"
picture = "map.png"

[[places]]
id = "mereward"
name = "Mereward"
scale = "region"
description = "Low hills give way to a reed marsh where the river widens."
position = { x = 56, y = 33 }

[[places]]
id = "alderbank"
name = "Alderbank"
scale = "location"
inside = "mereward"
description = "A ferry village of weathered cottages on the west bank."
position = { x = 30, y = 45 }
```

- **Name** is the text shown when choosing a setting.
- **Start** is optional. Give a place ID to start there, or omit it to begin
  without a set location.
- **Picture** is optional. Give the filename of a PNG, JPEG, GIF, or WebP map
  picture in the pack folder. With a picture, the game allows new locations
  and areas during play and rejects new regions, except beyond the map: when
  the party travels past the lands in the pack, new places there are marked
  beyond the map, kept apart from the pack's places, and listed on the Map tab
  under "Beyond the map" (D-141). The map gives no help on journeys there.
- **Dots** is optional. `dots = false` hides the place dots on the Map tab,
  for a map picture that already prints its place names. The dots can still
  be tapped, and the "you are here" pin still shows (D-103). Put it near the
  top, before the first `[[places]]` block.
- **Places** go in one `[[places]]` block per place. Each needs a unique ID,
  a name, a scale, and a description of at most 60 words. Use lowercase letters,
  digits, or underscores for IDs, starting with a letter or digit. The ID
  `player` is reserved. Use `places = []` if the pack has no places.
- **Scale** is `region` for a stretch of land, `location` for a settlement or
  site, and `area` for a district, building, or clearing.
- **Inside** is optional. It points to the ID of a larger place in the same
  pack. For example, Alderbank is inside Mereward. An area can link directly
  to a region. Containment cannot form a loop.
- **Position** is optional. Set both `x` and `y` to percentages between 0 and
  100. The top-left corner is `{ x = 0, y = 0 }`. A place sits on the map of
  the nearest place above it that has a site map, otherwise on the pack's
  picture.
- **Map** is optional on a place: the filename of a site map picture in the
  pack folder, such as a player map of a dungeon. While the party is at that
  place or inside it, the Map tab shows the site map, with a link to the
  pack's picture (D-130). Use a map without secrets: the player sees all of it.

- **Notes** are optional on a place: hidden text of at most 200 words that only
  the AI reads, such as what is there, foes, traps, treasure and secrets. The
  narrator gets the notes of the place the party is at and of the places it is
  inside, never other places' notes, so it can't spoil a site the party hasn't
  reached. Notes stay in the pack and never show to the player (D-127).
- **Foes** are optional on a place: the foes that wait there, as `[[places.foes]]`
  blocks with a `kind`, a `count` and a `name`, like a start's foes below (no
  `distance`). The first time the party is at the place, code puts them in the
  scene, so the hero can talk to them, sneak past or attack them by name. They
  are made once per campaign: if they die or flee, they don't come back (D-180).
  Say in the notes how they behave. With `when = "night"` or `when = "day"` they
  are there only then: code takes them out of the scene when their hours are over
  and brings them back later, unless they died (D-335).
- **Background** is optional: hidden text of at most 300 words about the whole
  campaign, which the narrator gets every turn and the player never sees. Put it
  near the top, before the first `[[places]]` block (D-127).

```toml
background = "Long ago a sorcerer broke his crown into four pieces."

[[places]]
id = "old_mill"
name = "The Old Mill"
scale = "location"
description = "A ruined water mill above the ford."
notes = "Goblins sleep in the loft by day. A loose stone by the wheel hides a silver key."
```

- **Rumors** are optional, one `[[rumors]]` block each, with a unique `id`, a
  `text` of at most 60 words and the `site` it points to (a place ID in the
  pack). When a campaign starts, code shuffles them with the campaign's dice and
  opens three. While someone other than the party is present, the narrator is
  offered one open rumor to tell if it fits; once told it shows on the Jobs tab.
  When every open rumor is heard, or its site already reached, the next three
  open (D-127). With `told_in`, a place ID, a rumor is the talk of that place: it is told only
  there and comes before the others, in the pack's order, also in a campaign that began before
  the pack had it (D-356).
- **Rumors in order** is optional: `rumors_in_order = true`, near the top before
  the first `[[places]]` block, keeps the rumors in the order listed, for a
  series of missions handed out one after another. Code doesn't shuffle them;
  one is open at a time, and the next opens once the one before has been told
  and the party has then reached its site (D-156).
- **Climate** is optional: `climate = "temperate"`, `"warm"` or `"cold"`, near the top
  before the first `[[places]]` block. The seasons then follow the campaign's calendar, 90 days
  each, and say how warm it is and whether snow falls. Without it the narrator gets only the sky,
  such as light rain (D-285).

```toml
[[rumors]]
id = "mill_goblins"
text = "Goblins have been seen carrying sacks up to the old mill."
site = "old_mill"
```

- **Plan** is optional: a hidden `[plan]` for the campaign's other side, which
  moves on the game clock while the party is elsewhere (D-144). `who` says who
  wants what and why (at most 60 words). Each `[[plan.moves]]` has a unique
  `id`, a `day` (the clock's day number, Day 1 at the start), a `place` ID,
  `what` happens and the `trace` it leaves (each at most 40 words); mark the
  last move `final = true` for where it comes to a head. Each `[[plan.clues]]`
  has a `place` and a `text`. Code marks a move done when its day comes, never
  by turns. A move at the party's place comes into the scene (a quiet scene
  holds it back); one elsewhere leaves its trace there and becomes news someone
  may tell. The final move happens where the party is. The narrator sees only
  these released parts and the clues where the party is; the player never sees
  the plan. A plan you add to a pack later runs only in campaigns that have not had an
  adventure of the AI's own.
- A plan may **change people** (D-332). `foe` in `[plan]` is the ID of the pack person
  behind it: when they die, the plan is over. A move may list `dies = ["<person>"]` and
  `goes = { <person> = "<place>" }`; code makes it so when the move happens without the
  party. When the party is there, the story decides, and while one of these people is with
  the party elsewhere the move waits. `needs = ["<person>"]` names who else must be alive
  for it, and `after = "<move>"` the earlier move it follows from, on the same day or before.
  A move that needs the dead never happens, nor does what follows from it; a final move stopped so ends the plan.

```toml
[plan]
who = "The miller's widow wants the ford toll back and pays goblins to scare travellers off."

[[plan.moves]]
id = "bridge_burned"
day = 3
place = "old_mill"
what = "Goblins set the footbridge by the mill alight."
trace = "The footbridge is charred, and goblin tracks lead uphill."

[[plan.moves]]
id = "toll_taken"
day = 6
place = "old_mill"
what = "The widow's hirelings block the ford and demand the toll."
trace = "A rope and a toll box stand across the ford."
final = true

[[plan.clues]]
place = "old_mill"
text = "A purse with the widow's mark lies in the goblins' loft."
```

- **Curse** is optional (D-336): in its `region`, whoever dies gets up at the next sunset,
  once the party is there to see it, as the foe sheet `rises_as` from the rules pack. The
  person stays dead; a risen one who falls stays down. People under `returns` come back as
  themselves at the place given, every sunset. `ends` lists what lifts the curse for good,
  any one of them: `dead` people, `moves` of the plan, `tasks` done, or people `at` a
  place, as in `at = { lost_heir = "old_mill" }`; `lifted` says what the
  party then sees. It needs a ruleset that raises the dead, such as d20_dr.

```toml
[curse]
region = "mereward"
rises_as = "zombie"
lifted = "The marsh lights go out, one by one, and don't come back."
returns = { drowned_abbot = "old_mill" }
ends = { dead = ["widow_marsh"], moves = ["toll_taken"] }
```

- **Endings** are optional (D-337): `[[endings]]` blocks, the ways the `[plan]` can end. Code
  takes the first one that has come about, once, and the adventure is over; a new one is made
  up from what happened. Each has an `id`, `on` (any one of the things a curse can wait for,
  above), and `text`, how it ended, in at most 60 words. It may change the world: who `dies`,
  who `goes` where, `places` with a new description, and `standing`, the points a group or a
  person who knows the party thinks better or worse of it. Whoever is with the party at that
  moment is left to the story. `needs` names who must be alive for it. List the endings that
  need more before those that need less: a plan whose `foe` dies, or whose final move passes,
  is over even when no ending fits.

```toml
[[endings]]
id = "toll_broken"
on = { dead = ["widow_marsh"] }
text = "The widow is dead and nobody takes toll on the causeway any more."
goes = { lost_heir = "old_mill" }
places = { causeway = "A plank road through the reeds, open to anyone." }
standing = { reed_council = 25 }
```

- **Side stories** are optional (D-344): `[[side_stories]]` blocks, written just like endings.
  Each comes to its end once, whether or not the adventure is over, and the narrator is told on
  that turn. They need no `[plan]`. Who `dies` or `goes` somewhere does so even beside the
  party.

```toml
[[side_stories]]
id = "heir_home"
on = { at = { lost_heir = "old_mill" } }
text = "The heir is home, and the mill wheel turns again."
standing = { reed_council = 5 }
```

- **Secrets** are optional: `[[secrets]]` blocks with an `id` (not `s1`, `s2` and so on) and
  a `text` of at most 40 words, a fact that can be found in many ways (D-195). The narrator
  gets one when it shares words with the scene, often from the first turn on, and code keeps
  which are found. So write hints here. The answer to a mystery belongs only in the notes of
  the place or person it is about, not in the background or a town's notes, which the
  narrator reads all the time and may give away.

```toml
[[secrets]]
id = "goblins_paid"
text = "The goblins at the ford carry new coins. Somebody pays them."
```

- **Goal** is optional: a `[goal]` table for a campaign goal made of hidden
  pieces. `item` is the piece's item name, `pieces` how many there are, `sites`
  the places that may hold one, and `given` (optional, default 0) how many the
  party starts with. When the campaign is created, code picks the holding sites
  with the campaign's dice; neither the player nor the narrator knows them. When
  the party is at a holding site, the narrator is told a piece is hidden there.
  A character takes it as an ordinary item; it can't be gained anywhere else
  (D-127).
- **Gate** is optional on a place: a table of item names and counts the party
  must carry before it can go in, such as `gate = { "crown piece" = 4 }`. The
  narrator is told the place is shut, and a move into it (or a place inside it)
  is refused until the party holds the items (D-127).
- **Ways** are optional on a place: they make it a site with rooms (D-339). Each way
  has the two `ends` it joins, rooms inside the place or the place itself for the outside,
  and `by`, what joins them. The party gets about the site only along its ways, through
  rooms it has stood in. With `after = "<task>"` a way is hidden or shut from its first end
  until that task, at one of the site's places, is done. Every room needs a `position`: where
  the Map tab draws it, 8 to 92 across and 5 to 95 down, with at least 17 across or 10 down
  between two rooms. List every room of the site, as no other place in it can be reached.

```toml
ways = [
  { ends = ["keep", "gatehouse"], by = "the gate" },
  { ends = ["gatehouse", "hall"], by = "an arch" },
  { ends = ["hall", "cellar"], by = "a trapdoor", after = "look_under_rugs" },
]
```

- **Threat** is optional on a place: `threat = { text = "...", strikes = "..." }`,
  each at most 30 words. While the party is at or inside the place, code keeps a
  danger level from 1 to 6. It rises by one on each turn that takes a stretch of
  game time or more, or whose roll failed outside a fight, and by two on a roll's
  worst result, such as a demon (D-187); at 6 the narrator is told the threat strikes now and the
  level goes back to 1. The play screen shows "Danger here: N of 6" (D-160).
- **Path** is optional on a place: `path = { after = "<place>", unknown = N }`.
  The party reaches the place only after it has stood at `after` and then at `N`
  places the pack doesn't describe (waypoints made in play); `unknown` is 0 to 6
  and defaults to 0. Code keeps the places reached in the campaign's trail and
  tells the intent model and narrator what comes next (D-184).

```toml
[goal]
item = "crown piece"
pieces = 4
sites = ["old_mill", "barrow", "tower", "fen_hut", "chapel"]
given = 1
```

- **Encounters** are optional, one `[[encounters]]` block per region: a
  `region` (a region's place ID, or a site's for a table of its own, D-339) and `rows`, each a `text` of at most 150 words
  and an optional `weight`, how many faces of the book's die the row covers
  (default 1). Leave out rows where nothing happens: the rules' encounter die
  already decides whether something turns up (D-119, D-206). When it does, code
  rolls about one chance in two to take a row from the table of the region the
  party is in, or always with `always = true` (D-206); otherwise, or in a region
  without a table, the GM makes one up (D-128). Each row comes up once a
  campaign; once a region's rows are all used, the GM makes one up (D-206). A row
  with `when = "night"` or `when = "day"` comes up only then (D-335).
- **Omens** are optional: `[[omens]]` rows, each a `text` and an optional
  `weight`. The GM may ask for an omen at most once a game day, and code rolls
  which. They stop once the `[goal]` is reached. Any roll an omen asks for, such
  as resisting fear, is made with the rules as usual (D-128).

```toml
[[encounters]]
region = "mereward"
rows = [
  { text = "A pedlar with a lame mule asks the way to Reedcross.", weight = 2 },
  { text = "A heron-masked hunter watches from the reeds." },
]

[[omens]]
text = "The river runs red for an hour."
```

- **Tables** are optional (D-167). `[[tables]]` each have an `id`, the book's
  `rows`, and optional `added` rows: new ideas written later, kept apart from
  the book's but rolled together with them. A row's `then` lists tables rolled
  after it (shown in brackets after the row); a table's own `then` is rolled
  after every row. `times = 4` rolls the table one to four times. Code refuses
  links to missing tables and loops.
- **New places** are optional: one `[[new_places]]` block per region, with a
  `region` and either a named `table` or its own `rows`. While the party is in
  that region, the GM may ask for a new place when the story leads somewhere
  nobody has described yet; code rolls the table and the GM writes the place
  from the roll (D-167).
- An `[[encounters]]` block may name a `table` instead of giving `rows`, and
  `always = true` makes every encounter there come from the table (D-167).
- **Asked tables** are optional: an `[[asks]]` block names a `region`, one of
  the named `table`s, `ask` (when the GM should ask for it, at most 30 words)
  and `on_success` (roll it only when the action succeeded). While the party is
  in that region the GM may ask for it; code rolls it and the narrator keeps
  the result. A row's `treasure = N` (0 to 6) has code draw that many treasure
  cards at the party's place (D-186).

```toml
[[tables]]
id = "mere_folk"
rows = [{ text = "Eel fishers" }, { text = "Bog wights", weight = 2 }]
added = [{ text = "A lost bell-ringer" }]

[[tables]]
id = "mere_space"
rows = [{ text = "Reed maze" }, { text = "Sunken chapel", then = ["mere_folk"] }]

[[new_places]]
region = "mereward"
table = "mere_space"

[[encounters]]
region = "mereward"
table = "mere_folk"
always = true
```

- **Kin** is optional on a place: a table of the ruleset's kin names and
  whole-number weights, such as `kin = { dwarf = 7, human = 3 }`, for a
  mostly-dwarf town. People first named there (or in a place inside it) pick
  their kin with these weights; kin a place doesn't list keep the rules pack's
  weight, and a weight of 0 rules one out (D-068).
- **Items** are optional on a place: a table of item names and counts, coins
  included, such as `items = { Chainmail = 1, silver = 12 }`. A name has at most 6 words. They lie there
  from the start, kept by code like a dropped item (D-087): the party can pick
  up what is listed and nothing else (issue #569). An amount may be dice, as in
  `silver = "3d6 x 100"`, rolled once when the campaign begins (D-338). Put the worth of a
  thing no rules price in its name, as in `"pearl (50s)"`, so it isn't forgotten on the way.
- **Treasure** is optional on a place: `treasure = 2` draws two cards from the
  rules pack's treasure deck the first time the party is there, with the
  turn's seeded dice, and lays them there as items (D-134). A special card
  lies there as "unusual <item>" until the story names it.
- **Law** is optional on a place: who keeps the law there, in at most 12
  words, such as `law = "the town watch"`, or `law = "none"` where nobody
  patrols. A place without it uses the place it is inside. When the player's
  crime is wanted there, the law comes; code sets the fine or the time in the
  cells from the rules pack, and what the player can't pay is owed for a week
  (D-143). Without a keeper anywhere, crimes are only remembered (D-083).
- **A market** is optional on a port: `[places.market]` with `prices`, the trade goods of the
  rules pack that cost more or less there, in percent of the usual price (50 to 200), such as
  `prices = { Barley = 75, Beeswax = 120 }`, and `slots`, how many cargo slots of each it trades
  at that price in a month (1 when left out). Past that the usual price holds. Everyone knows
  which goods a port has cheap and pays well for, so its panel on the Map tab says so. A running
  campaign takes the pack's prices each time it is opened (D-352).
- **Nations** are optional: one `[[nations]]` block for each power of the setting (D-256),
  with an `id`, a `name` ("The Northern Crown"), the `adjective` its ships carry
  ("Northern"), the `ports` it holds (place IDs; whatever lies inside one is its too), its
  `rivals` (nation IDs), and an optional `description` (100 words) and `goal` (20 words).
  Code keeps each one's standing with the party and the People page shows it. What that does
  is the ruleset's: in `d20_dr`, `[sea.nations]` in the rules pack.
- **Tasks** are optional on a place: up to five hard tasks that take several
  tries, such as a ritual or a cursed mechanism (D-145). Each `[[places.tasks]]`
  has an `id`, a `name`, the `roll` (a skill or attribute in the rules pack's
  words), the `successes` it needs, an optional `failures` limit, the cost of
  each try (`time = { amount = 1, unit = "stretch" }` in the rules' clock
  units, `points = { wp = 1 }`, an `item` used up), and the `done` and
  optional `failed` texts. The rules roll each try; code counts it, charges
  the cost and ends the task once. With `blocks = true` the task bars the way
  on (D-179): while it is open, a party at the place can't move on to a new
  place or to another place beside it, only deeper in, back out, or elsewhere.
  Use it for a waypoint's obstacle, such as a hidden door to find; leave out
  `failures` so a failure costs time rather than ending the task.
  A task may also have a `trap = { skill = "Evade", damage = "2d6" }` (D-183):
  on each failed try it springs on whoever tried, who rolls that skill to avoid
  it and otherwise takes the damage, armor not helping, as a treasure's trap.
  The damage may be a severity table instead (D-185): code rolls a die as big as
  the last row's `up_to` and uses the first row at or above it.
  A task may be a lock (D-338): `opens = { silver = "3d6 x 100", ruby = 1 }` lists what is
  behind it, amounts as for a place's items. Nobody can take it before; once the task is done
  it lies at the place. With `key = "brass key"` whoever has that item with them does the
  task at once, with no roll, time or cost.

```toml
trap = { skill = "Evade", damage = [
  { up_to = 2, name = "Slight", dice = "1d6" },
  { up_to = 5, name = "Moderate", dice = "2d6" },
  { up_to = 6, name = "Severe", dice = "2d10" },
] }
```

```toml
[[places.tasks]]
id = "wheel"
name = "Free the cursed mill wheel"
roll = "Mending"
successes = 3
failures = 2
time = { amount = 1, unit = "stretch" }
done = "The wheel turns again and the curse on the mill lifts."
failed = "The wheel cracks; the curse holds for good."
```
- **Placed treasure** is optional on a place: `specials` lists treasures laid
  there the first time the party arrives (D-138). Either write one out (name,
  history, category, item, effect) or name a rules-pack card by its ID, such as
  `specials = [{ card = "legend-grimjaw" }]`, to lay that card with all its
  powers, name and history (D-142). A card is laid once a game; a card ID the
  rules pack doesn't have stops the campaign from being created.
- **Personalities** are optional. Each `[[personalities]]` block has a `name`,
  what they `wants`, what `wins_over` them, and a `rarity` of `common`,
  `less common` or `rare`. A pack that lists any replaces the built-in types
  for people met in that setting (D-068).

- **People** are optional, one `[[people]]` block per person who usually is
  at a place, such as a ferryman at the dock. Each needs a unique ID, a name
  and a `home`: the ID of a place in the pack. `label`, a `description` (at
  most 100 words, what the player can learn) and hidden `notes` (at most 200
  words, only the AI reads them) are optional. When the player is at a
  person's home, the narrator is told they are usually there, so they can
  answer when the player looks for them. Someone who should be as strong as the
  adventure says may name a foe sheet of the rules pack, `fights_as = "reeve"`:
  code uses it whenever they fight, whatever kind the GM gives them (D-334). A
  sheet the rules pack doesn't have is ignored. People already in a running
  campaign don't change.

```toml
[[people]]
id = "osk_ferryman"
name = "Osk"
label = "the ferryman"
description = "A stooped ferryman with tar-black hands."
home = "east_landing"
```

- **Captains** are people with a `[people.captain]` table (D-364, D-371). Every
  three days of game time each does something of their own: raids, makes friends,
  cheats, settles scores or goes under. Code rolls it, and people in their home
  waters or in a port with a `market` pass on news of those the player has dealt
  with. A setting with captains gets about 40 more: the AI game master names
  them and gives each a home in one of the nations' ports, the places with a
  `market` or the homes of the captains here. `temper` is bold, careful,
  greedy, honourable, sly or cruel; `ambition` is first, rich, rule, free, fame
  or cause; `vision` says what they want their home to become. `ship` (0 to 3,
  none to great), `crew`, `silver`, `vision` and `feels` (other captains' IDs with
  a number from -100 to 100) are optional. The Plot setting slows or stops them.

```toml
[people.captain]
ship = 2
temper = "honourable"
ambition = "first"
vision = "a safe harbour under one flag"
feels = { a_rival = -45 }
```

- **Works** are things the player and the captains build together, listed under
  the place they change (D-364). The player may pay all of the `price` in silver,
  a part or nothing, and may ask any captain who is there; code decides from
  what they want, have and think. `suits` lists the ambitions it serves, and
  once someone has paid, those captains also pay by themselves over the weeks. When it is paid for, `done`
  becomes the place's description and `news` is what people pass on.

```toml
[[places.works]]
id = "quay"
name = "a stone quay"
price = 3000
suits = ["rich", "first"]
done = "A harbour town with a stone quay, loud with trade."
news = "ships tie up at a stone quay again"
```

- **Rarer names** are optional: a `[rarer_names]` table maps a first name
  that AI models overuse to a list of replacements. When a new person gets a
  listed first name, the game swaps it for a replacement about three times in
  four, in the saved record and in the story text alike. People already known
  are never renamed.

```toml
[rarer_names]
Elara = ["Ysolde", "Brenna", "Maud"]
```

- **Job examples** are optional: a `job_examples` list of short kinds of job
  that fit the setting, such as "clear a lair" or "lay a ghost to rest". The
  game shows them to the AI beside its own genre-neutral list when people in
  the world offer the party jobs (D-064). Put it near the top of
  `setting.toml`, before the first `[[places]]` block.

```toml
job_examples = ["clear a lair", "hunt a beast", "lay a ghost to rest"]
```

- **Starts** are optional ready-made situations, not plots: one
  `[[starts]]` block each, with a unique `id`, a `title`, a short
  `situation`, the `place` it happens (a place ID in the pack), the `people`
  present (person IDs from the pack, may be empty) and a `pace`: `relaxed`
  (look around first) or `action` (straight into it). The new-campaign form
  lists them; the player can still write their own start.
- A start's **`opening`** is one thing that happens as play begins and gives the player
  something to react to (D-195). The loader warns about a start without one.
- A start may also list **foes** present when play begins (D-129): a `kind`
  from the rules pack's foe sheets, a `count` (1 to 12, or `"party"` for one
  per player character) and an optional `name`. Several of one kind are
  numbered ("Goblin archer 1", "Goblin archer 2"). They join the fight on the
  first turn and get their sheet from the rules pack then. An optional
  `distance` (0 to 100 meters) puts them that far away when the fight begins,
  such as archers on a ledge; without it they start in melee.
  An optional `joins` (1 to 5) keeps a foe hidden until that fight round; it
  then strikes first, by surprise (D-208). `breaks = "leader"` makes foes flee
  once a foe marked `leader` on their side is down (D-208). `aim` says how foes
  move on a fight board (D-310): `close_in`, `keep_distance`, `hold` (stay about
  their first square) or `protect` (stay by their leader). Without it their
  weapon decides. Pirate Borg uses it; Dragonbane ignores it.
- A start may say **`solo = true`** when it is written for one hero (D-156).
  The new-campaign form marks it "One hero only", and a campaign with more
  than one character name can't use it.
- A start may give the party **its own ship** (D-238): `ship` names a place in the pack
  that is a ship, such as `ship = "the_gull"`. A place is a ship when it has a `ship` too,
  naming its type in the rules pack (`ship = "sloop"`), or a table that also sets its
  stores (`ship = { type = "sloop", food = 14, water = 14 }`); it lies `inside` a port.
  Only for rules with ships.
- A start may carry **its own story** (D-161), so one pack can hold a whole
  land and, say, a solo adventure set in it. `background` replaces the pack's
  hidden background for campaigns begun there. `rumors` lists rumor IDs from
  the pack: only those, handed out in that order, one at a time. `goal = false`
  leaves out the pack's `[goal]` and omens. Campaigns begun at any other start
  never hear the rumors a start lists as its own.

```toml
[[starts.foes]]
kind = "cutpurse"
count = "party"
name = "River thief"
```

```toml
[[starts]]
id = "washed_ashore"
title = "Washed ashore"
situation = "You wake on the riverbank below the east landing."
place = "east_landing"
people = ["osk_ferryman"]
pace = "relaxed"
```

The campaign copies the places and people when you create it. Keep the pack folder
installed to reopen that campaign.

### Add a region to a pack

A pack can grow over time: add new lands to the same pack rather than making a
second one (a campaign uses one setting, D-141).

1. Add a `[[places]]` block with `scale = "region"`, a new ID, a name and a
   description. Leave out `position` if the region is off the pack's picture.
2. Give it its own map if you like: put the picture in the pack folder and set
   `map = "saltmarch.jpg"` on the region. Places inside it with a `position` sit
   on that map. If the map is to scale, add how many miles it shows across and
   down, such as `size_miles = [16, 11]`: walks between its places then take time,
   and may meet someone from the region's encounter table (D-335). Give a place
   nobody can walk to, such as a reef, `by_boat = true`. Give a place the player
   should find or hear of first `hidden = true`: it stays off their map until the
   GM names it or they get there (D-345).
3. Add its towns, sites and people with `inside` (or `home`) pointing at the new
   region.
4. Say how to get there in the hidden `notes` of the border regions next to it,
   for example "Two days east along the coast road lies the Saltmarch."

When a running campaign is opened, it copies in every pack place and person whose
ID it does not have yet. It never changes places it already has, so renaming or
rewriting an old place in the pack only affects new campaigns. Don't reuse an
old ID for a new place. The game reads the pack without modifying it.

### World maps the game reads

A picture is only for the player. To let code work out distances, headings and
routes (D-217), list map files in `setting.toml`: `maps = ["isles.toml"]`. Each
file is a hex grid; its name without `.toml` is the map's ID. A pack may have
several maps, one per region, joined by links.

```toml
name = "The Sample Isles"
hex_size = 25          # across one hex
unit = "miles"
rows = [               # one character per hex, flat-topped, odd columns half a hex lower
  "~~~~~~",
  "~ff,%~",
  "~~~~~~",
]

[lands]                # what each character is; water hexes are sailed, others walked
"~" = { type = "sea", water = true }
"," = { type = "shallows", water = true }
"%" = { type = "reef", water = true, cost = 4 }   # routes go round when they can
"f" = { type = "forest" }

[[features]]           # named islands, reefs, channels; hexes are [column, row] from 0
name = "Gull Island"
kind = "island"
hexes = [[1, 1], [2, 1]]

[places]               # the pack's places on this map
gull_harbour = [2, 1]

[[links]]              # optional: a way to another map of the same unit
to_map = "south"
at = [5, 2]
to = [0, 0]
length = 50

[terrain]              # optional: a fine chart, so ships sail freely (D-238)
file = "isles.terrain" # beside this file
width = 2328           # cells across and down
height = 1482
cell_metres = 1500     # one cell's side
unit_metres = 1609.344 # the map's unit, here a mile
```

A chart file holds one of the map's land characters for each cell, row by row from the
north-west, packed with zlib. Its north-west corner is the middle of hex `[0, 0]`.
`scripts/raster_to_hexmap.py` writes both files. A place's exact spot on the chart comes from
its `position` on the map picture.

### Fight maps the game makes

List a file per kind of place in `setting.toml`, and code makes a new fight map of that kind
whenever a fight needs one (D-245): `place_kinds = ["orchard.toml"]`. A ready `[[boards]]`
map of the place itself always wins. The
[sample orchard](../playtests/settings/board-road/orchard.toml) shows every part.

```toml
name = "An old orchard"
fits = ["orchard_farm", "village", "coast"]  # place IDs, place types, land types, or coast
tags = { g = "grass", d = "dirt" }           # what each letter in the grids is
counts_as = { apple_tree = "tree" }          # what a name does in the rules

[scatter]                                    # percent of a ground's squares
grass = { apple_tree = 7 }

[[layouts]]                                  # draw two or more; the longest side is 16 to 40
grid = """..."""
heights = """..."""                          # optional: levels of half a square
slots = [{ at = "B1:F4", takes = ["press", "nothing"] }]

[pieces.press]                               # fits inside every slot that takes it
feature = true                               # the game master may ask for it
grid = """
d?d
???
"""                                          # ? keeps the ground that is there
objects = [{ at = "B1", name = "apple_tree" }]
```

Leave out `fits` to offer the kind everywhere. A piece may have `edges`, `floors`, `links` and
`heights` like any board. Names count as `wall`, `half_wall`, `window`, `door`, `rail`, `tree`,
`bush`, `rough` or `water` for the rules. A layout needs open ground with something to hide
behind, and heights if someone should be able to stand higher.

### Ships' decks

Name one file of deck plans in `setting.toml`, `decks = "decks.toml"`, and a boarding is fought
across both ships (D-261). The [sample](../playtests/settings/saltreach/decks.toml) shows two
whole ships.

```toml
title = "{ours} and {theirs}, lashed together"   # what the map is called
tags = { "=" = "plank", w = "deep_water", h = "hold", d = "deck" }
counts_as = { deep_water = "water", hull = "wall", cannon = "half_wall", splinters = "rough" }
# "=" names the planks; code lays them, so no plan draws one
sea = "w"                     # which letter is the water round the ships
sea_level = 2                 # levels the water lies above the hold's floor
debris = ["splinters"]        # strewn about a ship by how much of its hull is lost

[plans.sloop]                 # a ship type of the rules pack
fits = ["tartane"]            # other types that use the same plan
grid = """..."""              # the hold, bow to the left; ? is water
edges = { hull = ["C1n"], rail = ["C1/1n"] }
links = { ladder = [["D3", "D3/1"]] }
objects = [{ at = "F1/1", name = "cannon" }]
[[plans.sloop.floors]]        # the decks above it; _ is no deck
grid = """..."""
heights = """..."""
```

Every hold and deck must be reached by ladders, stairs or steps. Code lays the planks where both
ships have an open side on the same floor, at most two levels apart, so give the main decks of all
plans about the same height, and too far above the water to step down
into it: a map where someone could walk into the water is refused. A plan is at most 38 squares long and 18 wide. A ship type without a
plan is boarded without this map, as before.

### Made-up people, rumors and quests

With `[sparks]`, the AI makes up the people, rumors, jobs and sea quests of any
place the pack wrote no rumors for (D-225). While someone present could tell a
rumor or offer work, code hands it a few random pieces of the live world (a kind
of quest, a place on the map, someone met, something that happened lately, the
last quests made) so ideas vary. `examples` names the pack's own `[[tables]]`
for the AI to learn the setting's range and tone from; a few rows are shown at a
time and none is ever rolled.

```toml
[sparks]
examples = ["sea_rumors", "port_folk"]
```

### Lore

A pack can hold lore, facts of its world, in a `lore` folder beside
`setting.toml`: one TOML file per entry (D-014, D-173).

```toml
id = "ferry-toll"            # lowercase letters, digits, - or _; unique in the pack
title = "The ferry toll"
tags = ["ferry", "toll"]     # words that should find this entry
summary = "Crossing the river costs a copper a head."   # at most 40 words
body = "The toll pays for the rope and the barge."       # at most 250 words
```

Each turn the narrator gets up to five entries whose title, tags, summary or
body share words with what the player wrote, the last narration, the scene and
the names of the places and people around. Title and tag words count most, so
put the names people will use in them. Write lore in your own words: never copy
a published setting into the repository. When play changes the world for good,
such as a town burning down, the campaign keeps its own changed version of the
entry; the pack file never changes. The sample pack has three
entries.

The [map play-test](../playtests/map.toml) selects the sample with
`setting = "brackenreach"`. Play-tests look for packs in `settings` next to
the scenario file when `AIGM_DATA_DIR` is unset. A turn can check the number of
known regions with `regions = 1`.

## Upload a pack from the app

1. In your file manager, find the pack folder, such as `brackenreach` from the
   sample. Check that `setting.toml` and any pictures are directly inside it.
2. Select the folder and use your file manager's **Compress** or **Create ZIP**
   action. Zip the folder itself so that opening the ZIP shows one pack folder.
3. Sign in, open **Packs and storage** from the settings menu, and find
   **Setting packs**. Choose the ZIP file
   and select **Upload setting pack**.
4. Check the list for the pack name, place count, and whether it has a map.
   If the app lists problems, fix the files in the original folder and zip it again.

The ZIP and its unpacked files must each fit within 20 MB. Include
`setting.toml` and any PNG, JPEG, GIF, or WebP pictures. Leave lore files out
of an upload for now.

Uploading a folder with the same name replaces that pack. Existing campaigns
keep the places they copied when they began, and gain the pack's new places the
next time they open. New campaigns will use the
replacement pack. The app briefly pauses pack reads during replacement and
restores the previous pack if installing the new one fails.
