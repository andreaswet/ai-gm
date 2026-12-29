import type { ComponentChildren } from "preact";
import { useCallback, useEffect, useRef, useState } from "preact/hooks";
import "./base.css";
import "./play/play.css";
import "./play/layout.css";
import * as api from "./api";
import { CampaignList } from "./CampaignList";
import { Campaign } from "./play/Campaign";
import { wearSize } from "./play/size";
import { keyIn, SignIn } from "./SignIn";

wearSize();

/** The campaign that the address names, as in `#/c/red-reef`. */
function named(): string | null {
  const found = /^#\/c\/(.+)$/.exec(location.hash);
  return found && api.decoded(found[1]);
}

type Screen =
  | { at: "starting"; line: string }
  | { at: "unreachable"; line: string }
  | { at: "sign-in"; reason: string }
  | { at: "in"; me: api.Me; rows: api.CampaignRow[] };

/** What differs between the browser version and the desktop app. */
export interface Edition {
  /** Where today's pages open, as in "in the browser". */
  elsewhere: string;
  /** Whether these screens are too old for the server as it is `now`. */
  isOld(now: api.Version, first: api.Version): boolean;
  /** What a player with old screens is told. */
  old: ComponentChildren;
  /** The desktop app can play on more than one server. */
  server?: {
    host: string;
    change(): void;
    /** Signs this computer out without an answer from the server. */
    forget(): Promise<void>;
  };
}

export function App({ edition }: { edition: Edition }) {
  const [screen, setScreen] = useState<Screen>({ at: "starting", line: "Opening the game…" });
  const [open, setOpen] = useState(named);
  const [note, setNote] = useState("");
  const [old, setOld] = useState(false);
  const first = useRef<api.Version | null>(null);

  /** Tells the player when the server has moved on from these screens. Asked each time the list
   * or a campaign opens, and at every new live connection. */
  const checkVersion = useCallback(async () => {
    const now = await api.version().catch(() => null);
    if (now === null) return;
    first.current ??= now;
    setOld(edition.isOld(now, first.current));
  }, []);

  /** Finds out who is signed in and what they may open. */
  const enter = useCallback(async (signedInNow: boolean) => {
    try {
      const [me, rows] = await Promise.all([api.me(), api.campaigns()]);
      if (signedInNow && !me.owner && rows.length === 1 && named() === null) {
        location.hash = `#/c/${encodeURIComponent(rows[0].id)}`;
      }
      setScreen({ at: "in", me, rows });
    } catch (error) {
      const { status, message } = error as api.ApiError;
      setScreen(
        status === 401 ? { at: "sign-in", reason: "" } : { at: "unreachable", line: message },
      );
    }
  }, []);

  /** Opens the page: an invitation in the address signs in by itself. */
  const start = useCallback(async () => {
    if (!location.hash.startsWith("#key=")) return enter(false);
    setScreen({ at: "starting", line: "Signing you in…" });
    const key = keyIn(location.hash);
    try {
      await api.signIn({ key });
    } catch (error) {
      const { status, message } = error as api.ApiError;
      // The key stays in the address for another try, unless the server has refused the key itself.
      if (![401, 422].includes(status)) return setScreen({ at: "unreachable", line: message });
      history.replaceState(null, "", location.pathname);
      setOpen(null);
      return setScreen({ at: "sign-in", reason: message });
    }
    history.replaceState(null, "", location.pathname);
    setOpen(null);
    return enter(true);
  }, []);

  useEffect(() => {
    const moved = () => {
      if (location.hash.startsWith("#key=")) return void start();
      setOpen(named());
    };
    addEventListener("hashchange", moved);
    void start();
    return () => removeEventListener("hashchange", moved);
  }, []);

  // The list is asked for again each time it opens, since play changes it.
  useEffect(() => {
    void checkVersion();
    if (open === null && screen.at === "in") void enter(false);
    if (open !== null) setNote("");
    else document.title = "AI Game Master";
  }, [open]);

  const gone = useCallback((status: number) => {
    if (status === 401) {
      setScreen({ at: "sign-in", reason: "You were signed out. Sign in again." });
    } else {
      setNote("That campaign is no longer open to you.");
      location.hash = "#/";
    }
  }, []);

  async function leave() {
    try {
      await api.signOut();
    } catch (error) {
      const { status, message } = error as api.ApiError;
      // 401: already signed out
      if (status !== 401) {
        if (!edition.server) return setNote(message);
        await edition.server.forget(); // or a server that is gone would keep its player here
      }
    }
    location.hash = "#/";
    setScreen({ at: "sign-in", reason: "" });
  }

  return (
    <>
      <p class={old ? "strip" : undefined} role="alert">
        {old && edition.old}
      </p>
      {screen.at === "in" && (
        <header class="bar">
          {open !== null && <a href="#/">All campaigns</a>}
          <span class="muted who">{screen.me.owner ? "Owner" : screen.me.name}</span>
          <button type="button" onClick={leave}>
            Sign out
          </button>
        </header>
      )}
      <p class={note ? "strip" : undefined} role="status">
        {note}
      </p>
      {screen.at === "starting" && (
        <main class="page">
          <p role="status">{screen.line}</p>
        </main>
      )}
      {screen.at === "unreachable" && (
        <main class="page">
          <p role="alert">{screen.line}</p>
          {edition.server && <p class="muted">Server: {edition.server.host}</p>}
          <button type="button" onClick={start}>
            Try again
          </button>
          {edition.server && (
            <button type="button" onClick={edition.server.change}>
              Change server
            </button>
          )}
        </main>
      )}
      {screen.at === "sign-in" && (
        <SignIn
          reason={screen.reason}
          onSignedIn={() => void enter(true)}
          server={edition.server}
        />
      )}
      {screen.at === "in" &&
        (open === null ? (
          <CampaignList
            rows={screen.rows}
            owner={screen.me.owner}
            elsewhere={edition.elsewhere}
          />
        ) : (
          <Campaign
            key={open}
            name={open}
            elsewhere={edition.elsewhere}
            owner={screen.me.owner}
            onGone={gone}
            onConnected={checkVersion}
          />
        ))}
    </>
  );
}
