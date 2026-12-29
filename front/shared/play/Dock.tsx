import { useEffect, useState } from "preact/hooks";
import type { Button, Choice, Option, Playing } from "../api";
import type { Game } from "./game";
import { Sheet } from "./Sheet";

interface Props {
  game: Game;
  state: Playing;
  /** How many buttons to show at once; the rest wait behind "More actions". */
  most: number;
  owner: boolean;
  elsewhere: string;
}

/** What the player can do now: exactly one thing at a time. */
export function Dock({ game, state, most, owner, elsewhere }: Props) {
  const { problem, writing } = game;
  return (
    <section class="dock" aria-label="What you can do">
      <div role="alert">
        {problem && !writing && (
          <p class="problem">
            {problem.line}{" "}
            {problem.again && (
              <button type="button" onClick={() => game.again(problem.again!)}>
                Send again
              </button>
            )}
          </p>
        )}
        {state.dropped && !writing && (
          <p class="problem">
            {state.dropped.line}{" "}
            {state.dropped.words && game.draft !== state.dropped.words && (
              <button type="button" onClick={() => game.setDraft(state.dropped!.words)}>
                Put the words back
              </button>
            )}
          </p>
        )}
      </div>
      <Writing on={writing} lost={game.lost} />
      {!writing && <Now game={game} state={state} most={most} owner={owner} elsewhere={elsewhere} />}
    </section>
  );
}

function Writing({ on, lost }: { on: boolean; lost: boolean }) {
  const [slow, setSlow] = useState(false);
  useEffect(() => {
    setSlow(false);
    if (!on) return;
    const timer = setTimeout(() => setSlow(true), 20_000);
    return () => clearTimeout(timer);
  }, [on]);
  return (
    <p role="status" class={on ? "writing" : undefined}>
      {on && lost && "Waiting for the connection, to see if your turn got through."}
      {on && !lost && (slow ? "Still writing. This can take a minute." : "The game master is writing…")}
    </p>
  );
}

const named = (state: Playing, id: string) =>
  state.heroes.find((hero) => hero.id === id)?.name ?? "the party";

/** What a throw is for, without the hero's name when the line has it already. */
const nameless = (label: string, name: string) =>
  label.startsWith(name) ? label.slice(name.length).replace(/^:? /, "") : label;

function Now({ game, state, most, owner, elsewhere }: Props) {
  if (state.ended) {
    return (
      <>
        <p>This campaign has ended.</p>
        {owner && (
          <a class="action" href={`/campaigns/${encodeURIComponent(state.campaign)}`}>
            Play on {elsewhere}
          </a>
        )}
      </>
    );
  }
  if (state.waiting?.throw) {
    const { id, hero, label, count, sides } = state.waiting.throw;
    const mine = state.yours.includes(hero);
    const dice = `${count > 1 ? count : ""}d${sides}`;
    return mine ? (
      <>
        <p>
          {[!label.startsWith(named(state, hero)) && named(state, hero), label, dice]
            .filter(Boolean)
            .join(" · ")}
        </p>
        <button type="button" class="main" id="next" onClick={() => game.throwDice(id)}>
          Throw the dice
        </button>
      </>
    ) : (
      <>
        <p>
          Waiting for {named(state, hero)}'s throw: {nameless(label, named(state, hero))}, {dice}.
        </p>
        {state.yours.length > 0 && (
          <button type="button" onClick={() => game.throwDice(id)}>
            Throw for {named(state, hero)}
          </button>
        )}
      </>
    );
  }
  if (state.waiting) return <Choices game={game} state={state} />;
  if (state.turn_of && !state.yours.includes(state.turn_of)) {
    return <p id="not-now">{named(state, state.turn_of)}'s turn.</p>;
  }
  return (
    <>
      <div class="acting">
        {state.panel?.heading && <h2>{state.panel.heading}</h2>}
        <Acts game={game} state={state} />
      </div>
      {state.panel && <Actions game={game} state={state} most={most} />}
    </>
  );
}

/** Which of the player's heroes acts, when the game leaves it to them. */
function Acts({ game, state }: { game: Game; state: Playing }) {
  const heroes = state.heroes.filter((hero) => state.yours.includes(hero.id) && !hero.dead);
  if (state.turn_of || heroes.length < 2) return null;
  return (
    <label>
      <span>Acts</span>
      <select value={state.acting} onChange={(event) => game.actAs(event.currentTarget.value)}>
        {heroes.map((hero) => (
          <option value={hero.id}>{hero.name}</option>
        ))}
      </select>
    </label>
  );
}

/** One pick from a list, and a short answer when the rules ask for one. */
function Pick({
  title,
  hint,
  options,
  ask,
  onPick,
  onClose,
}: {
  title: string;
  hint?: string;
  options: Option[];
  ask?: string;
  onPick(option: string, text: string): void;
  onClose(): void;
}) {
  const [text, setText] = useState("");
  const [option, setOption] = useState(options[0]?.value ?? "");
  if (!ask) {
    // "Orc, helped by Wren" is one more way to pick "Orc", so it waits behind a fold.
    const isWay = ({ label }: Option) => options.some((other) => label.startsWith(`${other.label}, `));
    const ways = options.filter(isWay);
    const buttons = (some: Option[]) => (
      <div class="buttons">
        {some.map(({ value, label, roll }) => (
          <button type="button" key={value} onClick={() => onPick(value, "")}>
            {label}
            {roll && <small>{roll}</small>}
          </button>
        ))}
      </div>
    );
    return (
      <Sheet title={title} onClose={onClose}>
        {hint && <p>Roll: {hint}</p>}
        {buttons(options.filter((option) => !isWay(option)))}
        {ways.length > 0 && (
          <details class="fold">
            <summary>More ways ({ways.length})</summary>
            {buttons(ways)}
          </details>
        )}
      </Sheet>
    );
  }
  return (
    <Sheet title={title} onClose={onClose}>
      <form
        onSubmit={(event) => {
          event.preventDefault();
          onPick(option, text.trim());
        }}
      >
        {hint && <p>{hint}</p>}
        {options.length > 0 && (
          <label class="field">
            <span>Pick one</span>
            <select value={option} onChange={(event) => setOption(event.currentTarget.value)}>
              {options.map(({ value, label }) => (
                <option value={value}>{label}</option>
              ))}
            </select>
          </label>
        )}
        <label class="field">
          <span>{ask}</span>
          <input
            required
            maxLength={250}
            value={text}
            onInput={(event) => setText(event.currentTarget.value)}
          />
        </label>
        <button class="main">{title}</button>
      </form>
    </Sheet>
  );
}

function NotNow({ rows }: { rows: { label: string; reason: string }[] }) {
  if (rows.length === 0) return null;
  return (
    <details class="fold">
      <summary>Not possible now ({rows.length})</summary>
      <ul class="plain">
        {rows.map(({ label, reason }) => (
          <li>
            {label} <span class="muted">{reason}</span>
          </li>
        ))}
      </ul>
    </details>
  );
}

function Choices({ game, state }: { game: Game; state: Playing }) {
  const [asked, setAsked] = useState<Choice | null>(null);
  const { choices } = state.waiting!;
  const mine = (ids: string[]) => ids.some((id) => state.yours.includes(id));
  const yours = choices.filter((choice) => mine(choice.heroes));
  const others = [...new Set(choices.flatMap((choice) => choice.heroes))].filter(
    (id) => !state.yours.includes(id),
  );
  const names = others.map((id) => named(state, id)).join(" and ");
  if (yours.length === 0) return <p>Waiting for {names} to choose.</p>;

  /** An option that is one of the heroes who choose is that hero's own. Others are targets. */
  const open = ({ options, heroes }: Choice) =>
    options.filter(({ value }) => !heroes.includes(value) || state.yours.includes(value));
  const usual = yours.find((choice) => choice.same_as_going_on && choice.enabled);
  const rest = yours.filter((choice) => choice !== usual && choice.enabled);
  function pick(choice: Choice) {
    const options = open(choice);
    if (choice.ask || options.length > 1) setAsked(choice);
    else game.choose(choice.id, options[0]?.value);
  }
  const button = (choice: Choice, main: boolean) => (
    <button
      type="button"
      key={choice.id}
      class={main ? "main" : undefined}
      id={main ? "next" : undefined}
      onClick={() => pick(choice)}
    >
      {choice.label}
      {(choice.ask || open(choice).length > 1) && "…"}
      {choice.hint && <small>{choice.hint}</small>}
    </button>
  );
  const heroes = [...new Set(yours.flatMap((choice) => choice.heroes))]
    .filter((id) => state.yours.includes(id))
    .map((id) => named(state, id));
  return (
    <>
      <h2>Choose for {heroes.join(" and ")}</h2>
      {others.length > 0 && <p class="muted">Also waiting for {names}.</p>}
      <div class="buttons">
        {usual ? (
          button(usual, true)
        ) : (
          <button type="button" class="main" id="next" onClick={() => game.choose("")}>
            Go on
          </button>
        )}
        {rest.map((choice) => button(choice, false))}
      </div>
      <NotNow rows={yours.filter((choice) => !choice.enabled)} />
      {asked && (
        <Pick
          title={asked.label}
          hint={asked.hint}
          options={open(asked)}
          ask={asked.ask}
          onClose={() => setAsked(null)}
          onPick={(option, text) => {
            setAsked(null);
            game.choose(asked.id, option, text);
          }}
        />
      )}
    </>
  );
}

const GROUPS = [
  ["attack", "Attack"],
  ["defend", "Defend"],
  ["order", "Orders"],
  ["", "Other"],
];

function Actions({ game, state, most }: Omit<Props, "owner" | "elsewhere">) {
  const [asked, setAsked] = useState<Button | null>(null);
  const [more, setMore] = useState(false);
  const panel = state.panel!;
  const open = panel.buttons.filter((button) => button.enabled);
  const closed = panel.buttons.filter((button) => !button.enabled);
  // One left over takes the place of "More actions (1)".
  const shown = open.slice(0, open.length === most && closed.length === 0 ? most : most - 1);
  const rest = open.slice(shown.length);

  function press(button: Button) {
    setMore(false);
    if (button.options.length > 1) setAsked(button);
    else game.press(button.id, button.options[0]?.value ?? "", button.label);
  }
  const drawn = (button: Button, key?: number) => (
    <button type="button" key={button.id} onClick={() => press(button)} aria-keyshortcuts={key ? `${key}` : undefined}>
      <span>
        {key && (
          <kbd aria-hidden="true">{key}</kbd>
        )}
        {button.label}
        {button.options.length === 1 && `: ${button.options[0].label}`}
        {button.options.length > 1 && "…"}
      </span>
      {button.roll && <small>{button.roll}</small>}
    </button>
  );

  useEffect(() => {
    const pressed = (event: KeyboardEvent) => {
      const at = event.target as HTMLElement;
      if (event.ctrlKey || event.metaKey || event.altKey || event.repeat) return;
      if (at.closest("input, textarea, select, dialog") || document.querySelector("dialog[open]"))
        return;
      const button = shown[Number(event.key) - 1];
      if (!button) return;
      // The focus comes back here when what it opens is closed.
      document.querySelector<HTMLElement>(`.dock [aria-keyshortcuts="${event.key}"]`)?.focus();
      press(button);
    };
    addEventListener("keydown", pressed);
    return () => removeEventListener("keydown", pressed);
  });

  return (
    <>
      <div class="buttons">
        {shown.map((button, at) => drawn(button, at + 1))}
        {open.length > 0 && rest.length + closed.length > 0 && (
          <button type="button" onClick={() => setMore(true)}>
            More actions ({rest.length + closed.length})
          </button>
        )}
      </div>
      {open.length === 0 && <NotNow rows={closed} />}
      {more && (
        <Sheet title="More actions" onClose={() => setMore(false)}>
          {GROUPS.map(([id, title]) => {
            const inGroup = rest.filter((button) => button.group === id);
            return (
              inGroup.length > 0 && (
                <section key={id}>
                  <h3>{title}</h3>
                  <div class="buttons">{inGroup.map((button) => drawn(button))}</div>
                </section>
              )
            );
          })}
          <NotNow rows={closed} />
        </Sheet>
      )}
      {asked && (
        <Pick
          title={asked.label}
          hint={asked.roll}
          options={asked.options}
          onClose={() => setAsked(null)}
          onPick={(option) => {
            setAsked(null);
            game.press(asked.id, option, asked.label);
          }}
        />
      )}
    </>
  );
}
