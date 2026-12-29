import type { ComponentChildren } from "preact";
import { useEffect, useState } from "preact/hooks";
import type { Playing } from "../api";
import { Connection } from "../Connection";
import { Heading } from "../Heading";
import { wear } from "../look";
import { Dock } from "./Dock";
import { type Game, useGame } from "./game";
import { Journal } from "./Journal";
import { Sheet } from "./Sheet";
import { Side, Strip } from "./Side";
import { Grip, useStoryWidth } from "./size";
import { Latest, type Place, Story } from "./Story";
import { TextBox } from "./TextBox";

interface Props {
  name: string;
  /** Where today's pages open, as in "in the browser". */
  elsewhere: string;
  owner: boolean;
  onGone(status: number): void;
  /** Connected, perhaps to a newer server than before. */
  onConnected(): void;
}

const WIDE = matchMedia("(min-width: 60rem)");
const FOLDED = "aigm-story-folded";

function useWide(): boolean {
  const [wide, setWide] = useState(WIDE.matches);
  useEffect(() => {
    const changed = () => setWide(WIDE.matches);
    WIDE.addEventListener("change", changed);
    return () => WIDE.removeEventListener("change", changed);
  }, []);
  return wide;
}

/** An open campaign. */
export function Campaign({ name, elsewhere, owner, onGone, onConnected }: Props) {
  const game = useGame(name, onGone, onConnected);
  const { state } = game;
  const title = name.replaceAll("-", " ");

  useEffect(() => {
    document.title = `${title} · AI Game Master`;
    return () => wear(null);
  }, [name]);
  const id = state && state.making === null ? state.game.id : null;
  useEffect(() => wear(id), [id]);

  return (
    <>
      <Connection lost={game.lost} onRetry={game.retry} />
      {state === null || state.making !== null ? (
        <main class="page">
          {state === null ? (
            <p>Opening the campaign…</p>
          ) : (
            <>
              <Heading>{title}</Heading>
              <p>
                {owner
                  ? "A hero is still being made."
                  : "The heroes are still being made. You can play when the owner has finished."}
              </p>
              {owner && <Current name={name}>Finish it {elsewhere}</Current>}
            </>
          )}
        </main>
      ) : (
        <Plain game={game} state={state} owner={owner} title={title} elsewhere={elsewhere} />
      )}
    </>
  );
}

function Current({ name, children }: { name: string; children: ComponentChildren }) {
  return (
    <a class="action" href={`/campaigns/${encodeURIComponent(name)}`}>
      {children}
    </a>
  );
}

interface PlainProps {
  game: Game;
  state: Playing;
  owner: boolean;
  title: string;
  elsewhere: string;
}

/** The campaign without a 3D table: the story, what to do now, and who is here. */
function Plain({ game, state, owner, title, elsewhere }: PlainProps) {
  const wide = useWide();
  const [folded, setFolded] = useState(localStorage.getItem(FOLDED) === "yes");
  const [side, setSide] = useState(false);
  const [journal, setJournal] = useState(false);
  const [found, setFound] = useState<Place | null>(null);
  const [width, setWidth] = useStoryWidth();

  useEffect(() => {
    const pressed = (event: KeyboardEvent) => {
      const at = event.target as HTMLElement;
      if (event.key.toLowerCase() !== "j" || event.ctrlKey || event.metaKey || event.altKey) return;
      if (at.closest("input, textarea, select, dialog") || document.querySelector("dialog[open]"))
        return;
      event.preventDefault(); // or the letter lands in the field that opens
      setJournal(true);
    };
    addEventListener("keydown", pressed);
    return () => removeEventListener("keydown", pressed);
  }, []);

  // After the player's own step its button is gone. The result is read first, then what comes next.
  useEffect(() => {
    if (game.played === 0 || document.activeElement !== document.body) return;
    const newest = state.waiting?.turn.turn ?? state.turn;
    document.getElementById(`turn-${newest}`)?.focus({ preventScroll: true });
  }, [game.played]);

  function fold() {
    localStorage.setItem(FOLDED, folded ? "no" : "yes");
    setFolded(!folded);
  }
  const place = [state.place?.name && title, state.time.text].filter(Boolean).join(" · ");
  return (
    <main class="play">
      <div class="telling" style={{ "--story": width ? `${width}rem` : undefined }}>
        <header>
          <div>
            <Heading>{state.place?.name || title}</Heading>
            {place && <p class="muted">{place}</p>}
          </div>
          {!wide && <Strip state={state} onOpen={() => setSide(true)} />}
          <button type="button" aria-keyshortcuts="j" onClick={() => setJournal(true)}>
            {wide && <kbd aria-hidden="true">J</kbd>}
            Journal
          </button>
          <button type="button" aria-expanded={!folded} onClick={fold}>
            {folded ? "Show" : "Fold"}
            <span class={wide ? undefined : "hidden"}> the story</span>
          </button>
        </header>
        {!folded && <hr class="rule" aria-hidden="true" />}
        {folded ? (
          <Latest state={state} />
        ) : (
          <Story game={game} state={state} place={found} onShown={() => setFound(null)} />
        )}
        <p class="hidden" role="status">
          {game.news}
        </p>
        <Dock game={game} state={state} most={wide ? 6 : 4} owner={owner} elsewhere={elsewhere} />
        <TextBox game={game} state={state} />
        {owner && !wide && <Current name={state.campaign}>Open it {elsewhere}</Current>}
        {wide && <Grip width={width} onWidth={setWidth} />}
      </div>
      {journal && (
        <Journal
          campaign={state.campaign}
          empty={state.turn === 0}
          onClose={() => setJournal(false)}
          onPlace={(place) => {
            setJournal(false);
            if (folded) fold();
            setFound(place);
          }}
        />
      )}
      {wide ? (
        <aside aria-label="The party and the place">
          <div>
            <Side state={state} wide />
            {owner && <Current name={state.campaign}>Open it {elsewhere}</Current>}
          </div>
        </aside>
      ) : (
        side && (
          <Sheet title="The party and the place" onClose={() => setSide(false)}>
            <Side state={state} wide={false} />
          </Sheet>
        )
      )}
    </main>
  );
}
