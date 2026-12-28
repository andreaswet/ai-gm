import type { ComponentChildren } from "preact";
import { useEffect, useRef } from "preact/hooks";

/** A screen's heading. It takes the focus when the screen opens, so it is read out first. */
export function Heading({ children }: { children: ComponentChildren }) {
  const self = useRef<HTMLHeadingElement>(null);
  useEffect(() => self.current?.focus(), []);
  return (
    <h1 ref={self} tabIndex={-1}>
      {children}
    </h1>
  );
}
