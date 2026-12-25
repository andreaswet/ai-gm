# Rules packs

A rules pack holds the data a ruleset reads: for the `d20` ruleset, the skill
list, which attribute each skill uses, the base-chance table, the conditions, the
NPC default chance and the starting character (D-024). Packs from published
games stay off GitHub.

To install a pack from the app, compress its folder as a ZIP and upload it under
**Rules packs** on the admin page, **Packs and storage** in the settings menu
(issues #477, #452). The ZIP holds one folder with
`rules.toml` and, if you like, a `pictures` folder. A pack with the same folder
name is replaced whole, pictures included, so always upload the complete pack.
The app checks the pack first and keeps the installed one if anything is wrong.

To install a pack by hand, put its folder inside the `rules` folder in `AIGM_DATA_DIR`
(`data` in the current directory when it is unset). The folder name is the pack
ID and must start with a letter or digit, then letters, digits, hyphens or
underscores. The folder holds `rules.toml` and, if you like, a `pictures` folder (see below).

Choose the pack under **Rules pack** when you create a campaign. At the command
line, use `aigm new campaign.sqlite3 --ruleset d20 --rules sample`. A campaign
records its ruleset and pack, so it opens with the same pack later. If the pack
folder is gone, the campaign can't be opened until it is put back.

The made-up [sample pack](../playtests/rules/sample/rules.toml) shows every field
with comments. Play-tests use it with `rules = "sample"` in the scenario, as in
[d20.toml](../playtests/d20.toml). To use it in the app, copy the `sample` folder
to `$AIGM_DATA_DIR/rules/sample`.

## Pictures (D-121)

A pack may also hold a `pictures` folder. The character creator shows a picture
for an option when the folder has a file named after it: the option's name in
lower case, with spaces and other signs turned into hyphens. A kin called
`Marsh-folk` uses `pictures/marsh-folk.webp`, and a skill called
`Hunting & Fishing` uses `pictures/hunting-fishing.webp`.

- `<name>.webp` is the large picture on the detail page. An upright picture on a
  transparent background, about 900 pixels tall, works best.
- `<name>-card.webp` is the small picture on the option's card. It is optional:
  without it the card shows the top of the large picture.
- PNG, JPEG, GIF and WebP files work. Keep each file small (a few hundred KB),
  because a step can show many at once.
- An option without a picture shows its initial.
- To show sizes on the cards, such as small halflings and tall elves, add
  `pictures/sizes.toml` with one line per picture: `halfling = 0.8`. A picture
  not listed has size 1, and the largest size on a page fills its card (D-131).

## What goes in rules.toml

- `name`: shown next to the ruleset's name.
- `attributes`: exactly six attribute IDs.
- `hp_attribute`, `wp_attribute`: the attributes that give starting HP and WP.
- `base_chance`: rows of `up_to` and `chance`, rising. A skill's base chance is
  the first row whose `up_to` is at least its attribute. The last `up_to` is the
  highest value allowed for an attribute or a skill.
- `npc_skill`: the chance (1 to 20) an NPC rolls under in an opposed roll for a
  skill or attribute its stats don't list. A character with the skill's
  attribute on its sheet uses the base chance instead.
- `[skills]`: skill name = attribute ID.
- `[conditions]`: condition name = attribute ID, one condition per attribute.
  A condition gives a bane on its attribute and that attribute's skills.
- `[character]`: the starting character until character creation is built:
  `trained` skills (double base chance) and `[character.attributes]` with every
  attribute. Optional `weapon`, `armor` and `helmet` entries name equipped
  gear from the corresponding tables. An optional `shield` names a one-handed
  parrying entry in `[weapons]`. A shield and a two-handed weapon cannot be
  used together.
- `[weapons.<name>]`: `skill` names a skill and `damage = [dice, sides]` gives
  the two positive integers for its damage roll. An older integer `damage` is
  the sides of a single die. Use `type` for one damage type or `types` for a
  list of distinct types. With several types, select one for each declared
  strike. Armor uses that choice. A critical extra attack keeps the same type.
  An automatic counterattack uses the first listed type.
- A weapon can also give `grip` (1 or 2 hands), `reach` (whole meters, falling
  back to `combat.reach`), and `durability` (a positive whole number).
  Boolean fields include `subtle`, `long`, `no_parry`, `no_damage_bonus`,
  and `metal`. A successful parry stops the blow. If the blow's damage before
  armor exceeds the parrying item's durability, that item breaks.
- `[armor.<name>]` and `[helmets.<name>]`: each piece has an armor `value`, an
  optional `bonus` table mapping damage types to additional protection, an
  optional `bane` list of skill names, and an optional boolean `metal`.
  Protection and skill banes from both equipped pieces stack.
- `[rest]` gives the die sides for `round_wp`, `stretch_hp`, `stretch_wp`, and
  `care_hp` (extra HP when the carer succeeds). `heal_skill` names a skill for
  care, and `push_wp` and `push_hp` give the resource costs for pushing while
  all conditions are marked. The dice sides and costs are positive integers.
- `[hazards]` maps a source of harm, such as a fall or trap, to `[dice, sides]`.
  The GM can name a source outside combat. Code rolls its damage and checks
  the target's HP.
- `[poison]` (issue #363) gives `lethal = [dice, sides]`, the conditions for
  `paralysing` and `sleeping` poisons, an optional `antidote` item, and an
  optional `robust` ability name with `robust_step`: an NPC rolls against max HP
  less that step per copy. Each `[poisons.<name>]` has `kind` (lethal, paralysing
  or sleeping) and `potency`. An item with `poison = "<name>"` is a dose, and a
  monster attack row with `effect = "poison"` names its `poison`.
- `[disease]` (issue #363) gives `damage = [dice, sides]`, the sick `condition`
  and an optional `herbs` item that gives a carer a boon. Each
  `[diseases.<name>]` has a `virulence`.
- `[foes.<kind>]` (D-054) is a foe sheet. A setting's person can fight with one
  (`fights_as` in the setting pack, D-334); in a d20_dr pack `unique = true` keeps such a
  sheet out of the list the GM picks from for others. A monster's sheet has six `attacks` rows,
  rolled by code. A row has `text` and may have `damage` and `type`, `effect`
  (`knock_down`, `push` with meters, `condition`, `fear`, `poison`, `disease`, `held`,
  or `rally`: the others on its side get a boon on attacks until its next turn, D-208),
  `condition` (a pack condition or `any`, with any effect), `parry` (`true`, or
  `"shield"` for a shield only), `dodge = false`, `ignore_armor`, `area`, and (D-107)
  `target` (an attribute, or `metal`: code aims at the highest), `targets` (how many it
  hits; the GM names the rest), `strikes` (dice for several strikes, each defended),
  `thrown` (dice for meters hurled, the same damage, landing prone), `weapon` with
  `weapon_times` (the sheet's weapon dice, rolled again without a weapon),
  `prone_damage`, `drain` (the monster heals the damage) and `fear_bane`.
  Any foe sheet may also have (D-109) `fearless`, `persuadable` (`true`, `false` or
  `"bane"`), `regenerate` (dice healed each turn), `flock` (members, each with `hp`),
  `cowardly` (flees at half), `sunlight` (`"bane"` or `"stone"`), and `harmed_by` (types,
  or `magic`, that get past `immune = ["all"]` and `resist = ["weapons"]`).
  Grips (D-111): a `held` row names its `escape` roll (with `escape_bane`, `avoid` and
  `hold_damage`); a `carry` row gives `lift` dice and `lift_extra` meters, and may
  `drop_now`; `possess`, `frozen` and `blind` rows need no more; `chill = true` on any
  row stops HP and WP healing until the GM's cold call says the victim is warm.
  `[combat] awareness_skill` is what a blinded character rolls before a melee attack.
  `[combat] sneak_skill` is what a player character rolls before attacking by surprise:
  a failed roll draws a card as usual (issue #410, D-114).
  `[combat] footing_skill` is what a character rolls on rough ground or a long leap; the
  evade skill when left out. A foe sheet's `dark_blind = true` marks a monster that can't
  see in the dark (issue #411, D-116).
  Lights (D-116): an item's `light = { radius, die, shaken, fuel }` gives meters lit, the
  die rolled each stretch (out on a 1), `shaken` (`hit` for a torch, `fight` for a
  candle) and `fuel` (an item, one dose used each time it is lit). `fire = true` marks a
  fire-starter; `[lights] kindle_skill` is the roll to make fire by hand over a stretch.
  Tools (issue #412): `cuts = true` (a saw: cuts through a wooden object in a stretch),
  `halves = "digging"` (halves that activity's time), `mends = { Torn = "Whole" }` (a
  needle: mends a torn item back with `[combat] crafting_skill`, over a stretch).
  Riding (issue #413, D-117): `[riding] skill` and `saddle` (an item; riding without it
  has a bane); a `[mounts]` row may add `trained = true` (ridden in a fight), `movement`
  and `hp`; a weapon's `mounted = true` is a lance; an item's `saddle_bag` is rows it adds
  on an animal, two bags an animal.
  Curses and more (D-113): a `curse` row lists `curses` in the magic mishap format
  (`curse`, `blind`, `animal`, `older`; `every = "shift"`, `lasting` so Dispel can't lift
  it); a sheet with `returns = true` is banished for a shift at 0 HP and the GM's
  `lay_to_rest` ends it; `high_spot = [dice, sides]` lets characters climb on (or shoot
  `from_above`) for double damage, falling off for those dice.
  Reach and movement (D-115): a row's `reach` (meters) lets it attack from that far; a
  sheet's `fly` (meters) replaces `movement`; `airborne = true` (needs `fly`) means only
  shots and long weapons reach it, and it flies off after attacking; `swim = true` means
  water doesn't slow or hinder it.
- `[sunlight]` (D-109) gives `damage = [dice, sides]` for foes whose sheet names
  `sunlight`, once the GM says they stand in direct sunlight.
- `[falling]` (issue #364) gives `meters` of height per damage die, the die
  `sides`, and the `skill` whose success halves the dice.
- `[water]` (issue #364) gives the swim `skill`, the `heavy` armor that gives a
  bane on it and makes it due each round, and `drowning = [dice, sides]`.
- `[hunger]` (issue #365) lists the `food` items eaten one a day and the
  `damage` a day without. A service with `effect = "meal"` feeds for the day.
- `[cold]` (issue #365) gives the `skill` rolled against bitter cold, optional
  `blanket` and `fur` items (a bane without, a boon with), and `hp` and `wp`
  dice lost on a failure.
- `[sleep]` (issue #365) gives the shifts `awake` before WP and conditions stop
  healing, and the `wp` dice lost each further shift.
- `[experience]` (issue #366) gives `turns`: End session is offered after a finished job
  once a session has lasted this many turns, after a finished mission at once, and with no
  goal finished after twice this many (D-159). `mission_marks` (optional, 0 by default)
  gives a lone hero this many marks of their choice for a session ended by a mission,
  instead of the questions.
  Optional `teacher` (issue #367) is the least skill a teacher needs, and
  `lesson` what a shift of lessons costs in the smallest coin.
- A severe injury in `[death]` can give `days = [dice, sides]` for its duration,
  `bane` for the affected attributes or single skills (#454), and `play` for a narrator-facing effect.
  A lasting injury can also give `loss` as a table of positive reductions to
  attributes, `max_hp`, `max_wp` or skill levels (#454). Optional effects (issue #407): `hurt =
  [dice, sides]` (damage on every roll of a `bane` attribute or its skills),
  `movement` (`"half"` or meters lost), `one_hand` (no two-handed or second
  weapon), `nightmares` (a fear roll each shift slept) and `weakness` (lasting:
  a player character gets a new weakness from `[creation]`).

The intent model can propose a `pass_time` action or a test with a `time`
object. Both take a `unit` of `stretch` or `shift` and a brief `reason`.
Stretch and shift rests require the GM's `interrupted` judgment and `reason`.
Shift rests also require a `safe` judgment and `safety_reason`. The ruleset
updates the clock and sheet once an activity completes.

`[people]` is optional. It holds what a person is rolled on when the story first
names them (D-068): `kin` weights by kin name (a setting place may weight kin
locally) and an `ages` list. Code rolls both with the turn's dice; the AI writes
the sheet to fit them.

`combat.crafting_skill` names the skill used to repair an item broken while
parrying. Put `crafting_tools = true` in the starting character's sheet if
they have the tools. A Crafting attempt takes one shift. Mishap damage
requires a present character with `artisan = true` on their sheet instead.

`combat.mishaps` lists what a natural 20 on an attack draws, one row each with a
`text` and an optional `effect`: `none`, `damaged` (a bane until an artisan mends
it), `dropped`, `stuck` (picking it up takes a roll of `combat.strength`),
`tossed` (it lands D3+3 m away; picking it up uses that much movement),
`free_attack` (the foe gets a free attack that can't be parried or dodged) or
`self_hit` (the weapon's dice, without the damage bonus, on the attacker). An
attack with bare hands never draws the four that need a weapon. Foes draw from
the same table (issue #177).

A weapon can shoot or be thrown (issue #338). `range` (meters) makes it a ranged
weapon that only shoots; `thrown` (a whole number) lets a melee weapon be thrown
as far as that many times `combat.strength`. `ammo` names an item the shooter
must carry, such as a quiver; an item with `ammo = "<that item>"` counts as it,
and its `armor_times` (default 1) multiplies the target's armor on those shots
(issue #372). A weapon with `improvised = true` is found in the scene, not
carried: when the GM says one is there, `pick_up` puts it in a free hand. A shot at up to the range has no bane, up to double
the range one bane, and within 2 m one bane; farther is out of reach.
`no_damage_bonus` suits crossbows. A thrown weapon lands by the target and is
picked up like a dropped one. An armor or helmet `bane` list may hold the word
`ranged` for a bane on every shot. `combat.ranged_mishaps` is the table a
natural 20 on a shot draws: the melee effects plus `out_of_ammo` (the ammo item
is used up; a weapon without ammo draws again), `broken` and `friend` (a random
friend in the fight takes the weapon's damage with the bonus).

`[abilities.<name>]` is optional (D-093). Each heroic or kin ability has a one-line
`text`, a `wp` cost per use (left out for none), the `requires` skills (any one) and
`level` needed to learn it later, `kin = true` for a kin's innate ability, and an
`effect` that code runs. Effects so far: `max_hp` and `max_wp` (add `amount` when the
ability is added), `boon` and `no_roll` (on a test of one of its `skills`, or any),
`swap_skill` (another skill stands in), `boon_condition` (a boon, then the user takes
`condition`; `except_attribute` excludes that attribute's skills), `gm` (the GM tells
what it reveals; `roll` names a skill code rolls first), `mark_prey`, and for attacks
`extra_damage` (`dice`, paid only on a hit), `unarmed_dice` (an unarmed blow rolls
`dice`), `attack_boon` and `sneak` (a melee attack with a `subtle` weapon on a foe next
to another party member: no parry or dodge, a boon, one more weapon die). `when` says
when an attack ability fits: `monster`, `sneak`, `still_two_handed` (not moved this
round), `grudge` (the foe has hurt the user) or `prey` (marked within a day). A `boon`
whose `skills` include the unarmed skill helps a grapple. NPCs with abilities and WP use
fitting attack abilities on their own. At the defence pause: `free_parry` and
`free_dodge` (don't use the action), `defence_boon` with `when` = `dodge` or `shield`
(a shield parry can then stop a monster's blow, not an area attack), `parry_ranged`
(parry a shot with a melee weapon), `redirect` (the blow lands on another party member)
and `guard` (a party member draws the blow onto themselves). `keep_card` and
`two_cards` are readied with Use and paid when the next round's cards are dealt. Fight
actions: `rally_cry` (every other party member drops a condition), `inspire` (allies a
boon or foes a bane on every roll until the user's next turn), `frenzy` (takes
`condition`; a boon in melee, no parry or dodge, only attacks; ends with the fight or at
0 HP and leaves `after`). Attack variants named with an attack: `cleave` (one roll on
two foes in reach, slashing weapon), `twin_shot` (two shots in one roll with a bane),
`dual_wield` (an extra attack with a one-handed weapon at hand, with a bane) and
`throw_melee` (a one-handed melee weapon thrown up to the strength attribute in meters).
`rest_heal` works on a stretch rest: `dice` extra HP, `wp_dice` extra WP and `amount`
extra conditions cleared. With `wp = 0` it works on every stretch rest; a paid one needs
the "Stretch rest with" button or `abilities` on the rest. `fear_immune` resists a fear
test without the roll for its WP, offered after a failed roll; NPCs and companions use it
on their own. `two_spells` lets a caster cast a second, different spell in the same action.
Effects that wait on missing rules (`school`, `fall`, `water`, `craft`, `smash_object`)
are listed in `src/aigm/rulesets/d20/abilities.py` and show as not built yet.
`[character] abilities` lists the starting character's abilities. Creation adds the
kin's and the profession's ability.

`[magic]` is optional (D-101): `attribute` (every school uses it; its base chance caps
the prepared spells), `schools` (new skill names with no base chance: only a character
trained in one has it), `grimoire` (the item that holds a character's spells),
`level_wp` (WP per power level, default 2), `trick_wp` (default 1), `levels` (highest
power level, default 3), `start_spells` and `start_tricks` (what a new mage picks,
default 3 each) and `metal` (default true: metal armor or a metal weapon at hand blocks
magic). Each `[spells.<name>]` has a `school` (or `general`), `rank`, `trick = true` for
a trick, a one-line `text`, an `effect` code knows, `time` (`action`, `reaction`,
`stretch`, `shift`), `range` (meters, `touch` or `personal`), optional `area` (`sphere`,
`cone`), `duration` (`instant`, `round`, `stretch`, `shift`, `concentration`,
`permanent`), `power = false` for a spell without power levels, `requires` (`word`,
`gesture`, `focus`, `ingredient`), optional `focus` and `ingredient` item names (an
ingredient is used up), and `prerequisite` (spells or schools). Effects not built yet
show on the spell as "needs rules the game doesn't have yet". A creation profession
with `schools` (and no `abilities`) makes a mage: a school, `start_spells` rank 1
spells and `start_tricks` tricks from it or general magic, and the grimoire.
Professions with the same `group` (such as `group = "Mage"` on one profession per
school) show in the creator as one card named after the group, with each profession as
a variant on the facing page (D-126). A `<group>` picture serves every variant without its own.
`[magic] mishaps` is the magical mishap table (D-081): a natural 20 on a casting roll,
first try or pushed, rolls one row. Each row has `text` and an `effect`: `none` (only
told), `condition`, `damage` or `wp_loss` (`dice` per power level), `disease` (`dice`
for the virulence; uses `[disease]`), `other_spell` (another spell the caster knows goes
off instead), `curse` or `animal` (kept on the sheet until a morning roll of 1 on the
`ends` die; `kinds` lists the foe sheets an animal row picks from), `friend`, `backfire`,
`younger` or `older` (one age group in `[creation.ages]`, attributes follow the table),
or `demon` (the GM brings one within a shift).
Spell effects in code (issue #385): `damage`, `heal` and `push` roll `dice`
(`[count, sides]`; each power level beyond 1 adds a die), and `test_harm` makes the
target roll `skill` and takes the dice on a failure. Options: `defence` (`none`,
`dodge`, or `ranged`: dodge, or parry with a shield like a shot; an area spell defaults to
`dodge`, and the GM names who is caught and who dodges), `chain` (dice for each jump to a
random foe near the last), `extra_targets` (a level beyond 1 may hit one more target
instead of adding a die), `only` (natures it works on), `not_monsters`, `not_sizes`,
`ignore_armor`, `ignore_metal`, `damage_type`, `indoors_double` (twice the WP indoors),
`injuries` (`healing` or `any`: a healing spell also heals one severe injury),
`others_only` and `prone` (a push leaves its targets prone). A natural 1's "double" pick
counts the damage or healing twice.
Lasting spells (issue #386) are kept on the target's sheet with an end on the game
clock from `duration`; `concentration` ends when the caster takes another action, is
hurt or gives in to fear. `boost` raises `armor` or `movement` (`amount` a power level),
gives a `boon` on rolls of `boosts`, or adds `dice` to unarmed hits. `hold` stops the
target moving until it breaks free with a roll of `skill` (a boon against power level 1,
a bane against level 3), as its action (`escape = "action"`, a helper gives a boon) or a
free roll each round (`escape = "turn"`). `resist` makes the target roll the WP
attribute the same way: `sleep` (woken by a blow; one who resists still gets
`condition`) or `control` (the victim loses its next turn). `ward` lowers the power of
hostile spells cast at the target by its own; `dispel` ends the strongest running spell
no stronger than itself. `protect` is a reaction spell offered at the defence pause: it
takes `dice` off the blow.
A foe sheet may list `spells` (from `[spells]`) with its school among its `skills`, and a
person's `magic` record picks the pack's spells of their school or general magic. The GM
calls `npc_cast` when such a character casts (issue #331): code checks the spell, spends
the WP, rolls and applies the effect exactly as for a player character; in a fight it is
the caster's turn that round.
Learning (issue #387): a trick takes a stretch and no roll; a spell takes a shift and an
advancement mark on its school, then a roll of the magic attribute with a boon from a
teacher who knows it, or of `[magic] study_skill` (default the attribute) from a found
grimoire. A learned spell must be written into the caster's own grimoire (a shift)
before it can be prepared or read. A new school needs an ability with the `school`
effect, a teacher of it and a week, then a roll of the magic attribute; it starts at its
base chance. `transfer` moves `dice` of WP to the target or, with `direction = "take"`,
from it; an unwilling target gives a bane.
`summon` calls the foe sheet named in `summons` to fight on the caster's side as a
companion (`amount` HP a power level); it leaves when the duration ends or the caster's
concentration breaks. `resurrect` brings back someone dead no longer than `within` allows
for the power level (code records when a character dies); each body gets one try, the
caster loses a point of the WP attribute and the raised lose `amount` levels in each
skill. Per-level numbers (#458): `level_dice` lists the dice for each power level
instead of `dice` plus a die a level (for `transfer`, damage and healing; on a `summon`
of a sheet with an `attacks` table it replaces the `damage` dice of each attack row;
thrown, weapon and prone-damage dice stay as the sheet gives them); `within` can also say `day` or `week`;
`loss_dice` rolls the levels lost once, `loss_skills` limits them to listed skills or the
skills of listed attributes, and `loss_floor` is the lowest a skill drops to. `bind` ties another spell the caster knows into a carried item, to be cast later
with `from_item` and no WP or roll; `charge` stores WP in an item (`amount` a power level),
spent with `wp_from`; `permanence` makes a running spell on the target last for good.

A foe sheet can say `never_breaks = true` for a foe that never flees or
surrenders (issue #317). Any other foe may give up once it is badly hurt (half
its HP or less) most of its side is down, or a foe on its side whose sheet says
`leader = true` is down (issue #370): the AI as GM picks fight on, flee
or surrender, once per reason in a fight.

A foe sheet's optional `aim` (`rob`, `capture`, `kill` or `leave`) is what its
kind usually does once the whole party is down (D-035). The AI as GM picks one
of the four with a reason and code applies it: robbers take every item and
coin and leave, captors take prisoners (a dying character only after a
successful roll of the death rules' `heal_skill`), killers finish the party,
and leavers go. Prisoners are kept with `prisoner_of`: they don't fight, and a
bound player character can't attack or handle gear until freed.

`[items."<name>"]` is optional, one table per item with a rule: `heal = [dice,
sides]` for a potion, `say` for a usage example, and for carrying (issue #323)
`weight` (rows one takes, default 1), `tiny = true` (takes none), `per_row` (how
many share one row) and `capacity` (extra rows it gives, like a backpack; one
such item counts, and it takes no row itself). An item not listed takes one row.

`[money]` is optional: each coin's name and its worth in the smallest coin
(one coin must be worth 1). Characters keep `coins` by name; the extractor
reports coins changing hands like items, and code makes change.

`[errands]` is optional: for each kind of errand (`ask`, `buy`, `scout`,
`deliver`), the skill a person sent off rolls under (D-149). A kind without a
row uses `npc_skill`.

`[carry]` is optional: capacity is `attribute` divided by `divide`, rounded up.
Every `coins_per_row` coins take a row. Weapons, armor, helmet and shield never
count. Over capacity, or carrying a person, the character rolls `attribute` to
move in a fight round or to walk a shift (`pass_time` with `travel`); a failure
stops them. A carrier can't attack.

`[people]` may also give `skill_level` (the level of each skill a named person is
good at), `professions` (professions only people have, besides creation's) and
`schools` (magic schools a person may know). With `skill_level` set, the sheet AI
picks a profession, two to four skills, optionally one ability of that
profession, and magic for a magic user; code checks the picks (D-091).

`combat.at_hand` is the most weapons a character keeps at hand, the one in hand
and a shield included (default 1). The others are kept in `at_hand`. Drawing,
swapping, putting away and dropping are free on the character's turn; picking up
from the ground or the pack and putting armor or a helmet on or off take the
action (#324). What is dropped in a fight lies in the fight's `ground` list.

`[creation]` (D-055) also takes, for issue #325: a `weight` on any kin,
profession or age (the "Roll for it" option and Roll the rest use it); per-kin
`names`, `movement` and `languages`; per-profession `nicknames`; kits with
`weapons` (first in hand, the rest at hand; an entry that is a list is a choice of one
weapon, picked like a `choose` line, #457), `helmet`, `choose` (lines to pick one
item from), and `food` and `coins` dice; `attribute_floor`; `food_item` and
`coin` (what kit food and coins are); `movement.attribute` with `movement.rows`
of `up_to` and `change`; and `[creation.ready.<name>]` drafts the player can take
whole as ready-made characters. A kin gives its kin ability as `ability = "<name>"`,
or several as `abilities = [...]` (#455); a character of that kin starts with all of them.

A `d20_dr` pack takes ready-made heroes too, as `[creation.ready."<name>"]`: a whole
character with class, numbers, gear, traits, a `text` for the player who is choosing and
`facts` about their past. The fields are listed at the top of
`src/aigm/rulesets/d20_dr/creation.py`.

Trade (D-092, #326): an item can give `price` (in the smallest coin) and
`supply` (`common`, `uncommon`, `rare` or `unique`). `[services."<name>"]` have
a `price`, and optionally `effect = "healer"` (that healer's next care succeeds)
or `effect = "drink"` with a `limit` a shift, or `effect = "groom"` (a bath or
haircut: heals one condition, at most once in `limit` days, issue #407), or
`effect = "bodyguard"` with a foe `sheet` for the guard's stats and `limit` days a payment
(the guard travels as a companion until the hire ends). An item's `daily = { item, count }`
gives that item each new day, such as a goat's milk; `daily = { item, dice = [n, sides] }`
rolls the amount each day instead (#459). `[trade]` gives the haggling
`skill`, `haggle` (percent a won roll moves the next price), `sell` (percent of
the price a seller gets) and `drunk` (the condition past the drink limit, or a list the drinker picks from,
the first by default, #459).

Items that change rolls (#327): an item can give `boon` and `bane` (skills or
attributes it helps or hinders when it matters and is carried), `needed` (a bane
without it), `required` (no roll without it) and `reach` (an attribute: it works
up to that many meters, with a bane up to twice as far). `counts_as` lists items it also counts as, so a
better tool meets another's `needed` or `required` (#459). The intent AI names the
items that matter on a test; code checks what is carried. `[death] bandage`
names the item a life-saving try uses up; without one the try has a bane, and
carried items with a `boon` on the healing skill help it.

## Journeys, mounts and vehicles (issue #373, D-097)

An optional `[journey]` table runs travel by the shift: `skill` (pathfinding),
`km` and `mounted_km` per shift, `shifts` of travel a day, `most` with a forced
march, `forced` (the condition a forced march gives), optional `map` and
`spyglass` items, `terrain` kinds (`percent` of the distance, `path` for a road
where nobody gets lost, `bane` for very hard ground) and `mishaps`, the rows a
failed pathfinding roll draws from. A mishap row has `text` and any of:
`progress` (`half`, `none`), `lost`, `who` (`all`, `random`, `pathfinder`),
`roll` (a skill; only failures suffer the rest), `help`, `repeat`, `damage`,
`reduce` (item = damage it takes off), `condition` (or `any`), `unless` (an
item that spares its carrier), `swap` (`from` items that become `to`) and
`drop` (a random carried item is lost). With `encounter` (die sides), code
rolls that die each shift of travel and once each shift rest the party camps in
the `wild`; at `encounter_on` (default 1) or lower the party meets something,
from the setting's table for the region or made up by the GM (D-119, D-206).
See the sample pack.

An optional `[mounts.<item>]` table gives an animal or vehicle `riders`,
`carry` (extra inventory rows for its owner) and `pullers` (animals a vehicle
needs before it carries anything). A party rides only when its animals seat
everyone. Mark the item itself `tiny = true` in `[items]` so it takes no row.

## Making camp and inn beds (issue #374)

A shift rest says `where`: `wild` or `roof`. With an optional `[camp]` table
(`skill`, `bedding` item, `tents` = item and how many sleep in it), each sleeper
in the wild rolls `skill`, with a bane without the bedding; a failure means no
sleep and no shift rest. The first sleeper carrying a tent rolls with a boon,
and their success gives that many sleepers a place without a roll; if they
fail, the others roll for themselves. A service with `effect = "lodging"`
records a bed for that night; with `snore` (die sides) the room rolls that die
once a shift and on a 1 nobody in it sleeps. Unsafe places still refuse the
rest, as before.

## Food in the wild (issue #375)

An optional `[food]` table runs the `forage` action: `skill` (tracking,
gathering and cooking; `skills` can name another one for `hunt`, `fish`, `gather`
or `cook`, #456), the `ration`, `raw_meat` and `plants` items, `gather`
dice, `cook_most` (raw rations cooked in a shift without a proper kitchen),
`kitchen` items (a boon on cooking), `seasons` with `bane_season` and
`boon_season` for gathering, `traps` (item = whether one is used up),
`fishing` (item = dice of rations) and `animals`, the hunting table (`name`,
`rations` dice, `trap = false` when no trap takes it, `attacks = true` when it
turns on a failed hunter). Hunting, fishing, gathering and cooking take a
shift. An item's `slaughter` dice make it a food animal, and `raw = "meat"` or
`"plant"` marks food eaten raw: when such items are on the `[hunger] food`
list, a day's meal takes cooked food first, then two raw plant rations, then
one raw meat ration, which risks `[food] raw_disease` (a name from
`[diseases]`).

Finer weapon rules (issue #408) come from an optional `[gear]` table:
`two_hands` (strength a one-handed weapon needs less when held in both hands with
the other hand free), `disarm_away` (sides of the die of meters a disarmed weapon
lands off), `many_legs` (a foe `nature` word that gives toppling it a bane),
`marbles` and `marbles_range` (an item thrown at a humanoid foe in range; its next
move takes an evade roll or it falls) and `mastercrafted = { price, requires,
durability }` (code adds a "Mastercrafted <weapon>" for every weapon, with its
price times `price`, its strength need less `requires` and its durability more).
Without the table these rules are off. Code also applies, with no numbers: a
shield parries with the best strength-based melee skill and can strike; piercing
blows never break a parry; a melee blow armor stops whole can break the weapon;
a failed grapple knocks the grappler down; and the holder's unarmed blow has a
boon and can't be parried or dodged.

## Treasure deck (D-134, D-135, issue #569)

A pack may hold a private `[[treasures]]` deck. A setting place with
`treasure = N` gets N cards, drawn with the seeded dice the first time the party
is there.

- A plain card has an `id`, an `item` (any gear, or a coin name) and a `count`:
  a whole number or dice such as `"2d6"`, or dice times a number such as
  `"2d6x10"`. It goes back into the deck.
- Instead of an `item`, a card may list a `table` of 2 to 20 items; code rolls one
  die the size of the list. A plain card's entry may start with its own count,
  such as `"10 silver"`; a special card's entries are base items only.
- A special card has `special = true`, an `id` and a `category`: `weapon`,
  `armor`, `worn`, `carried`, `potion` or `clue`. It may also name the base
  `item` (a weapon or an armor or helmet the pack knows, for those two) and one
  `effect` from its category's list, with the `spell` or `skill` that effect
  needs. Whatever it leaves open, the AI picks when the find is first named,
  and code refuses a pick off the list.
  - weapon: `mastercrafted`, `spell`, `damage_bonus`
  - armor: `mastercrafted`, `spell`, `armor_bonus`
  - worn: `store_wp`, `spell`, `skill_boon`
  - carried: `spell`, `skill_boon`, `scroll`
  - potion: `heal`, `cure`, `spell_once`
  - clue: `clue`
- A drawn special card does not come back in the same game. A scroll and every
  potion are gone after one use; other special finds are never used up.
- A special card with `deck = false` is never drawn at random. Only a setting
  place that names it by its `id` lays it (D-142), as the pack's legendary items
  are. Such a card names one `item`, not a table.

Keep card text from a published game in the private pack (golden rule 5).
