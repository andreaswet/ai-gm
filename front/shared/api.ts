// The game's interface, version 1 (D-408). Only what the screens read is typed here.

export const INTERFACE = 1;

export interface Version {
  interface: number;
  server: string | null;
}
export interface Me {
  owner: boolean;
  id: string | null;
  name: string | null;
}
export interface CampaignRow {
  id: string;
  note: string;
}
export interface Pool {
  now: number;
  most: number;
}
export interface Hero {
  id: string;
  name: string;
  health: Pool | null;
  bars: ({ label: string } & Pool)[];
  dead: boolean;
  portrait: string | null;
  sheet: { line: string; conditions: string[] };
}
export interface Person {
  id: string;
  name: string;
  role: string | null;
  description: string;
  standing: string | null;
  health: Pool | null;
  foe: boolean;
  dead: boolean;
  portrait: string | null;
}
export interface Row {
  label: string;
  value: string;
}
export interface RollCard {
  title: string;
  outcome: string;
  good: boolean | null;
  subtitle: string;
  parts: { label: string; total: string; lines: Row[] }[];
  versus: { roll: string; target: string; margin: string } | null;
  health: { name: string; before: number; after: number }[];
  notes: string[];
  dice: { sides: number; face: number }[];
}
export interface Turn {
  turn: number;
  actor: string | null;
  words: string;
  /** `words` is the label of a button, not what the player wrote. */
  pressed: boolean;
  narration: {
    speaker: string | null;
    manner: string | null;
    runs: { text: string; bold: boolean; italic: boolean }[];
  }[];
  test: { text: string; odds: string | null; success: boolean | null; notes: Row[] } | null;
  attacks: { attacker: string; target: string; hit: boolean; damage: number }[];
  rolls: { label: string; sides: number; results: number[] }[];
  cards: RollCard[];
  items: { who: string; item: string; count: number }[];
  entered: { name: string; description: string | null } | null;
}
export interface Option {
  value: string;
  label: string;
  roll?: string;
}
export interface Button {
  id: string;
  label: string;
  enabled: boolean;
  reason: string;
  group: string;
  roll: string;
  options: Option[];
}
export interface Panel {
  heading: string;
  order: { id: string; name: string; detail: string }[];
  buttons: Button[];
}
export interface Choice {
  id: string;
  heroes: string[];
  label: string;
  hint: string;
  options: Option[];
  ask: string;
  enabled: boolean;
  reason: string;
  same_as_going_on: boolean;
}
/** A turn that has stopped for a throw or for a choice (D-412). */
export interface Waiting {
  turn: Turn;
  choices: Choice[];
  throw: { id: string; hero: string; label: string; count: number; sides: number } | null;
}
export interface Board {
  title: string;
  grid: string;
  width: number;
  height: number;
  cells: { at: [number, number]; kind: string; name: string }[];
  pieces: {
    id: string;
    name: string;
    mark: string;
    party: boolean;
    /** With the party, but not a player's own. */
    helper: boolean;
    at: [number, number];
    facing: number | null;
    current: boolean;
    /** What anyone can see is the matter with it: "on fire". */
    states: string[];
  }[];
  reach: [number, number][];
  note: string;
  picture: string | null;
  /** Shapes on a board without cells (`grid` is "free"), corners from the top left. */
  areas: { name: string; kind: string; shape: [number, number][] }[];
  /** The names of the areas, and the middle of where to write each. */
  labels: { name: string; at: [number, number] }[];
  /** The left, top and side of the square part to show first. */
  view: [number, number, number] | null;
  /** How long the scale bar is, and its words. */
  scale: [number, string] | null;
  /** What each kind of piece and area means: [kind, words]. */
  legend: [string, string][];
}
/** A campaign whose heroes are still being made has only `making`. */
export interface Making {
  campaign: string;
  making: string;
}
export interface Playing {
  campaign: string;
  making: null;
  /** Why a turn just played went without the rules; only in the answer to that turn. */
  notice: string | null;
  game: { id: string; name: string };
  turn: number;
  opening: string | null;
  ended: boolean;
  in_fight: boolean;
  turn_of: string | null;
  acting: string;
  yours: string[];
  time: { text: string | null };
  place: { name: string; description: string | null; danger: string | null } | null;
  present: Person[];
  heroes: Hero[];
  turns: Turn[];
  waiting: Waiting | null;
  dropped: { line: string; words: string } | null;
  panel: Panel | null;
  board: Board | null;
}
export type State = Making | Playing;

/** An answer that isn't what was asked for. `status` is 0 when nothing answered. */
export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message);
  }
}

const NO_ANSWER = "The server didn't answer. Check your connection and try again.";
const PATIENCE = 20_000;

async function ask<T>(path: string, init: RequestInit = {}): Promise<T> {
  let answer: Response;
  try {
    answer = await fetch(`/api${path}`, init);
  } catch {
    throw new ApiError(0, NO_ANSWER);
  }
  const body = await answer.json().catch(() => null);
  if (answer.ok && body !== null) return body as T;
  const detail = typeof body?.detail === "string" ? body.detail : null;
  // A fault that the game doesn't explain can come after a turn was saved, so it is no answer.
  const unknown = answer.ok || (answer.status >= 500 && detail === null);
  throw new ApiError(unknown ? 0 : answer.status, detail ?? NO_ANSWER);
}

/** Text from an address, or the text as it is when it was cut or mistyped. */
export function decoded(text: string): string {
  try {
    return decodeURIComponent(text);
  } catch {
    return text;
  }
}

const get = <T>(path: string) => ask<T>(path, { signal: AbortSignal.timeout(PATIENCE) });

const post = <T>(path: string, body: object, signal?: AbortSignal) =>
  ask<T>(path, {
    signal,
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
const quick = <T>(path: string, body: object) =>
  post<T>(path, body, AbortSignal.timeout(PATIENCE));

export const campaignPath = (name: string) => `/v1/campaigns/${encodeURIComponent(name)}`;

export const version = () => get<Version>("/version");
export const me = () => get<Me>("/v1/me");
export const campaigns = async () =>
  (await get<{ campaigns: CampaignRow[] }>("/v1/campaigns")).campaigns;
export const campaign = (name: string, hero: string) =>
  get<State>(`${campaignPath(name)}?hero=${encodeURIComponent(hero)}`);
export const story = (name: string, page: number) =>
  get<{ page: number; pages: number; turns: Turn[] }>(`${campaignPath(name)}/story?page=${page}`);
/** Where a turn was found: a piece of it, with the match in the middle. */
export interface Excerpt {
  before: string;
  match: string;
  after: string;
}
export const search = (name: string, find: string, page: number) =>
  get<{ pages: number; total_turns: number; turns: (Turn & { excerpt: Excerpt })[] }>(
    `${campaignPath(name)}/story?find=${encodeURIComponent(find)}&page=${page}`,
  );
export const storySince = (name: string, turn: number) =>
  get<{ turns: Turn[] }>(`${campaignPath(name)}/story?since=${turn}`);
/** Plays a turn or a part of one. It has no time limit, since telling can take a minute. */
export const play = (name: string, what: string, body: object) =>
  post<Playing>(`${campaignPath(name)}/${what}`, body);
export const signIn = (secret: { password: string } | { key: string }) =>
  quick<unknown>("/v1/login", secret);
export const signOut = () => quick<unknown>("/v1/logout", {});
