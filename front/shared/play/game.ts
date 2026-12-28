import { useCallback, useEffect, useMemo, useRef, useState } from "preact/hooks";
import * as api from "../api";
import { follow, type Line } from "../live";

interface Request {
  what: "turn" | "press" | "throw" | "choose";
  body: object;
  /** What to show in the story while it is told. */
  words: string;
  typed: boolean;
}
interface Problem {
  line: string;
  again: Request | null;
}

/** Where a turn stands. Two states with the same mark show the same moment. */
const mark = ({ turn, waiting }: api.Playing) =>
  JSON.stringify([turn, waiting && [waiting.throw?.id, waiting.choices, waiting.turn.rolls]]);

/** The hero a request is for: the one picked, or the one the screen shows as acting. In a
 * fight the game itself knows whose turn it is. */
function actor(state: api.Playing, picked: string): string {
  const alive = state.heroes.some((hero) => hero.id === picked && !hero.dead);
  return alive || state.turn_of ? picked : state.acting;
}

/** A game's own memory of the words this device sent last, for a turn that was dropped. */
const SENT = "aigm-sent";

/** An open campaign: its state, kept fresh, and everything the player can do in it. Both
 * versions draw from this, and it knows nothing of how they look. */
export function useGame(name: string, onGone: (status: number) => void, onConnected: () => void) {
  const [state, setState] = useState<api.State | null>(null);
  const [lost, setLost] = useState(false);
  const [telling, setTelling] = useState(false);
  const [sending, setSending] = useState<Request | null>(null);
  const [problem, setProblem] = useState<Problem | null>(null);
  const [draft, setDraft] = useState("");
  const [news, setNews] = useState("");
  const [played, setPlayed] = useState(0);
  const line = useRef<Line>(undefined);
  const hero = useRef("");
  const latest = useRef<api.Playing | null>(null);
  const busy = useRef(false);
  /** A request that got no answer, and the moment it was sent from. */
  const unsure = useRef<{ request: Request; from: string; turn: number } | null>(null);

  const show = useCallback((next: api.State, mine: boolean) => {
    setState(next);
    if (next.making !== null) return;
    const before = latest.current;
    latest.current = next;
    if (mine || before === null) return;
    const newest = next.turns.at(-1);
    if (newest && next.turn > before.turn && !busy.current) {
      setNews(`${newest.actor ?? "The party"} played turn ${newest.turn}.`);
    }
  }, []);

  /** The words were played. What was written since stays. */
  const sent = ({ typed, words }: Request) =>
    typed && setDraft((now) => (now.trim() === words ? "" : now));

  /** After no answer, the state tells whether the request got there. */
  const settle = useCallback((next: api.State) => {
    const asked = unsure.current;
    if (asked === null || next.making !== null) return;
    const { request, from, turn } = asked;
    const since = [...next.turns, ...(next.waiting ? [next.waiting.turn] : [])];
    const arrived =
      request.what === "throw" || request.what === "choose"
        ? mark(next) !== from
        : since.some((t) => t.turn > turn && t.words.startsWith(request.words));
    if (busy.current || arrived) setSending(null);
    busy.current = false;
    if (arrived) {
      unsure.current = null; // until then, a later state may still show it
      setProblem(null);
      sent(request);
      setPlayed((n) => n + 1);
    } else setProblem({ line: "Your turn didn't get through.", again: request });
  }, []);

  useEffect(() => {
    line.current = follow(name, () => hero.current, {
      state(next) {
        show(next, false);
        settle(next);
      },
      connected: onConnected,
      gone: onGone,
      lost: setLost,
      telling: setTelling,
    });
    return () => line.current?.stop();
  }, [name]);

  const act = useCallback(async (request: Request) => {
    const from = latest.current;
    if (busy.current || from === null) return;
    busy.current = true;
    unsure.current = null;
    setSending(request);
    setProblem(null);
    setNews("");
    if (request.typed) sessionStorage.setItem(SENT, request.words);
    try {
      const next = await api.play(name, request.what, {
        ...request.body,
        hero: actor(from, hero.current),
      });
      show(next, true);
      if (next.notice) setProblem({ line: next.notice, again: null });
      sent(request);
      setTelling(false);
      setPlayed((n) => n + 1);
    } catch (error) {
      const { status, message } = error as api.ApiError;
      if (status === 401 || status === 404) {
        line.current?.stop();
        return onGone(status);
      }
      if (status === 0) {
        unsure.current = { request, from: mark(from), turn: from.turn };
        return line.current?.refresh();
      }
      setProblem({ line: message, again: status >= 500 ? request : null });
      line.current?.refresh(); // a refusal can mean that the screen was behind
    }
    busy.current = false;
    setSending(null);
  }, []);

  const playing = state?.making === null ? state : null;
  const dropped = playing?.dropped ?? null;
  useEffect(() => {
    if (dropped?.words && sessionStorage.getItem(SENT) === dropped.words) {
      setDraft((now) => now || dropped.words);
    }
  }, [dropped?.words]);

  const actions = useMemo(
    () => ({
      say: (text: string) =>
        act({ what: "turn", body: { text, throws: true }, words: text, typed: true }),
      press: (button: string, option: string, label: string) =>
        act({ what: "press", body: { button, option, throws: true }, words: label, typed: false }),
      throwDice: (id: string) =>
        act({ what: "throw", body: { id }, words: "", typed: false }),
      choose: (choice: string, option = "", text = "") =>
        act({ what: "choose", body: { choice, option, text }, words: "", typed: false }),
      again: (request: Request) => act(request),
      actAs(id: string) {
        hero.current = id;
        line.current?.refresh();
      },
      retry: () => line.current?.retry(),
    }),
    [],
  );

  return {
    ...actions,
    state,
    lost,
    /** The game master is writing, for this player or another. */
    writing: sending !== null || telling,
    sending,
    problem,
    news,
    draft,
    setDraft,
    /** Counts this player's own steps, so that the screen can move the focus after each. */
    played,
  };
}

export type Game = ReturnType<typeof useGame>;
