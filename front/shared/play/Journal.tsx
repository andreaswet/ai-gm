import { useLayoutEffect, useRef, useState } from "preact/hooks";
import { type Excerpt, search, type Turn } from "../api";
import { Sheet } from "./Sheet";
import { Entry, label } from "./Story";

interface Found {
  words: string;
  page: number;
  pages: number;
  total: number;
  turns: (Turn & { excerpt: Excerpt })[];
}

/** Looks up earlier turns by the words in them. It opens empty each time. */
export function Journal({ campaign, empty, onClose }: { campaign: string; empty: boolean; onClose(): void }) {
  const [words, setWords] = useState("");
  const [found, setFound] = useState<Found | null>(null);
  const [asking, setAsking] = useState(false);
  const [failed, setFailed] = useState("");
  const said = useRef<HTMLHeadingElement>(null);
  const list = useRef<HTMLOListElement>(null);
  /** The first result that came last, which gets the focus. */
  const [from, setFrom] = useState(0);

  useLayoutEffect(() => {
    if (from === 0) said.current?.focus();
    else list.current?.children[from]?.querySelector("summary")?.focus();
  }, [found]);

  async function look(find: string, page: number) {
    if (asking) return;
    if (!find) return setFound(null);
    setAsking(true);
    setFailed("");
    try {
      const got = await search(campaign, find, page);
      // A turn played since the first page moves the others down, so one can come twice.
      const kept = page === 1 ? [] : found!.turns;
      const fresh = got.turns.filter((turn) => !kept.some((had) => had.turn === turn.turn));
      setFrom(kept.length);
      setFound({ words: find, page, pages: got.pages, total: got.total_turns, turns: [...kept, ...fresh] });
    } catch (error) {
      setFailed((error as Error).message);
    }
    setAsking(false);
  }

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
      <p class="error" role="alert">
        {failed}
      </p>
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
            </details>
          </li>
        ))}
      </ol>
      {found && found.page < found.pages && (
        <button type="button" aria-disabled={asking} onClick={() => look(found.words, found.page + 1)}>
          {asking ? "Getting more results…" : "Show more results"}
        </button>
      )}
      {found && found.page > 1 && found.page >= found.pages && <p class="muted">No more results.</p>}
    </Sheet>
  );
}
