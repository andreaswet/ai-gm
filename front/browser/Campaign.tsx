import { useEffect, useState } from "preact/hooks";
import type { Playing } from "../shared/api";
import { Connection } from "../shared/Connection";
import { Heading } from "../shared/Heading";
import { wear } from "../shared/look";
import { Dock } from "../shared/play/Dock";
import { type Game, useGame } from "../shared/play/game";
import { Sheet } from "../shared/play/Sheet";
import { Side, Strip } from "../shared/play/Side";
import { Latest, Story } from "../shared/play/Story";
import { TextBox } from "../shared/play/TextBox";

interface Props {
  name: string;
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
export function Campaign({ name, owner, onGone, onConnected }: Props) {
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
              {owner && <Current name={name}>Finish it in the current version</Current>}
            </>
          )}
        </main>
      ) : (
        <Plain game={game} state={state} owner={owner} title={title} />
      )}
    </>
  );
}

function Current({ name, children }: { name: string; children: string }) {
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
}

/** The campaign without a 3D table: the story, what to do now, and who is here. */
function Plain({ game, state, owner, title }: PlainProps) {
  const wide = useWide();
  const [folded, setFolded] = useState(localStorage.getItem(FOLDED) === "yes");
  const [side, setSide] = useState(false);

  // After the player's own step its button is gone, so the focus moves to what comes next.
  useEffect(() => {
    if (game.played === 0 || document.activeElement !== document.body) return;
    const newest = state.waiting?.turn.turn ?? state.turn;
    (document.getElementById("next") ?? document.getElementById(`turn-${newest}`))?.focus({
      preventScroll: true,
    });
  }, [game.played]);

  function fold() {
    localStorage.setItem(FOLDED, folded ? "no" : "yes");
    setFolded(!folded);
  }
  const place = [state.place?.name && title, state.time.text].filter(Boolean).join(" · ");
  return (
    <main class="play">
      <div class="telling">
        <header>
          <div>
            <Heading>{state.place?.name || title}</Heading>
            {place && <p class="muted">{place}</p>}
          </div>
          {!wide && <Strip heroes={state.heroes} onOpen={() => setSide(true)} />}
          <button type="button" aria-expanded={!folded} onClick={fold}>
            {folded ? "Show the story" : "Fold the story"}
          </button>
        </header>
        {folded ? <Latest state={state} /> : <Story game={game} state={state} />}
        <p class="hidden" role="status">
          {game.news}
        </p>
        <Dock game={game} state={state} most={wide ? 6 : 4} owner={owner} />
        <TextBox game={game} state={state} />
        {owner && <Current name={state.campaign}>Open it in the current version</Current>}
      </div>
      {wide ? (
        <aside aria-label="The party and the place">
          <Side state={state} wide />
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
