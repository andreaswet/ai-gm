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
export interface Hero {
  id: string;
  name: string;
}
/** A campaign whose heroes are still being made has only `making`. */
export interface Making {
  campaign: string;
  making: string;
}
export interface Playing {
  campaign: string;
  making: null;
  game: { id: string; name: string };
  time: { text: string | null };
  place: { name: string } | null;
  heroes: Hero[];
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
  const detail = typeof body?.detail === "string" ? body.detail : NO_ANSWER;
  throw new ApiError(answer.ok ? 0 : answer.status, detail);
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

/** Has a time limit, so it isn't for a turn, which may take longer. */
const post = <T>(path: string, body: object) =>
  ask<T>(path, {
    signal: AbortSignal.timeout(PATIENCE),
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });

export const campaignPath = (name: string) => `/v1/campaigns/${encodeURIComponent(name)}`;

export const version = () => get<Version>("/version");
export const me = () => get<Me>("/v1/me");
export const campaigns = async () =>
  (await get<{ campaigns: CampaignRow[] }>("/v1/campaigns")).campaigns;
export const campaign = (name: string) => get<State>(campaignPath(name));
export const signIn = (secret: { password: string } | { key: string }) =>
  post<unknown>("/v1/login", secret);
export const signOut = () => post<unknown>("/v1/logout", {});
