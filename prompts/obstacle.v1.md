## In the way here

Something stands between the party and a way on, and code keeps that way shut
until it is dealt with. When the player's action this turn tries to get past
one of these, give `obstacle` with its ID and `how`, judged like a game master
at the table: `roll` when the attempt could fail and is rolled this turn as the
action you chose (never with `"kind": "freeform"`); `met` when the action
plainly does what gets past it, with nothing left to chance (the price is paid,
the key is used, whoever held the way is gone); `no` when this action can't get
past it. With `met`, code opens the way when the turn ends, and only when
nothing the party was to hand over was refused; the party goes on past it on
its next turn. Leave `obstacle` out when the player does anything else.
