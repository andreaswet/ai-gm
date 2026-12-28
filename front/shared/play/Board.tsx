import { useState } from "preact/hooks";
import type { Board as Data } from "../api";
import { Sheet } from "./Sheet";

const SIDE = 40;
const TALL = Math.sqrt(3) * (SIDE / 2);

/** The middle of a cell. Hexes are flat-topped, and every other column sits half a hex lower. */
function middle(grid: string, [x, y]: [number, number]): [number, number] {
  return grid === "hex"
    ? [SIDE / 2 + x * SIDE * 0.75, TALL * (y + 0.5 + (x % 2) / 2)]
    : [SIDE * (x + 0.5), SIDE * (y + 0.5)];
}

function outline(grid: string, at: [number, number]): string {
  const [cx, cy] = middle(grid, at);
  const corners = grid === "hex" ? 6 : 4;
  const reach = grid === "hex" ? SIDE / 2 : SIDE / Math.SQRT2;
  const turn = grid === "hex" ? 0 : Math.PI / 4;
  return Array.from({ length: corners }, (_, n) => {
    const angle = turn + (2 * Math.PI * n) / corners;
    return `${(cx + reach * Math.cos(angle)).toFixed(1)},${(cy + reach * Math.sin(angle)).toFixed(1)}`;
  }).join(" ");
}

/** A piece's name with what is the matter with it: The Raven (on fire). */
const label = ({ name, states }: Data["pieces"][number]) =>
  states.length ? `${name} (${states.join(", ")})` : name;

/** What a cell is on a board without a picture, drawn around its middle. */
const SIGNS: Record<string, string> = {
  ground: "M-9 6l6-12M-3 6l6-12M3 6l6-12",
  door: "M-9 0h18",
  ascent: "M-9 -6h6M-6 0h12M-3 6h12",
};

function Picture({ board }: { board: Data }) {
  const { grid, width, height } = board;
  const hex = grid === "hex";
  const wide = hex ? SIDE * (0.75 * width + 0.25) : SIDE * width;
  const tall = hex ? TALL * (height + (width > 1 ? 0.5 : 0)) : SIDE * height;
  const kinds = new Map(board.cells.map((cell) => [`${cell.at}`, cell]));
  const kindAt = (at: [number, number]) => (!board.picture && kinds.get(`${at}`)?.kind) || "";
  const cells: [number, number][] = [];
  for (let y = 0; y < height; y++) for (let x = 0; x < width; x++) cells.push([x, y]);
  return (
    <svg class="board" viewBox={`-1 -1 ${wide + 2} ${tall + 2}`} aria-hidden="true">
      {board.picture && (
        <image href={board.picture} width={wide} height={tall} preserveAspectRatio="none" />
      )}
      {cells.map((at) => {
        const cell = kinds.get(`${at}`);
        const kind = kindAt(at);
        const [cx, cy] = middle(grid, at);
        return (
          <g key={`${at}`} class={`cell ${kind}`}>
            {cell && <title>{cell.name || cell.kind}</title>}
            <polygon points={outline(grid, at)} />
            {SIGNS[kind] && <path d={SIGNS[kind]} transform={`translate(${cx} ${cy})`} />}
          </g>
        );
      })}
      {board.reach.map((at) => (
        <polygon key={`${at}`} class={`reach ${kindAt(at)}`} points={outline(grid, at)} />
      ))}
      {board.pieces.map((piece) => {
        const [cx, cy] = middle(grid, piece.at);
        return (
          <g
            key={piece.id}
            class={`piece ${piece.party ? "party" : "foe"} ${piece.current ? "current" : ""}`}
            transform={`translate(${cx} ${cy})`}
          >
            <title>{label(piece)}</title>
            {piece.facing !== null && (
              <path d={`M0 ${-SIDE / 2 + 1}l5 8h-10z`} transform={`rotate(${piece.facing * 60})`} />
            )}
            {piece.party ? <circle r="11" /> : <rect x="-10" y="-10" width="20" height="20" />}
            <text y="4.5">{piece.mark}</text>
          </g>
        );
      })}
    </svg>
  );
}

/** The flat board of a fight, drawn from its data, and the same in words. */
export function Board({ board, open }: { board: Data; open: boolean }) {
  const [large, setLarge] = useState(false);
  const picture = <Picture board={board} />;
  return (
    <section>
      <h2>{board.title}</h2>
      {board.note && <p class="muted">{board.note}</p>}
      {open && picture}
      <button type="button" onClick={() => setLarge(true)}>
        Open the board
      </button>
      {large && (
        <Sheet full title={board.title} onClose={() => setLarge(false)}>
          <div class="map" style={{ "--cells": board.width }}>
            {picture}
          </div>
          <ul class="plain">
            {board.pieces.map((piece) => (
              <li key={piece.id}>
                {piece.mark} {label(piece)}
                {piece.current && " (acts now)"}
              </li>
            ))}
          </ul>
        </Sheet>
      )}
    </section>
  );
}
