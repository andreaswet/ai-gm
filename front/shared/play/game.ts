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
  const unsure = useRef<{ request: Request; from: string; turn: number; hero: string } | null>(
    null,
  );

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

  /** After no answer, the state tells whether the request got there. It holds only the
   * newest turns, so when others have played on, the story does. */
  const settle = useCallback(async (next: api.State) => {
    const asked = unsure.current;
    if (asked === null || next.making !== null) return;
    const { request, from, turn, hero } = asked;
    const end = (arrived: boolean, line: string, again: Request | null) => {
      if (busy.current || arrived) setSending(null);
      busy.current = false;
      if (!arrived) return setProblem({ line, again });
      unsure.current = null; // until then, a later state may still show it
      setProblem(null);
      sent(request);
      setPlayed((n) => n + 1);
    };
    const failed = "Your turn didn't get through.";
    if (request.what === "throw" || request.what === "choose") {
      return end(mark(next) !== from, failed, request);
    }
    // Another hero can have done the same, and a turn doesn't always name its hero.
    const alone = next.heroes.length < 2;
    const who = next.heroes.find((h) => h.id === hero)?.name;
    const others = next.heroes.filter((h) => !next.yours.includes(h.id)).map((h) => h.name);
    // A button's label may have more after it.
    const same = (t: api.Turn) =>
      t.turn > turn &&
      (request.typed ? t.words.trim() === request.words : t.words.startsWith(request.words));
    const mine = (turns: api.Turn[]) =>
      turns.some((t) => same(t) && (alone || t.actor === who));
    const whole = (turns: api.Turn[]) =>
      next.turn <= turn || turns.some((t) => t.turn <= turn + 1);
    let turns = [...next.turns, ...(next.waiting ? [next.waiting.turn] : [])];
    if (!mine(turns) && !whole(next.turns)) {
      const older = await api.story(name, 1).catch(() => null);
      if (unsure.current !== asked) return;
      turns = older?.turns ?? [];
    }
    const perhaps = turns.some((t) => same(t) && !others.includes(t.actor ?? ""));
    if (mine(turns) || (whole(turns) && !perhaps)) end(mine(turns), failed, request);
    else end(false, "Look in the story to see if your turn got through. If it isn't there, send it again.", null);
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
        hero: from.acting, // the one the screen shows, in a fight and out of it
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
        unsure.current = { request, from: mark(from), turn: from.turn, hero: from.acting ?? "" };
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
        if (latest.current) {
          latest.current = { ...latest.current, acting: id, panel: null }; // until the new state comes
          setState(latest.current);
        }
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
