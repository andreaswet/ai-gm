import { useEffect, useRef, useState } from "preact/hooks";
import { decoded, signIn } from "./api";

/** The key in an invitation link, or the text itself when it is a bare key. */
export function keyIn(text: string): string {
  const found = /#key=([^&\s]+)/.exec(text);
  return found ? decoded(found[1]) : text.trim();
}

type Way = "key" | "password";

interface Props {
  /** Why the player is here again, such as an invitation that no longer works. */
  reason: string;
  onSignedIn(): void;
  /** The server to sign in to, where the player can change it. */
  server?: { host: string; change(): void };
}

export function SignIn({ reason, onSignedIn, server }: Props) {
  const [way, setWay] = useState<Way>("key");
  const [secret, setSecret] = useState("");
  const [error, setError] = useState(reason);
  const [busy, setBusy] = useState(false);
  const field = useRef<HTMLInputElement>(null);
  useEffect(() => field.current?.focus(), []);

  async function send(event: Event) {
    event.preventDefault();
    if (busy) return;
    setBusy(true);
    setError("");
    try {
      await signIn(way === "key" ? { key: keyIn(secret) } : { password: secret });
      onSignedIn();
    } catch (problem) {
      setError((problem as Error).message);
      setBusy(false);
      field.current?.focus();
    }
  }

  function pick(next: Way) {
    setWay(next);
    setSecret("");
    setError("");
  }

  return (
    <main class="card">
      <h1>Sign in</h1>
      <form onSubmit={send}>
        <fieldset class="switch">
          <legend class="hidden">How you sign in</legend>
          {(["key", "password"] as const).map((option) => (
            <label key={option}>
              <input
                type="radio"
                name="way"
                checked={way === option}
                onChange={() => pick(option)}
              />
              <span>{option === "key" ? "I was invited" : "I run this server"}</span>
            </label>
          ))}
        </fieldset>
        <label class="field">
          <span>{way === "key" ? "Your invitation" : "Password"}</span>
          <input
            key={way}
            ref={field}
            {...(way === "key"
              ? { type: "text" as const, autocomplete: "off" }
              : { type: "password" as const, autocomplete: "current-password" })}
            autocapitalize="off"
            spellcheck={false}
            required
            aria-describedby="sign-in-help sign-in-error"
            value={secret}
            onInput={(event) => setSecret(event.currentTarget.value)}
          />
        </label>
        <p id="sign-in-help" class="muted">
          {way === "key"
            ? "Paste the link or the key you were sent."
            : "The password you chose when you set up the server."}
        </p>
        <p id="sign-in-error" class="error" role="alert">
          {error}
        </p>
        <button class="main" type="submit" aria-disabled={busy}>
          {busy ? "Signing you in…" : "Sign in"}
        </button>
      </form>
      {server && (
        <p class="server muted">
          <span>Server: {server.host}</span>
          <button type="button" onClick={server.change}>
            Change server
          </button>
        </p>
      )}
    </main>
  );
}
