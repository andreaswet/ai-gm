import { ApiError, campaign, campaignPath, type State } from "./api";

export interface Follower {
  state(state: State): void;
  /** A new connection stands: the first one, and each one after a loss or a sleep. */
  connected(): void;
  /** `true` when the connection is lost, `false` when it is back. */
  lost(lost: boolean): void;
  /** The player may not follow this campaign any more: 401, 403 or 404, or 400 for a name that can't be one. */
  gone(status: number): void;
}

const WAITS = [1, 2, 4, 8, 15]; // seconds between tries

/** Keeps a campaign's state fresh over the open connection (D-411). It makes every new
 * connection itself, since a browser gives up for good after an answer that isn't 200. */
export function follow(name: string, tell: Follower): { retry(): void; stop(): void } {
  let source: EventSource | null = null;
  let timer: number | undefined;
  let tries = 0;
  let stopped = false;
  let asking = false;
  let askAgain = false;

  function stop() {
    stopped = true;
    source?.close();
    clearTimeout(timer);
    document.removeEventListener("visibilitychange", woke);
    removeEventListener("online", connect);
  }

  function connect() {
    if (stopped) return;
    clearTimeout(timer);
    source?.close();
    source = new EventSource(`/api${campaignPath(name)}/live`);
    source.addEventListener("open", tell.connected);
    source.addEventListener("changed", load);
    source.addEventListener("error", failed);
  }

  function failed() {
    if (stopped) return;
    source?.close();
    source = null;
    tell.lost(true);
    clearTimeout(timer);
    timer = window.setTimeout(() => {
      connect();
      void load(); // says why, if the player may not follow it any more
    }, WAITS[Math.min(tries++, WAITS.length - 1)] * 1000);
  }

  async function load() {
    if (asking) {
      askAgain = true;
      return;
    }
    asking = true;
    try {
      do {
        askAgain = false;
        const state = await campaign(name);
        if (stopped) return;
        tell.state(state);
      } while (askAgain);
      if (source?.readyState === EventSource.OPEN) {
        tries = 0;
        tell.lost(false);
      }
    } catch (error) {
      if (stopped) return;
      const status = error instanceof ApiError ? error.status : 0;
      if ([400, 401, 403, 404].includes(status)) {
        stop();
        tell.gone(status);
      } else failed();
    } finally {
      asking = false;
    }
  }

  // A device that slept may hold a dead connection without knowing it.
  function woke() {
    if (document.visibilityState === "visible") connect();
  }

  document.addEventListener("visibilitychange", woke);
  addEventListener("online", connect);
  connect();
  return { retry: connect, stop };
}
