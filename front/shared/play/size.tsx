import { useLayoutEffect, useRef, useState } from "preact/hooks";

const SIZE = "aigm-text-size";
const WIDTH = "aigm-story-width";
const SIZES = [
  ["", "Normal"],
  ["larger", "Larger"],
  ["largest", "Largest"],
];

/** Gives the whole screen the text size that was picked on this device. */
export function wearSize(size = localStorage.getItem(SIZE) ?? ""): void {
  document.documentElement.dataset.size = size;
}

export function TextSize({ wide }: { wide: boolean }) {
  const sizes = wide ? SIZES : SIZES.slice(0, 2);
  const [size, setSize] = useState(localStorage.getItem(SIZE) ?? "");
  function pick(size: string) {
    localStorage.setItem(SIZE, size);
    wearSize(size);
    setSize(size);
  }
  return (
    <details class="fold">
      <summary>Text size</summary>
      <fieldset class={wide ? "switch three" : "switch"} aria-label="Text size">
        {sizes.map(([value, name]) => (
          <label key={value}>
            <input type="radio" name="size" checked={size === value || (size === "largest" && value === sizes.at(-1)![0])} onChange={() => pick(value)} />
            <span>{name}</span>
          </label>
        ))}
      </fieldset>
    </details>
  );
}

/** The story's width in rem as it was set on this device, or 0 for the usual one. */
export function useStoryWidth(): [number, (rem: number) => void] {
  const [width, setWidth] = useState(Number(localStorage.getItem(WIDTH)) || 0);
  return [
    width,
    (rem) => {
      localStorage.setItem(WIDTH, `${rem}`);
      setWidth(rem);
    },
  ];
}

const LEAST = 28;
const MOST = 64;
const USUAL = 48;

const rem = () => parseFloat(getComputedStyle(document.documentElement).fontSize);

/** The story's edge, to drag or move with the arrow keys. A double click brings the usual width back. */
export function Grip({ width, onWidth }: { width: number; onWidth(rem: number): void }) {
  const self = useRef<HTMLDivElement>(null);
  // As wide as the story stands, which can be less than was asked.
  const measured = () => self.current!.parentElement!.offsetWidth / rem();
  const [now, setNow] = useState(width || USUAL);
  useLayoutEffect(() => {
    const watch = new ResizeObserver(() => setNow(measured()));
    watch.observe(self.current!.parentElement!);
    return () => watch.disconnect();
  }, []);
  const put = (rem: number) => onWidth(Math.min(Math.max(Math.round(rem * 4) / 4, LEAST), MOST));
  function drag(event: PointerEvent) {
    const grip = event.currentTarget as HTMLElement;
    if (!grip.hasPointerCapture(event.pointerId)) return;
    const column = grip.closest("main")!.getBoundingClientRect();
    const aside = grip.closest("main")!.querySelector("aside")!.getBoundingClientRect();
    const middle = (column.left + aside.left) / 2; // the story stays in the middle of its column
    put((2 * (event.clientX - middle)) / rem());
  }
  function key(event: KeyboardEvent) {
    const from = measured();
    const to = { ArrowLeft: from - 1, ArrowRight: from + 1, Home: LEAST, End: MOST }[event.key];
    if (to === undefined) return;
    event.preventDefault();
    put(to);
  }
  return (
    <div
      ref={self}
      class="grip"
      role="separator"
      aria-orientation="vertical"
      aria-label="Width of the story"
      aria-valuemin={LEAST}
      aria-valuemax={MOST}
      aria-valuenow={Math.round(now)}
      tabIndex={0}
      onPointerDown={(event) => event.currentTarget.setPointerCapture(event.pointerId)}
      onPointerMove={drag}
      onDblClick={() => onWidth(0)}
      onKeyDown={key}
    />
  );
}
