import type { ComponentChildren } from "preact";
import { useEffect, useId, useRef } from "preact/hooks";

interface Props {
  title: string;
  onClose(): void;
  /** Fills a phone's screen. */
  full?: boolean;
  children: ComponentChildren;
}

/** A dialog over the screen. Esc or Close closes it, and the focus goes back by itself. */
export function Sheet({ title, onClose, full = false, children }: Props) {
  const self = useRef<HTMLDialogElement>(null);
  const id = useId();
  useEffect(() => {
    self.current?.showModal();
    return () => self.current?.close();
  }, []);
  return (
    <dialog ref={self} class={full ? "sheet full" : "sheet"} aria-labelledby={id} onClose={onClose}>
      <header>
        <h2 id={id}>{title}</h2>
        <button type="button" onClick={() => self.current?.close()}>
          Close
        </button>
      </header>
      {children}
    </dialog>
  );
}
