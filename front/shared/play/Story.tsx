import { useEffect, useLayoutEffect, useRef, useState } from "preact/hooks";
import { type Playing, type RollCard, story, type Turn } from "../api";
import type { Game } from "./game";

const capital = (text: string) => text.charAt(0).toUpperCase() + text.slice(1);

interface Result {
  title: string;
  text: string;
  /** The number that was rolled, when one die decided it. */
  rolled?: number;
}

/** The deciding die: the first one, unless another like it was thrown beside it. */
function decided([first, ...others]: RollCard["dice"]): number | undefined {
  return others.some((die) => die.sides === first.sides) ? undefined : first?.face;
}

/** What the rules made of a turn, one line each: in the game's own words when it gives cards. */
function results({ test, attacks, cards, items }: Turn): Result[] {
  const blow = (a: Turn["attacks"][number], otherwise: string) =>
    ({ title: `${a.attacker} → ${a.target}`, text: a.hit ? `Hit, ${a.damage || "no"} damage` : otherwise });
  const left = [...attacks]; // two foes can share a name, so each blow is told once
  const lines: Result[] = cards.map(({ title, outcome, health, parts, dice }) => {
    const at = left.findIndex((a) => title.startsWith(`${a.attacker} → ${a.target}`));
    const [attack] = at < 0 ? [] : left.splice(at, 1);
    const rolled = decided(dice);
    if (attack && health.length === 0) return { ...blow(attack, outcome), rolled };
    const cost = health.map((h) => `${h.name} ${h.before} → ${h.after}`);
    const damage = parts.find((part) => part.label === "Damage")?.total;
    if (damage && cost.length === 0) cost.push(`${damage === "0" ? "no" : damage} damage`);
    return { title, text: [outcome, ...cost].join(", "), rolled };
  });
  if (lines.length === 0) {
    if (test && test.success !== null)
      lines.push({ title: capital(test.text), text: test.success ? "Success" : "Failure" });
    lines.push(...attacks.map((a) => blow(a, "Miss")));
  }
  return [
    ...lines,
    ...items.map((i) => ({
      title: i.who,
      text: `${i.count > 0 ? "+" : "−"}${Math.abs(i.count)} ${i.item}`,
    })),
  ];
}

function Results({ rows }: { rows: Result[] }) {
  if (rows.length === 0) return null;
  const sealed = rows.some((row) => row.rolled !== undefined);
  return (
    <ul class="plain result">
      {rows.map(({ title, text, rolled }) => (
        <li>
          {sealed && (
            <span class={rolled === undefined ? "seal none" : "seal"}>
              {rolled !== undefined && (
                <span>
                  <span class="hidden">Rolled </span>
                  {rolled}
                </span>
              )}
            </span>
          )}
          <span>
            <strong>
              {title}
              <span class="hidden">:</span>
            </strong>{" "}
            {text}
          </span>
        </li>
      ))}
    </ul>
  );
}

function Card({ card }: { card: RollCard }) {
  return (
    <li>
      <strong>
        {card.title}: {card.outcome}
      </strong>
      {card.subtitle && <span class="muted"> {card.subtitle}</span>}
      <ul class="plain">
        {card.parts.map((part) => (
          <li>
            {part.label} {part.total}
            {part.lines.length > 0 && (
              <span class="muted">
                {" "}
                ({part.lines.map((row) => `${row.label} ${row.value}`).join(", ")})
              </span>
            )}
          </li>
        ))}
        {card.versus && (
          <li>
            {card.versus.roll} against {card.versus.target}, {card.versus.margin}
          </li>
        )}
        {card.health.map((h) => (
          <li>
            {h.name}: {h.before} → {h.after}
          </li>
        ))}
        {card.notes.map((note) => (
          <li>{note}</li>
        ))}
      </ul>
    </li>
  );
}

function Rolls({ turn, open }: { turn: Turn; open: boolean }) {
  if (turn.rolls.length === 0) return null;
  const dice = (
    <ul class="plain">
      {turn.rolls.map((roll) => (
        <li>
          {roll.label}: {roll.results.join(", ")} <span class="muted">d{roll.sides}</span>
        </li>
      ))}
    </ul>
  );
  if (turn.cards.length === 0 || open) {
    return (
      <details class="fold" open={open}>
        <summary>The rolls ({turn.rolls.length})</summary>
        {dice}
      </details>
    );
  }
  return (
    <details class="fold">
      <summary>The rolls</summary>
      <ul class="plain">
        {turn.cards.map((card) => (
          <Card card={card} />
        ))}
      </ul>
      <details class="fold">
        <summary>All dice this turn ({turn.rolls.length})</summary>
        {dice}
      </details>
    </details>
  );
}

export function label({ actor, turn, pressed, words }: Turn): string {
  return [actor, `Turn ${turn}`, pressed && words].filter(Boolean).join(" · ");
}

interface EntryProps {
  turn: Turn;
  waiting?: boolean;
  apart?: boolean;
}

/** One turn. A `waiting` one keeps its rolls open, since they are all there is to read.
    One that stands `apart` from the story, under a line that names it, is nobody's place in it. */
export function Entry({ turn, waiting = false, apart = false }: EntryProps) {
  // A large first letter where the party comes to a new place, on its description if it has one.
  const cap =
    apart || !turn.entered || turn.entered.description
      ? -1
      : turn.narration.findIndex((part) => !part.speaker);
  const place = apart ? {} : { id: `turn-${turn.turn}`, tabIndex: -1 };
  return (
    <article {...place} aria-label={`Turn ${turn.turn}`}>
      {!apart && <p class="muted">{label(turn)}</p>}
      {!turn.pressed && <blockquote>{turn.words}</blockquote>}
      <Results rows={results(turn)} />
      <Rolls turn={turn} open={waiting} />
      {turn.entered?.description && (
        <div class="arrival">
          <h2>{turn.entered.name}</h2>
          <p class={apart ? undefined : "cap"}>{turn.entered.description}</p>
        </div>
      )}
      {turn.narration.map(({ speaker, manner, runs }, at) => (
        <p class={speaker ? "speech" : at === cap ? "cap" : undefined}>
          {speaker && (
            <span class="speaker">
              {speaker}
              {manner && <em> – {manner}</em>}
            </span>
          )}
          {runs.map(({ text, bold, italic }) => {
            const said = italic ? <em>{text}</em> : text;
            return bold ? <strong>{said}</strong> : said;
          })}
        </p>
      ))}
    </article>
  );
}

/** The latest result alone, for a folded story. */
export function Latest({ state }: { state: Playing }) {
  const turn = state.waiting?.turn ?? state.turns.at(-1);
  if (!turn) return null;
  return (
    <div class="latest" id={`turn-${turn.turn}`} tabIndex={-1}>
      <p class="muted">{label(turn)}</p>
      <Results
        rows={
          state.waiting
            ? turn.rolls.map((roll) => ({ title: roll.label, text: roll.results.join(", ") }))
            : results(turn)
        }
      />
    </div>
  );
}

/** The turns this device has read, with no gap between them. */
function useTurns(state: Playing, more: Turn[] = []) {
  const kept = useRef(new Map<number, Turn>());
  for (const turn of kept.current.keys()) if (turn > state.turn) kept.current.delete(turn);
  // Turns that were taken back and played anew while this device was away: read them all again.
  const replayed = ({ turn, words }: Turn) => (kept.current.get(turn)?.words ?? words) !== words;
  if (state.turns.some(replayed)) kept.current.clear();
  for (const turn of [...more, ...state.turns]) kept.current.set(turn.turn, turn);
  const turns: Turn[] = [];
  for (let n = state.turn; kept.current.has(n); n--) turns.unshift(kept.current.get(n)!);
  return { turns, keep: (more: Turn[]) => more.forEach((t) => kept.current.set(t.turn, t)) };
}

/** A turn to show, with every turn from there to the newest. */
export interface Place {
  turn: number;
  turns: Turn[];
}
interface StoryProps {
  game: Game;
  state: Playing;
  place: Place | null;
  onShown(): void;
}

/** The story, newest turn last. It scrolls on its own. */
export function Story({ game, state, place: asked, onShown }: StoryProps) {
  const log = useRef<HTMLDivElement>(null);
  const { turns, keep } = useTurns(state, asked?.turns);
  const [asking, setAsking] = useState(false);
  const [failed, setFailed] = useState("");
  const [behind, setBehind] = useState(false);
  const atEnd = useRef(true);
  const fromEnd = useRef<number | null>(null);
  /** The turn that the page itself put in view, until the player moves away from it. */
  const placed = useRef({ turn: 0, top: 0, size: "" });
  const size = () => `${log.current?.scrollHeight} ${log.current?.clientHeight}`;
  const { waiting } = state;
  const { sending } = game;
  const newest = waiting ? waiting.turn.turn : state.turn;
  const first = turns[0]?.turn ?? 1;

  const put = (turn: number) => {
    log.current?.querySelector(`#turn-${turn}`)?.scrollIntoView({ block: "start" });
    placed.current = { turn, top: log.current?.scrollTop ?? 0, size: size() };
    scrolled();
  };
  const goTo = (turn: number) => {
    put(turn);
    setBehind(false);
  };
  // What the player can do grows and shrinks below, which must not hide the turn being read.
  const place = useRef(() => {});
  place.current = () => {
    if (placed.current.turn) put(placed.current.turn);
  };
  useEffect(() => {
    const watch = new ResizeObserver(() => place.current());
    watch.observe(log.current!);
    // Its text too: the lettering comes late, and the player can change its size.
    watch.observe(log.current!.firstElementChild!);
    return () => watch.disconnect();
  }, []);

  // A new turn is read from its first line. Someone who reads further up is left alone.
  useLayoutEffect(() => {
    if (atEnd.current) goTo(newest);
    else setBehind(true);
  }, [newest]);
  const played = useRef(game.played); // steps from before the story was unfolded don't count
  useEffect(() => {
    if (game.played > played.current) goTo(newest);
    played.current = game.played;
  }, [game.played]);
  useEffect(() => {
    if (!sending?.words) return;
    placed.current.turn = 0;
    log.current?.scrollTo(0, log.current.scrollHeight);
  }, [sending]);
  // The same turn can get more text.
  useEffect(scrolled, [state]);
  // Earlier turns go in above without moving what is being read.
  useLayoutEffect(() => {
    if (fromEnd.current === null || !log.current) return;
    log.current.scrollTop = log.current.scrollHeight - fromEnd.current;
    fromEnd.current = null;
  }, [first]);
  useLayoutEffect(() => {
    if (!asked) return;
    goTo(asked.turn);
    log.current?.querySelector<HTMLElement>(`#turn-${asked.turn}`)?.focus({ preventScroll: true });
    onShown();
  }, [asked]);

  async function earlier() {
    if (asking) return;
    setAsking(true);
    setFailed("");
    try {
      // Pages are 50 turns, counted from the newest.
      const page = await story(state.campaign, Math.floor((state.turn - first + 1) / 50) + 1);
      const view = log.current!;
      fromEnd.current = view.scrollHeight - view.scrollTop;
      keep(page.turns);
    } catch (error) {
      setFailed((error as Error).message);
    }
    setAsking(false);
  }

  function scrolled() {
    const view = log.current;
    if (!view) return;
    // With the same text in the same room it was the player who scrolled.
    const { top, size: then } = placed.current;
    if (Math.abs(view.scrollTop - top) > 2 && size() === then) placed.current.turn = 0;
    // At the end: the last line of the newest turn is in view, so there is nothing left to read.
    atEnd.current = view.scrollHeight - view.scrollTop - view.clientHeight < 40;
    if (atEnd.current) setBehind(false);
  }

  return (
    <div class="story">
      <div
        class="log"
        ref={log}
        role="region"
        aria-label="The story"
        aria-busy={game.writing}
        tabIndex={0}
        onScroll={scrolled}
        onClick={() => (placed.current.turn = 0)} // what the player opens grows where it is
      >
        <div>
          {first > 1 && (
            <p>
              <button type="button" onClick={earlier} aria-disabled={asking}>
                {asking ? "Getting earlier turns…" : "Show earlier turns"}
              </button>
            </p>
          )}
          <p class="error" role="alert">
            {failed}
          </p>
          {first === 1 && state.opening && <p class="opening cap">{state.opening}</p>}
          {turns.length === 0 && !waiting && !sending && (
            <p class="muted">The story starts with your first turn.</p>
          )}
          {turns.map((turn) => (
            <Entry key={turn.turn} turn={turn} />
          ))}
          {waiting && <Entry key={waiting.turn.turn} turn={waiting.turn} waiting />}
          {sending?.words && (
            <article aria-label="Your turn">
              {sending.typed ? <blockquote>{sending.words}</blockquote> : <p class="muted">{sending.words}</p>}
            </article>
          )}
        </div>
      </div>
      {behind && (
        <button type="button" class="behind" onClick={() => goTo(newest)}>
          New turn below
        </button>
      )}
    </div>
  );
}
