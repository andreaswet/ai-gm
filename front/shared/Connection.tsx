import { useEffect, useState } from "preact/hooks";

/** Says that the connection is lost, and that it is back. The status line stays in the page,
 * so that a screen reader reads each change once. */
export function Connection({ lost, onRetry }: { lost: boolean; onRetry(): void }) {
  const [line, setLine] = useState("");
  const [slow, setSlow] = useState(false);
  useEffect(() => {
    if (lost) {
      setLine("Connection lost. Trying again…");
      const timer = setTimeout(() => setSlow(true), 30_000);
      return () => clearTimeout(timer);
    }
    setSlow(false);
    setLine((before) => before && "Back again.");
    const timer = setTimeout(() => setLine(""), 3_000);
    return () => clearTimeout(timer);
  }, [lost]);
  return (
    <div class={line ? "strip" : undefined}>
      <p role="status">{line}</p>
      {lost && slow && (
        <button type="button" onClick={onRetry}>
          Try now
        </button>
      )}
    </div>
  );
}
