"""The pirate world's part in a turn: who does what at which moment (D-383).

The rules of each part are in its own module: captains (D-364, D-371, D-372), nations (D-376),
what is built together (D-364), service under a captain (D-382), meetings at sea (D-374), ships'
holds (D-264), ships that hunt the party (D-298), keepsakes (D-291) and sailing (D-238).
"""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence

from aigm.core import Event, GameState, Leg
from aigm.core.board import Board, Ways
from aigm.core.worldmap import Atlas
from aigm.dice import Dice
from aigm.pipeline.battlefields import kept_maps
from aigm.pipeline.plan import plan_day
from aigm.pipeline.world import BoardMaker, Moment, World
from aigm.ruleset import (
    JSON,
    Action,
    Coins,
    Ruleset,
    StateDelta,
)
from aigm.rulesets.d20_dr.decks import Decks, lash, man
from aigm.rulesets.d20_dr.offers import (
    Boardings,
    CaptainShips,
    Reckoned,
)
from aigm.rulesets.d20_dr.prompts import load_fragment, load_prompt
from aigm.rulesets.d20_dr.world.captains import (
    CAPTAIN_SCHEMA,
    CAPTAINS,
    captain_lines,
    captain_slots,
    captains_brief,
    in_port_deltas,
    party_weight,
    risen_deltas,
    start_deltas,
)
from aigm.rulesets.d20_dr.world.crowns import (
    crown_brief,
    crown_deltas,
    crown_lines,
    crown_schema,
    crown_upkeep,
)
from aigm.rulesets.d20_dr.world.developments import (
    DEVELOPMENTS_SCHEMA,
    days_due,
    development_deltas,
    development_slots,
    entrance_deltas,
)
from aigm.rulesets.d20_dr.world.holds import (
    CARGO,
    CARGO_SCHEMA,
    cargo_deltas,
    holds_brief,
    holds_report,
)
from aigm.rulesets.d20_dr.world.keepsakes import (
    KEEPSAKES,
    KEEPSAKES_SCHEMA,
    keepsake_deltas,
    keepsakes_text,
)
from aigm.rulesets.d20_dr.world.meetings import vessel_deltas
from aigm.rulesets.d20_dr.world.passages import (
    helm_of,
    passage_lines,
    passages_brief,
    ship_weather,
    with_waters,
    with_way,
)
from aigm.rulesets.d20_dr.world.pursuers import (
    LET_GO,
    LET_GO_SCHEMA,
    hunting,
    let_go_deltas,
    pursuers_text,
)
from aigm.rulesets.d20_dr.world.service import (
    bound_deltas,
    seeking_brief,
    service_brief,
    service_deltas,
    service_lines,
    service_schema,
    service_upkeep,
)
from aigm.rulesets.d20_dr.world.voyages import Sea
from aigm.rulesets.d20_dr.world.works import (
    WORKS,
    coins_moved,
    open_works,
    work_deltas,
    work_lines,
    work_schema,
    works_lines,
)

DECKS = "decks"
"""The setting pack's field that names the file of the ships' deck plans (D-261)."""


class PirateWorld(World):
    built = {WORKS: ("name", "built")}
    fields = {CARGO: CARGO_SCHEMA}

    def __init__(self) -> None:
        self._rise = load_prompt("captain", 2)  # thinks up the light captains (D-371)
        self._live = load_prompt("developments", 1)  # what they do offstage (D-372)
        self._captains = captain_lines()
        self._crowns = crown_lines()
        self._works = work_lines()
        self._service = service_lines()
        self._work = load_fragment("work", 1)
        self._crown = load_fragment("crown", 1)
        self._serve = load_fragment("serve", 1)
        self._sailed = load_fragment("sailed", 4)
        # A ship in sight, a captured one whose cargo is known, and one still to look into.
        looks = (("hold_seen", 1), ("hold_aboard", 1), ("hold", 2))
        self._looks = tuple(load_fragment(*look) for look in looks)
        self._hold_report = load_fragment("hold_report", 2)
        self._papers = load_fragment("papers", 1)  # a cabin just searched (D-268)
        self._captured = load_fragment("captured", 1)  # a crew just taken prisoner (D-290)
        self._keepsakes = load_fragment("keepsakes", 1)
        self._keepsakes_report = load_fragment("keepsakes_report", 1)
        self._let_go = load_fragment("let_go", 1)

    def asks(self, state: GameState, at: Moment) -> tuple[str, JSON]:
        text = ""
        works = work_schema(state)
        if works:  # what is being built together here (D-364)
            text += "\n\n" + self._work + "\n" + works_lines(state)
        crown = crown_schema(state, *_bargains(state, at))
        if crown:  # what the officials here would settle with the player (D-376)
            text += "\n\n" + self._crown
        serve = service_schema(state, at.ruleset)
        if serve:  # signing on with a captain here, or leaving (D-382)
            text += "\n\n" + self._serve
        text += seeking_brief(state, at.ruleset, self._service["seeking"])
        return text, {**works, **crown, **serve}

    def days_pass(self, state: GameState, at: Moment) -> GameState:
        """New captains when many are missing, or else what they did in the days that passed: at
        most one call a turn, both by the game master (D-371, D-372). A failed call is logged
        with no text, and the next day tries again."""
        day, pcs = _day(state, at), state.pcs(at.player_id)
        state = at.lay(state, vessel_deltas(state, at.ruleset, day, self._captains))  # D-374
        state = at.lay(state, crown_upkeep(state, day))  # letters ended, heads to claim (D-376)
        begun, wanted = start_deltas(state, day)
        deltas: list[StateDelta] = []
        bad: list[tuple[object, str]] = []
        if at.ask is None:
            pass
        elif wanted:
            state = at.lay(state, begun)
            slots = captain_slots(state, at.story())
            text = at.ask(CAPTAINS, self._rise, slots, CAPTAIN_SCHEMA)
            deltas, bad = risen_deltas(text, state, day, at.dice)
        elif (days := days_due(state, day)) is not None:
            party = party_weight(state, at.ruleset, pcs)
            size = at.ruleset.clock_units()[-1].size
            sea = isinstance(at.ruleset, CaptainShips)
            sea = sea and helm_of(at.ruleset, state, at.atlas) is not None
            slots = development_slots(state, day, days, pcs, party, size, at.story(), at.mix(), sea)
            text = at.ask(CAPTAINS, self._live, slots, DEVELOPMENTS_SCHEMA)
            deltas, bad = development_deltas(text, state, day, days, pcs, sea, self._crowns)
        else:
            deltas = begun
        state = at.lay(state, deltas, bad)
        return at.lay(state, in_port_deltas(state))  # somebody new to meet (D-371)

    def comes(self, state: GameState, at: Moment) -> tuple[list[StateDelta], str]:
        """A captain who set out to meet the heroes (D-372)."""
        size, pcs = at.ruleset.clock_units()[-1].size, state.pcs(at.player_id)
        return entrance_deltas(state, pcs, _day(state, at), size, self._captains["enters"])

    def settles(
        self, state: GameState, at: Moment, intent: object, acting: str, able: bool
    ) -> tuple[GameState, str, dict[str, dict[str, int]]]:
        pcs, day = state.pcs(at.player_id), _day(state, at)
        # Whom the party serves: orders closed since, and whether it still does (D-382).
        kept_up, told = service_upkeep(state, at.ruleset, pcs, day, self._service)
        state = at.lay(state, kept_up)
        if not able:
            return state, told, {}
        coins = at.ruleset.coin_units() if isinstance(at.ruleset, Coins) else {}
        # Silver for what is built together here, and what a captain answers (D-364).
        unpaid = state
        paid, text = work_deltas(intent, state, acting, pcs, coins, day, self._works)
        state, told = at.lay(state, paid), told + text
        served, text = service_deltas(  # signing on, shares in port, leaving (D-382)
            intent, state, at.ruleset, pcs, day, at.dice, self._service
        )
        state, told = at.lay(state, served), told + text
        moved = coins_moved(unpaid, state, state.pcs(at.player_id), coins)
        settled, text = crown_deltas(  # with the officials of a port (D-376)
            intent, state, acting, pcs, coins, day, *_bargains(state, at), self._crowns
        )
        return at.lay(state, settled), told + text, moved

    def tells(self, state: GameState, at: Moment, here: Collection[str]) -> tuple[GameState, str]:
        """What is said of the captains and any who are here (D-364), then what nations have
        settled, where it shows (D-376)."""
        day, party = _day(state, at), party_weight(state, at.ruleset, state.pcs(at.player_id))
        heard, told = captains_brief(state, here, day, self._captains, party)
        state = at.lay(state, told)
        posted, told = crown_brief(state, day, here, *_bargains(state, at), self._crowns)
        return at.lay(state, told), heard + posted

    def shows(self, state: GameState, settled: str) -> str:
        text = ""
        if open_works(state):
            text += "\nBeing built here together (code counts the silver):\n"
            text += works_lines(state)
        return text + settled + service_brief(state, self._service)

    def reported(self, state: GameState) -> Sequence[StateDelta]:
        """An order taken now is where the captain's ship may sail from now on (D-382)."""
        return bound_deltas(state)

    def way(
        self, action: Action, state: GameState, ruleset: Ruleset, atlas: Atlas | None
    ) -> Action:
        return with_way(action, state, atlas, ruleset)

    def ground(
        self, action: Action, state: GameState, ruleset: Ruleset, atlas: Atlas | None
    ) -> Action:
        return with_waters(action, state, atlas, ruleset)

    def board(
        self, state: GameState, ruleset: Ruleset, own: Mapping[str, object], player_id: str
    ) -> BoardMaker | None:
        """Two ships lashed together, when both have a deck plan (D-261). A pair that was fought
        on keeps its map (D-249)."""
        decks = own.get(DECKS)
        if not isinstance(decks, Decks) or not isinstance(ruleset, Boardings):
            return None
        pair = ruleset.lashed_ships(state.to_json(), state.pcs(player_id)[0])
        if pair is None or not all(map(decks.plan, (pair.ours, pair.theirs))):
            return None

        def make(sides: tuple[int, int], ways: Ways, dice: Dice) -> Board | None:
            known = kept_maps(state, pair.theirs.place).get(pair.map_id)
            board = man(known, pair, sides, ways) if known is not None else None
            return board or lash(decks, pair, sides, ways, dice)

        return make

    def hunting(self, state: GameState, ruleset: Ruleset) -> Collection[str]:
        return hunting(state, ruleset)

    def between(self, last: Event | None) -> tuple[Sequence[str], str]:
        return passage_lines(last), passages_brief(last, self._sailed)

    def carries(self, state: GameState, ruleset: Ruleset, done: Sequence[JSON]) -> str:
        text = holds_brief(state, ruleset, *self._looks)
        if any(d.get("papers") is True for d in done):
            text += f"\n{self._papers}"
        if any(d.get("captured") is True for d in done):
            text += f"\n{self._captured}"
        return text + keepsakes_text(state, ruleset, self._keepsakes)

    def sky(self, state: GameState, ruleset: Ruleset, atlas: Atlas | None, seed: int) -> str:
        return ship_weather(ruleset, state, atlas, seed)

    def reports(self, state: GameState, ruleset: Ruleset) -> tuple[str, JSON]:
        """What a ship in sight or a captured one carries, until someone has said (D-268), what
        the beaten had on them, and whether a ship that hunts the party lets it go."""
        text, fields = "", {}
        for part, name, schema in (
            (holds_report(state, ruleset, self._hold_report), CARGO, CARGO_SCHEMA),
            (keepsakes_text(state, ruleset, self._keepsakes_report), KEEPSAKES, KEEPSAKES_SCHEMA),
            (pursuers_text(state, ruleset, self._let_go), LET_GO, LET_GO_SCHEMA),
        ):
            if part:
                text += part
                fields[name] = schema
        return text, fields

    def told(self, state: GameState, at: Moment, output: object) -> GameState:
        for settle in (keepsake_deltas, let_go_deltas, cargo_deltas):
            state = at.lay(state, *settle(output, state, at.ruleset))
        return state

    def sea(
        self,
        ruleset: Ruleset,
        state: GameState,
        atlas: Atlas | None,
        pcs: Collection[str],
        last: Leg | None,
        refusal: str,
        seed: int,
    ) -> Sea | None:
        return Sea.of(ruleset, state, atlas, pcs, last, refusal, seed)


def _day(state: GameState, at: Moment) -> int:
    units = at.ruleset.clock_units()
    return plan_day(state, units) if units else 0


def _bargains(state: GameState, at: Moment) -> tuple[bool, list[str]]:
    """For business with a port's officials: whether the party has a ship, and who here can't
    resist being handed over."""
    now, pcs = state.to_json(), state.pcs(at.player_id)
    ship = isinstance(at.ruleset, Reckoned) and at.ruleset.reckoned(now)[0] > 0
    helpless = [
        c
        for c in state.scene.present
        if c not in pcs and at.ruleset.cannot_act(Action("wait", c), now) is not None
    ]
    return ship, helpless
