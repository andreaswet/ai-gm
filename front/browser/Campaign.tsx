import { useEffect, useRef, useState } from "preact/hooks";
import type { State } from "../shared/api";
import { Connection } from "../shared/Connection";
import { Heading } from "../shared/Heading";
import { follow } from "../shared/live";
import { wear } from "../shared/look";

interface Props {
  name: string;
  owner: boolean;
  onGone(status: number): void;
  /** Connected, perhaps to a newer server than before. */
  onConnected(): void;
}

/** An open campaign. The story, the party and the table come with #1336 and #1337. */
export function Campaign({ name, owner, onGone, onConnected }: Props) {
  const [state, setState] = useState<State | null>(null);
  const [lost, setLost] = useState(false);
  const line = useRef<ReturnType<typeof follow>>(undefined);

  useEffect(() => {
    line.current = follow(name, {
      state: setState,
      connected: onConnected,
      gone: onGone,
      lost: setLost,
    });
    document.title = `${name.replaceAll("-", " ")} · AI Game Master`;
    return () => {
      line.current?.stop();
      wear(null);
    };
  }, [name]);

  const game = state && state.making === null ? state.game.id : null;
  useEffect(() => wear(game), [game]);

  return (
    <>
      <Connection lost={lost} onRetry={() => line.current?.retry()} />
      <main class="page">
        {state === null ? (
          <p>Opening the campaign…</p>
        ) : (
          <>
            <Heading>
              {(state.making === null && state.place?.name) || name.replaceAll("-", " ")}
            </Heading>
            {state.making !== null ? (
              <p>
                {owner
                  ? "A hero is still being made."
                  : "The heroes are still being made. You can play when the owner has finished."}
              </p>
            ) : (
              <>
                {state.time.text && <p class="muted">{state.time.text}</p>}
                <section>
                  <h2>The party</h2>
                  <ul class="plain">
                    {state.heroes.map((hero) => (
                      <li key={hero.id}>{hero.name}</li>
                    ))}
                  </ul>
                </section>
                <p class="muted">The new play screen is still being built.</p>
              </>
            )}
            {owner && (
              <p>
                <a class="action" href={`/campaigns/${encodeURIComponent(name)}`}>
                  Open it in the current version
                </a>
              </p>
            )}
          </>
        )}
      </main>
    </>
  );
}
