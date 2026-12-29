import type { Hero, Person, Playing, Pool } from "../api";
import { Board } from "./Board";
import { TextSize } from "./size";

function Face({ who }: { who: Hero | Person }) {
  return who.portrait ? (
    <img class="face" src={who.portrait} alt="" />
  ) : (
    <span class="face none" aria-hidden="true" />
  );
}

function Health({ name, pool, ours }: { name: string; pool: Pool; ours: boolean }) {
  const low = ours && 3 * pool.now <= pool.most;
  return (
    <span class={low ? "health low" : "health"} role="img" aria-label={`${name}: ${pool.now} of ${pool.most}`}>
      <span style={{ width: `${(100 * Math.max(pool.now, 0)) / Math.max(pool.most, 1)}%` }} />
    </span>
  );
}

function Being({ who, more, acts }: { who: Hero | Person; more: string[]; acts?: boolean }) {
  const line = (
    <>
      <Face who={who} />
      <span class={acts ? "name plate" : "name"}>{who.name}</span>
      {who.dead ? (
        <span class="muted">Dead</span>
      ) : (
        who.health && (
          <>
            <span class="count">
              {who.health.now} of {who.health.most}
            </span>
            <Health name={who.name} pool={who.health} ours={"sheet" in who} />
          </>
        )
      )}
    </>
  );
  const lines = more.filter(Boolean);
  if (lines.length === 0) return <div class="being">{line}</div>;
  return (
    <details>
      <summary class="being">{line}</summary>
      {lines.map((text) => (
        <p class="muted">{text}</p>
      ))}
    </details>
  );
}

const about = (person: Person) => [
  [person.role, person.standing].filter(Boolean).join(", "),
  person.description,
];

/** The party, who else is here, and the board. */
export function Side({ state, wide }: { state: Playing; wide: boolean }) {
  const foes = state.present.filter((person) => person.foe);
  const others = state.present.filter((person) => !person.foe);
  const acting = state.turn_of ?? state.acting;
  const order = state.panel && state.in_fight ? state.panel.order : [];
  return (
    <>
      {state.place?.description && (
        <details class="fold">
          <summary>{state.place.name}</summary>
          <p>{state.place.description}</p>
        </details>
      )}
      <section>
        <h2>The party</h2>
        <ul class="beings">
          {state.heroes.map((hero) => (
            <li key={hero.id} aria-current={acting === hero.id || undefined}>
              <Being
                who={hero}
                acts={acting === hero.id}
                more={[
                  hero.sheet.line,
                  hero.bars.map((bar) => `${bar.label} ${bar.now} of ${bar.most}`).join(", "),
                  ...hero.sheet.conditions,
                ]}
              />
            </li>
          ))}
        </ul>
      </section>
      {foes.length > 0 && (
        <section>
          <h2>Foes ({foes.length})</h2>
          <ul class="beings">
            {foes.map((foe) => (
              <li key={foe.id}>
                <Being who={foe} more={about(foe)} />
              </li>
            ))}
          </ul>
        </section>
      )}
      {(others.length > 0 || foes.length === 0) && (
        <section>
          <h2>Others here</h2>
          {others.length === 0 && <p class="muted">Nobody else is here.</p>}
          <ul class="beings">
            {others.map((person) => (
              <li key={person.id}>
                <Being who={person} more={about(person)} />
              </li>
            ))}
          </ul>
        </section>
      )}
      {order.length > 0 && (
        <details class="fold">
          <summary>Turn order ({order.length})</summary>
          <ol>
            {order.map((row) => (
              <li key={row.id}>
                {row.name} <span class="muted">{row.detail}</span>
              </li>
            ))}
          </ol>
        </details>
      )}
      {state.board && <Board key={state.board.title} board={state.board} open={wide} waiting={!!state.waiting} />}
      <TextSize wide={wide} />
    </>
  );
}

/** The party in one line of small faces, for a phone. */
export function Strip({ state, onOpen }: { state: Playing; onOpen(): void }) {
  return (
    <button type="button" class="strip-party" aria-label="The party and the place" onClick={onOpen}>
      {state.heroes.map((hero) => (
        <span key={hero.id} class={hero.id === (state.turn_of ?? state.acting) ? "acts" : undefined}>
          <Face who={hero} />
          {hero.health && <Health name={hero.name} pool={hero.health} ours />}
        </span>
      ))}
    </button>
  );
}
