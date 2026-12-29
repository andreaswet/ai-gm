import { useLayoutEffect, useRef, useState } from "preact/hooks";
import { type Excerpt, search, storySince, type Turn } from "../api";
import { Sheet } from "./Sheet";
import { Entry, label, type Place } from "./Story";

interface Found {
  words: string;
  page: number;
  pages: number;
  total: number;
  turns: (Turn & { excerpt: Excerpt })[];
}

const SEARCH = 0;
const MORE = -1;

interface Props {
  campaign: string;
  empty: boolean;
  onClose(): void;
  /** Close, and show a turn in the story. */
  onPlace(place: Place): void;
}

/** Looks up earlier turns by the words in them. It opens empty each time. */
export function Journal({ campaign, empty, onClose, onPlace }: Props) {
  const [words, setWords] = useState("");
  const [found, setFound] = useState<Found | null>(null);
  const [asking, setAsking] = useState(false);
  const [going, setGoing] = useState(0);
  /** What went wrong, and `at` which button: a turn's, or one of the two below. */
  const [failed, setFailed] = useState<{ line: string; at: number } | null>(null);
  const said = useRef<HTMLHeadingElement>(null);
  const list = useRef<HTMLOListElement>(null);
  /** The first result that came last, which gets the focus. */
  const [from, setFrom] = useState(0);

  useLayoutEffect(() => {
    if (from === 0) said.current?.focus();
    else list.current?.children[from]?.querySelector("summary")?.focus();
  }, [found]);

  const alert = useRef<HTMLParagraphElement>(null);
  useLayoutEffect(() => alert.current?.scrollIntoView({ block: "nearest" }), [failed]);

  async function look(find: string, page: number) {
    if (asking) return;
    setFailed(null);
    if (!find) return setFound(null);
    setAsking(true);
    try {
      const got = await search(campaign, find, page);
      // A turn played since the first page moves the others down, so one can come twice.
      const kept = page === 1 ? [] : found!.turns;
      const fresh = got.turns.filter((turn) => !kept.some((had) => had.turn === turn.turn));
      setFrom(kept.length);
      setFound({ words: find, page, pages: got.pages, total: got.total_turns, turns: [...kept, ...fresh] });
    } catch (error) {
      setFailed({ line: (error as Error).message, at: page === 1 ? SEARCH : MORE });
      if (page === 1) setFound(null); // or the old results stand under the new words
    }
    setAsking(false);
  }

  async function go(turn: number) {
    if (going) return;
    setGoing(turn);
    setFailed(null);
    try {
      // A few turns before it too, to see what led to it.
      const { turns } = await storySince(campaign, Math.max(turn - 5, 1));
      if (!turns.some((t) => t.turn === turn)) throw new Error("That turn was taken back.");
      onPlace({ turn, turns });
    } catch (error) {
      setFailed({ line: (error as Error).message, at: turn });
      setGoing(0);
    }
  }

  const wrong = (at: number) =>
    failed?.at === at && (
      <p class="error" role="alert" ref={alert}>
        {failed.line}
      </p>
    );

  if (empty)
    return (
      <Sheet title="Journal" full onClose={onClose}>
        <p class="muted">Nothing to search yet. The story starts with your first turn.</p>
      </Sheet>
    );
  return (
    <Sheet title="Journal" full onClose={onClose}>
      <form
        role="search"
        class="find"
        onSubmit={(event) => {
          event.preventDefault();
          look(words.trim(), 1);
        }}
      >
        <label class="field">
          <span>Find in the story</span>
          <input
            type="search"
            enterkeyhint="search"
            maxLength={80}
            autoFocus
            value={words}
            onInput={(event) => setWords(event.currentTarget.value)}
          />
        </label>
        <button aria-disabled={asking}>{asking ? "Searching…" : "Search"}</button>
      </form>
      {wrong(SEARCH)}
      {!found && (
        <p class="muted">
          Type a name or a word. What was said, what you wrote, results and throws are searched.
        </p>
      )}
      {found && (
        <h3 tabIndex={-1} ref={said}>
          {found.total === 0
            ? `Nothing found for “${found.words}”. A turn must hold every word, so try fewer.`
            : found.total === 1
              ? `1 turn with “${found.words}”.`
              : `${found.total} turns with “${found.words}”, newest first.`}
        </h3>
      )}
      <ol class="plain found" ref={list}>
        {found?.turns.map((turn) => (
          <li key={turn.turn}>
            <details class="fold">
              <summary>
                {label(turn)}
                <span class="muted">
                  {turn.excerpt.before}
                  <mark>{turn.excerpt.match}</mark>
                  {turn.excerpt.after}
                </span>
              </summary>
              <Entry turn={turn} apart />
              <button type="button" aria-disabled={going > 0} onClick={() => go(turn.turn)}>
                {going === turn.turn ? "Getting the story…" : "Show it in the story"}
              </button>
              {wrong(turn.turn)}
            </details>
          </li>
        ))}
      </ol>
      {found && found.page < found.pages && (
        <button type="button" aria-disabled={asking} onClick={() => look(found.words, found.page + 1)}>
          {asking ? "Getting more results…" : "Show more results"}
        </button>
      )}
      {wrong(MORE)}
      {found && found.page > 1 && found.page >= found.pages && <p class="muted">No more results.</p>}
    </Sheet>
  );
}
