import { useEffect, useRef } from "preact/hooks";
import type { Playing } from "../api";
import type { Game } from "./game";

/** Where the player writes what their hero does. The words stay until the turn is told. */
export function TextBox({ game, state }: { game: Game; state: Playing }) {
  const field = useRef<HTMLTextAreaElement>(null);
  const { draft, setDraft, writing } = game;
  const { yours, turn_of, waiting, ended } = state;
  useEffect(() => {
    const slash = (event: KeyboardEvent) => {
      const at = event.target as HTMLElement;
      if (event.key !== "/" || at.closest("input, textarea, select, dialog")) return;
      event.preventDefault();
      field.current?.focus();
    };
    addEventListener("keydown", slash);
    return () => removeEventListener("keydown", slash);
  }, []);
  // The box grows with the words, up to the limit in the style sheet.
  useEffect(() => {
    const box = field.current;
    if (!box) return;
    box.style.height = "auto";
    box.style.height = `${box.scrollHeight + 2}px`;
  }, [draft]);

  if (ended) return null;
  if (yours.length === 0) {
    return <p class="muted">You are watching. You have no hero in this campaign.</p>;
  }
  const others = turn_of !== null && !yours.includes(turn_of);
  const why = writing
    ? "The game master is writing."
    : waiting
      ? "The turn above comes first."
      : others
        ? "It isn't your turn yet."
        : "";

  function send(event: Event) {
    event.preventDefault();
    if (!why && draft.trim()) game.say(draft.trim());
  }
  return (
    <form class="say" onSubmit={send}>
      <textarea
        ref={field}
        id="say"
        rows={1}
        maxLength={8000}
        aria-label="What do you do?"
        placeholder="Say what you do"
        value={draft}
        onInput={(event) => setDraft(event.currentTarget.value)}
        onKeyDown={(event) => {
          if (event.key === "Enter" && !event.shiftKey && !event.isComposing) send(event);
        }}
      />
      <button class="send" aria-disabled={why !== ""} aria-describedby="why-not">
        Send
      </button>
      <span id="why-not" class={draft.trim() && !writing ? "muted" : "hidden"}>
        {why}
      </span>
    </form>
  );
}
