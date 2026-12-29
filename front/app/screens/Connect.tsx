import { useEffect, useRef, useState } from "preact/hooks";
import { bridge } from "./bridge";

interface Props {
  /** The server so far, if there is one to go back to. */
  server: string | null;
  onBack(): void;
  /** Connected. `text` is what the player gave, which may hold an invitation's key. */
  onConnected(text: string): void;
}

/** Asks for the server's address, or an invitation link, which holds it. */
export function Connect({ server, onBack, onConnected }: Props) {
  const [text, setText] = useState(server ?? "");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const field = useRef<HTMLInputElement>(null);
  const pick = () => {
    field.current?.focus();
    field.current?.select();
  };
  useEffect(pick, []);

  async function send(event: Event) {
    event.preventDefault();
    if (busy) return;
    setBusy(true);
    setError("");
    const problem = await bridge.connect(text);
    if (problem === null) return onConnected(text);
    setError(problem);
    setBusy(false);
    pick();
  }

  return (
    <main class="card">
      <h1>Connect to a game</h1>
      <form onSubmit={send}>
        <label class="field">
          <span>Server address or invitation link</span>
          <input
            ref={field}
            type="text"
            autocomplete="off"
            autocapitalize="off"
            spellcheck={false}
            required
            aria-describedby="connect-help connect-error"
            value={text}
            onInput={(event) => setText(event.currentTarget.value)}
          />
        </label>
        <p id="connect-help" class="muted">
          Paste the invitation link you were sent, or type the address of your server.
        </p>
        <p id="connect-error" class="error" role="alert">
          {error}
        </p>
        <button class="main" type="submit" aria-disabled={busy}>
          {busy ? "Checking…" : "Connect"}
        </button>
        {server !== null && (
          <button type="button" onClick={onBack}>
            Back
          </button>
        )}
      </form>
    </main>
  );
}
