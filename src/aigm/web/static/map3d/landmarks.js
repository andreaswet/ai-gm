// The things that stand on the map: towns, farms, towers, ruins, bridges. A map file
// names a model for each feature; the models here are general (a "tower", a "village"),
// never a setting's own places. Every model fits inside one hex and stands at most twice
// as tall as a tree.

import * as THREE from "./three.module.js";
import { Builder, kitMaterial } from "./kit.js";
import { TREE_HEIGHT, bush, deadTree, leafMaterial, leafTree, merge } from "./flora.js";
import { hash2, rng } from "./noise.js";

const TAU = Math.PI * 2;
const MAX_TOP = TREE_HEIGHT * 2;
const SCALE = 1.15; // buildings against the map: a house stands about half a tree high

// Small props shared by the models. Each draws at the builder's current frame.
const prop = {
  barrel: (b) => b.drum(0.006, 0.012, "wood", { sides: 6, lid: "wood", tint: [0.8, 0.7, 0.6] }),
  crate: (b) => b.box(0.014, 0.011, 0.012, "wood", { tint: [0.95, 0.85, 0.7] }),
  woodpile: (b) => b.box(0.034, 0.014, 0.014, "logs", { top: "logs", tint: [0.9, 0.8, 0.65] }),
  haystack: (b) => {
    b.drum(0.016, 0.016, "thatch", { sides: 7, r1: 0.014 });
    b.cone(0.016, 0.014, "thatch", { sides: 7, y: 0.016 });
  },
  well: (b) => {
    b.drum(0.012, 0.012, "stone", { sides: 8, lid: "dark" });
    b.at(-0.012, 0, 0, 0, (c) => c.box(0.003, 0.03, 0.003, "wood"));
    b.at(0.012, 0, 0, 0, (c) => c.box(0.003, 0.03, 0.003, "wood"));
    b.gableRoof(0.03, 0.022, 0.03, 0.01, "wood", { over: 0.003 });
  },
  cart: (b) => {
    b.box(0.028, 0.008, 0.016, "wood", { y: 0.006 });
    for (const z of [-0.009, 0.009]) b.at(0, 0.006, z, 0, (c) => c.tilt(Math.PI / 2, 0, (d) => d.drum(0.006, 0.002, "wood", { sides: 8, lid: "wood", tint: [0.5, 0.4, 0.3] })));
    b.at(0.022, 0.008, 0, 0, (c) => c.box(0.018, 0.002, 0.002, "wood"));
  },
  tent: (b, size = 1, tint = [1, 1, 1]) => {
    const w = 0.036 * size;
    const d = 0.05 * size;
    const h = 0.032 * size;
    const o = { tint, shade: [0.8, 1.05] };
    b.quad([-w, 0, d / 2], [-w, 0, -d / 2], [0, h, -d / 2], [0, h, d / 2], "cloth", o);
    b.quad([w, 0, -d / 2], [w, 0, d / 2], [0, h, d / 2], [0, h, -d / 2], "cloth", o);
    b.tri([w, 0, -d / 2], [-w, 0, -d / 2], [0, h, -d / 2], "cloth", o);
    b.tri([-w * 0.35, 0, d / 2 + 0.0005], [w * 0.35, 0, d / 2 + 0.0005], [0, h * 0.8, d / 2 + 0.0005], "dark");
  },
  flag: (b, h = 0.12, tile = "banner", tint = [1, 1, 1]) => {
    b.box(0.003, h, 0.003, "wood", { tint: [0.6, 0.5, 0.4] });
    b.quad([0.002, h - 0.036, 0], [0.034, h - 0.032, 0], [0.034, h - 0.004, 0], [0.002, h - 0.002, 0], tile, { tint });
  },
  stall: (b, tint) => {
    for (const [x, z] of [[-0.015, -0.01], [0.015, -0.01], [-0.015, 0.01], [0.015, 0.01]]) b.at(x, 0, z, 0, (c) => c.box(0.002, 0.022, 0.002, "wood"));
    b.box(0.03, 0.009, 0.016, "wood");
    b.gableRoof(0.034, 0.024, 0.022, 0.008, "cloth", { tint, over: 0.003 });
  },
  post: (b, h = 0.03) => b.box(0.003, h, 0.003, "wood", { tint: [0.6, 0.5, 0.4] }),
  grave: (b) => b.box(0.008, 0.012, 0.003, "ruin"),
  pillar: (b, h = 0.07, tile = "ruin") => {
    b.box(0.016, 0.006, 0.016, tile);
    b.drum(0.0055, h, tile, { sides: 7, lid: tile, y: 0.006 });
  },
  crenels: (b, r, y, tile, n = 8, tint = [1, 1, 1]) => {
    for (let i = 0; i < n; i++) {
      const a = (TAU * i) / n;
      b.at(Math.cos(a) * r, y, Math.sin(a) * r, -a, (c) => c.box(0.006, 0.011, r * 0.5, tile, { tint, shade: [0.9, 1] }));
    }
  },
};

// A fence or low wall along points [[x, z], ...] in the builder's frame.
function fence(c, points, { h = 0.012, tile = "wood", thick = 0.003, posts = true } = {}) {
  for (let i = 1; i < points.length; i++) {
    const [x0, z0] = points[i - 1];
    const [x1, z1] = points[i];
    const len = Math.hypot(x1 - x0, z1 - z0);
    const rot = -Math.atan2(z1 - z0, x1 - x0);
    c.put((x0 + x1) / 2, (z0 + z1) / 2, rot, (b) => {
      if (tile === "wood") {
        b.box(len, 0.003, thick, tile, { y: h * 0.45, tint: [0.75, 0.62, 0.48] });
        b.box(len, 0.003, thick, tile, { y: h * 0.85, tint: [0.75, 0.62, 0.48] });
      } else b.box(len, h, thick, tile);
    });
    if (posts && tile === "wood") c.put(x0, z0, 0, (b) => prop.post(b, h * 1.15));
  }
}

function ring(n, r, fn, phase = 0) {
  for (let i = 0; i < n; i++) {
    const a = phase + (TAU * i) / n;
    fn(Math.cos(a) * r, Math.sin(a) * r, a, i);
  }
}

const cottage = (rand, style = "logs") => ({
  w: 0.085 + rand() * 0.035,
  d: 0.06 + rand() * 0.018,
  wall: 0.04 + rand() * 0.012,
  rise: 0.036 + rand() * 0.014,
  walls: style,
  upper: style === "timber" ? "timber" : "wood",
  roof: rand() < 0.75 ? "thatch" : "tile",
  tint: [0.9 + rand() * 0.14, 0.88 + rand() * 0.12, 0.84 + rand() * 0.12],
  roofTint: [0.84 + rand() * 0.2, 0.84 + rand() * 0.18, 0.8 + rand() * 0.18],
  windows: 2 + Math.floor(rand() * 3),
  chimney: rand() < 0.5,
});

// --- the models -------------------------------------------------------------------

const MODELS = {
  town: {
    pad: { radius: 0.66, soft: 0.4 },
    pads: () => [{ dx: 0.02, dz: -0.02, radius: 0.1, lift: 0.05, soft: 1.1 }],
    clear: 0.78,
    build(c) {
      const { rand } = c;
      const gates = [Math.PI / 2 + 0.25, Math.PI * 1.22, -0.3, Math.PI * 0.72 + 2.2];
      const rx = 0.62;
      const rz = 0.54;
      c.blot(0, 0, 0.6, "#8f7d5c", 0.8, 1.15);
      for (const g of gates) c.path([[Math.cos(g) * rx * 1.1, Math.sin(g) * rz * 1.1], [Math.cos(g) * 0.3, Math.sin(g) * 0.28], [0.05, 0.12]], 0.05, "#b39c72", 0.9);
      c.path(Array.from({ length: 25 }, (_, i) => [Math.cos((i / 24) * TAU) * 0.34, Math.sin((i / 24) * TAU) * 0.3]), 0.035, "#a8926a", 0.8);
      // The old temple on its hill: a broken ring wall, pillars and a round shrine.
      c.blot(0.02, -0.02, 0.12, "#8c8a78", 0.9);
      c.put(0.02, -0.02, 0.4, (b) => {
        b.drum(0.085, 0.03, "ruin", { sides: 12, heights: [0.03, 0.045, 0.02, 0.012, 0.035, 0.05, 0.03, 0.01, 0.0, 0.0, 0.025, 0.04], arc: [0, TAU] });
        b.drum(0.03, 0.035, "ruin", { sides: 9, lid: "ruin", tint: [0.95, 0.95, 0.9] });
        b.cone(0.03, 0.012, "ruin", { sides: 9, y: 0.035 });
        ring(6, 0.058, (x, z, a, i) => b.at(x, 0, z, a, (d) => prop.pillar(d, i % 3 === 0 ? 0.03 : 0.055)));
      });
      // The keep.
      c.put(0.2, -0.1, 0.2, (b) => {
        b.box(0.075, 0.15, 0.075, "stone", { top: "stone" });
        for (const [x, z] of [[-1, -1], [1, -1], [-1, 1], [1, 1], [0, -1], [0, 1], [-1, 0], [1, 0]]) b.at(x * 0.033, 0.15, z * 0.033, 0, (d) => d.box(0.012, 0.012, 0.012, "stone"));
        b.at(0, 0.15, 0, 0, (d) => prop.flag(d, 0.08));
        b.at(0.06, 0, 0.01, 0, (d) => d.house({ w: 0.06, d: 0.05, wall: 0.05, rise: 0.03, walls: "stone", roof: "slate", windows: 2 }));
      });
      // The big inn.
      c.put(-0.16, 0.13, 0.5, (b) => {
        b.house({ w: 0.16, d: 0.085, wall: 0.072, rise: 0.05, walls: "timber", roof: "thatch", windows: 4, chimney: true });
        b.at(0.05, 0, 0.07, Math.PI / 2, (d) => d.house({ w: 0.075, d: 0.06, wall: 0.04, rise: 0.035, walls: "timber", roof: "thatch", windows: 2, door: false }));
      });
      c.smoke(-0.13, 0.13, 0.13);
      // Houses in three rough rings, doors to the middle.
      const taken = [[0.02, -0.02, 0.15], [0.2, -0.1, 0.1], [-0.16, 0.13, 0.13], [0.42, 0.26, 0.09], [0.05, 0.16, 0.07]];
      let smokes = 0;
      for (const [r, n] of [[0.22, 7], [0.36, 13], [0.49, 19]]) {
        ring(n, 1, (ux, uz, a) => {
          const k = r / 0.55;
          const x = ux * rx * k + (rand() - 0.5) * 0.03;
          const z = uz * rz * k + (rand() - 0.5) * 0.03;
          if (gates.some((g) => Math.abs(Math.atan2(Math.sin(a - g), Math.cos(a - g))) < 0.19 * (0.4 / r))) return;
          if (taken.some(([tx, tz, tr]) => Math.hypot(x - tx, z - tz) < tr)) return;
          const spec = cottage(rand, rand() < 0.6 ? "logs" : "timber");
          c.put(x, z, -Math.PI / 2 - a + (rand() - 0.5) * 0.5, (b) => b.house(spec));
          if (spec.chimney && smokes++ % 3 === 0) c.smoke(x, z, 0.09);
          if (rand() < 0.3) c.put(x + ux * 0.05, z + uz * 0.05, rand() * 3, (b) => (rand() < 0.5 ? prop.woodpile(b) : prop.barrel(b)));
        }, rand() * 0.6);
      }
      // The palisade with its gates.
      const n = 54;
      for (let i = 0; i < n; i++) {
        const a0 = (TAU * i) / n;
        const a1 = (TAU * (i + 1)) / n;
        const mid = (a0 + a1) / 2;
        if (gates.slice(0, 3).some((g) => Math.abs(Math.atan2(Math.sin(mid - g), Math.cos(mid - g))) < 0.085)) continue;
        const wob = (a) => 1 + (hash2(Math.round(a * 20), 3, 9) - 0.5) * 0.05;
        const p0 = [Math.cos(a0) * rx * wob(a0), Math.sin(a0) * rz * wob(a0)];
        const p1 = [Math.cos(a1) * rx * wob(a1), Math.sin(a1) * rz * wob(a1)];
        const len = Math.hypot(p1[0] - p0[0], p1[1] - p0[1]) + 0.004;
        c.put((p0[0] + p1[0]) / 2, (p0[1] + p1[1]) / 2, -Math.atan2(p1[1] - p0[1], p1[0] - p0[0]), (b) => {
          b.box(len, 0.034 + rand() * 0.006, 0.007, "wood", { tint: [0.82, 0.72, 0.6] });
        });
      }
      for (const g of gates.slice(0, 3)) {
        for (const side of [-1, 1]) {
          const a = g + side * 0.1;
          c.put(Math.cos(a) * rx, Math.sin(a) * rz, -g, (b) => {
            b.box(0.026, 0.06, 0.026, "wood", { tint: [0.8, 0.7, 0.58] });
            b.hipRoof(0.03, 0.03, 0.06, 0.016, "thatch", { ridge: 0.05, over: 0.004 });
          });
        }
      }
      // Market, well, mill and clutter.
      const cloths = [[0.75, 0.25, 0.2], [0.9, 0.85, 0.7], [0.3, 0.45, 0.6], [0.85, 0.7, 0.3]];
      cloths.forEach((tint, i) => c.put(0.02 + i * 0.045, 0.16 + (i % 2) * 0.03, 0.2 * i, (b) => prop.stall(b, tint)));
      c.put(-0.03, 0.2, 0, (b) => prop.well(b));
      c.put(0.42, 0.26, -0.6, (b) => {
        b.drum(0.03, 0.1, "cloth", { r1: 0.02, sides: 9, tint: [0.92, 0.88, 0.8] });
        b.cone(0.022, 0.03, "thatch", { sides: 9, y: 0.1, over: 0.004 });
        b.at(0, 0.09, 0.024, 0, (d) => {
          for (let k = 0; k < 4; k++) d.tilt(0, (TAU * k) / 4 + 0.4, (e) => e.quad([0.004, 0.008, 0], [0.018, 0.008, 0], [0.018, 0.07, 0], [0.004, 0.07, 0], "cloth", { tint: [0.9, 0.85, 0.75] }));
        });
      });
      for (let i = 0; i < 6; i++) c.put((rand() - 0.5) * 0.5, (rand() - 0.5) * 0.4, rand() * 6, (b) => [prop.cart, prop.crate, prop.barrel][i % 3](b));
      for (let i = 0; i < 5; i++) c.tree((rand() - 0.5) * 0.9, (rand() - 0.5) * 0.8, 0.6 + rand() * 0.25);
    },
  },

  village: {
    pad: { radius: 0.42 },
    clear: 0.5,
    build(c) {
      const { rand } = c;
      c.blot(0, 0, 0.36, "#8a8258", 0.55, 1.2);
      c.blot(0, 0, 0.12, "#9a8a64", 0.6);
      ring(8, 0.27, (x, z, a, i) => {
        const spec = cottage(rand, "logs");
        spec.roof = "thatch";
        c.put(x + (rand() - 0.5) * 0.05, z + (rand() - 0.5) * 0.05, -Math.PI / 2 - a + (rand() - 0.5) * 0.4, (b) => b.house(spec));
        if (i % 3 === 0) c.smoke(x, z, 0.085);
        if (i % 2) c.put(x * 1.3, z * 1.3, a, (b) => prop.woodpile(b));
      }, 0.3);
      c.put(0, 0, 0, (b) => prop.well(b));
      c.put(0.07, -0.04, 0.5, (b) => {
        b.box(0.02, 0.02, 0.02, "ruin");
        b.hipRoof(0.022, 0.022, 0.02, 0.014, "slate", { ridge: 0.05, over: 0.003 });
      });
      fence(c, [[-0.12, 0.4], [0.0, 0.43], [0.14, 0.4]]);
      c.put(-0.08, 0.36, 0, (b) => prop.haystack(b));
      c.put(0.05, 0.37, 0, (b) => prop.haystack(b));
      c.put(-0.06, 0.07, 1, (b) => prop.cart(b));
    },
  },

  hamlet: {
    pad: { radius: 0.3 },
    clear: 0.36,
    build(c) {
      const { rand } = c;
      c.blot(0, 0, 0.26, "#8f8460", 0.55, 1.4);
      [[-0.16, -0.05, 0.2], [0.0, -0.1, -0.1], [0.15, -0.02, 0.3], [0.04, 0.1, 3.3]].forEach(([x, z, r], i) => {
        c.put(x, z, r, (b) => b.house(cottage(rand, i % 2 ? "timber" : "logs")));
        if (i === 1) c.smoke(x, z, 0.085);
      });
      fence(c, [[-0.2, 0.12], [-0.08, 0.17], [-0.05, 0.08]]);
      c.put(-0.14, 0.1, 0, (b) => prop.haystack(b));
      c.put(0.16, 0.1, 0.8, (b) => prop.cart(b));
      c.put(0.1, -0.16, 0.2, (b) => prop.woodpile(b));
    },
  },

  farm: {
    pad: { radius: 0.5, soft: 0.5 },
    clear: 0.62,
    build(c) {
      const { rand } = c;
      // Three to five field strips in different crops, with tracks between them.
      const crops = [[1.25, 0.98, 0.42], [0.55, 0.85, 0.3], [0.62, 0.44, 0.3], [1.3, 1.16, 0.62], [0.78, 0.95, 0.36]];
      const strips = 3 + Math.floor(rand() * 3);
      const order = [0, 1, 2, 3, 4].sort(() => rand() - 0.5);
      for (let i = 0; i < strips; i++) {
        const right = i % 2 === 0;
        const z = -0.33 + Math.floor(i / 2) * 0.24 + (right ? 0 : 0.05);
        c.field(right ? 0.24 : -0.26, z + 0.05, 0.4, 0.2, (rand() - 0.5) * 0.08, crops[order[i]], rand() < 0.5);
      }
      c.path([[-0.02, -0.45], [0.0, -0.1], [-0.02, 0.2], [0.0, 0.45]], 0.035, "#a8946c", 0.8);
      c.blot(-0.02, 0.3, 0.13, "#958564", 0.75);
      c.put(-0.08, 0.3, 0.1, (b) => b.house({ ...cottage(rand, "timber"), chimney: true, roof: "thatch" }));
      c.smoke(-0.06, 0.3, 0.085);
      c.put(0.08, 0.34, Math.PI / 2, (b) => b.house({ w: 0.11, d: 0.075, wall: 0.045, rise: 0.045, walls: "wood", roof: "thatch", windows: 0, upper: "wood" }));
      fence(c, [[-0.16, 0.4], [-0.16, 0.22], [-0.04, 0.2]]);
      for (let i = 0; i < 3; i++) c.put(0.02 + i * 0.04, 0.22 + (i % 2) * 0.03, 0, (b) => prop.haystack(b));
      c.put(-0.01, 0.38, 0.5, (b) => prop.cart(b));
      c.tree(-0.2, 0.36, 0.8);
      c.tree(0.19, 0.4, 0.7);
    },
  },

  inn: {
    pad: { radius: 0.3 },
    clear: 0.36,
    build(c) {
      c.blot(0, 0, 0.26, "#958563", 0.7, 1.2);
      c.put(-0.03, -0.03, 0, (b) => {
        b.house({ w: 0.17, d: 0.085, wall: 0.07, rise: 0.05, walls: "timber", roof: "thatch", windows: 4, chimney: true });
        b.at(0.052, 0, 0.075, Math.PI / 2, (d) => d.house({ w: 0.08, d: 0.062, wall: 0.042, rise: 0.036, walls: "timber", roof: "thatch", windows: 2, door: false }));
        b.at(-0.03, 0, 0.07, 0, (d) => {
          prop.post(d, 0.04);
          d.box(0.016, 0.012, 0.002, "banner", { y: 0.026 });
        });
      });
      c.smoke(0.01, -0.04, 0.13);
      c.put(-0.17, 0.08, Math.PI / 2, (b) => {
        for (const [x, z] of [[-0.04, -0.025], [0.04, -0.025], [-0.04, 0.025], [0.04, 0.025]]) b.at(x, 0, z, 0, (d) => d.box(0.004, 0.035, 0.004, "wood"));
        b.gableRoof(0.09, 0.06, 0.035, 0.02, "thatch");
        b.at(0, 0, -0.01, 0, (d) => prop.haystack(d));
      });
      fence(c, [[-0.22, 0.16], [-0.06, 0.2], [0.1, 0.19], [0.18, 0.1]]);
      c.put(0.12, 0.1, 0.4, (b) => prop.cart(b));
      c.put(0.07, 0.13, 0, (b) => prop.well(b));
      c.put(-0.1, 0.06, 0, (b) => prop.barrel(b));
      c.put(-0.11, 0.075, 0, (b) => prop.barrel(b));
      c.put(0.13, -0.1, 0.2, (b) => prop.woodpile(b));
    },
  },

  ruined_keep: {
    pad: { radius: 0.36, lift: 0.09, soft: 0.9 },
    clear: 0.42,
    build(c) {
      const { rand } = c;
      c.blot(0, 0, 0.3, "#7d7c60", 0.55, 1.3);
      // The broken keep: walls of uneven height, one corner still tall.
      c.put(-0.08, -0.06, 0.3, (b) => {
        b.drum(0.09, 0.22, "ruin", { sides: 8, heights: [0.21, 0.23, 0.15, 0.06, 0.035, 0.09, 0.05, 0.14], shade: [0.6, 1] });
        b.drum(0.07, 0.01, "earth", { sides: 8, lid: "earth", tint: [0.6, 0.6, 0.5] });
        b.at(0.088, 0, 0, 0, (d) => d.quad([0, 0, 0.014], [0, 0, -0.014], [0, 0.036, -0.014], [0, 0.036, 0.014], "dark"));
        for (let i = 0; i < 5; i++) b.at(0.1 + rand() * 0.05, 0, (rand() - 0.5) * 0.12, 0, (d) => d.rock(0.012 + rand() * 0.01, 0.008, 0.012, { tile: "ruin", seed: i }));
      });
      // Stubs of the old curtain wall, and a corner tower.
      ring(7, 0.29, (x, z, a, i) => {
        if (i === 1 || i === 4) return;
        c.put(x, z, -a + Math.PI / 2, (b) => {
          b.box(0.11 + rand() * 0.05, 0.025 + rand() * 0.035, 0.018, "ruin", { top: "ruin" });
          if (rand() < 0.5) b.at(0.05, 0, 0, 0, (d) => d.box(0.03, 0.06 + rand() * 0.02, 0.018, "ruin"));
        });
      }, 0.5);
      c.put(0.24, 0.17, 0, (b) => b.drum(0.035, 0.08, "ruin", { sides: 8, heights: [0.08, 0.09, 0.05, 0.03, 0.06, 0.075, 0.085, 0.07] }));
      // The great old apple tree in the courtyard.
      c.tree(0.07, 0.03, 1.25, { light: 0x8aa646, dark: 0x2a4420, fruit: 0xe3b83a });
      // The knights' camp.
      c.put(0.1, 0.17, 0.4, (b) => prop.tent(b, 1, [1, 0.95, 0.85]));
      c.put(0.0, 0.2, -0.3, (b) => prop.tent(b, 0.9, [0.8, 0.3, 0.25]));
      c.put(-0.09, 0.15, 0.9, (b) => prop.tent(b, 0.8));
      c.put(0.045, 0.12, 0, (b) => prop.flag(b, 0.11));
      c.fire(0.03, 0.17);
      c.put(0.06, 0.2, 0, (b) => prop.crate(b));
      for (let i = 0; i < 6; i++) c.shrub((rand() - 0.5) * 0.6, (rand() - 0.5) * 0.6, 0.35 + rand() * 0.3);
    },
  },

  spire_tower: {
    pad: { radius: 0.2, lift: 0.1, soft: 1.1 },
    clear: 0.26,
    build(c) {
      const { rand } = c;
      for (let i = 0; i < 5; i++) c.put((rand() - 0.5) * 0.22, (rand() - 0.5) * 0.22, rand() * 6, (b) => b.rock(0.05 + rand() * 0.04, 0.04 + rand() * 0.04, 0.05 + rand() * 0.03, { seed: i + 3 }));
      c.put(0, 0, 0.3, (b) => {
        b.rock(0.1, 0.07, 0.09, { seed: 11 });
        // A tall, narrow, crooked tower.
        let y = 0.06;
        let x = 0;
        [[0.042, 0.11], [0.037, 0.1], [0.033, 0.09]].forEach(([r, h], i) => {
          b.at(x, y, i * 0.004, i * 0.4, (d) => d.drum(r, h, "stone", { r1: r * 0.92, sides: 9, shade: [0.7 + i * 0.1, 1] }));
          y += h;
          x += 0.004;
        });
        b.at(x, y - 0.012, 0, 0, (d) => {
          d.drum(0.042, 0.026, "wood", { sides: 9, tint: [0.8, 0.7, 0.6] });
          d.cone(0.046, 0.085, "slate", { sides: 9, y: 0.026 });
        });
        b.at(0.043, 0.06, 0, 0, (d) => d.quad([0, 0, 0.008], [0, 0, -0.008], [0, 0.026, -0.008], [0, 0.026, 0.008], "door"));
        for (const [yy, a] of [[0.15, 0.6], [0.24, 2.4], [0.3, 4.2]]) {
          b.at(0, yy, 0, a, (d) => d.quad([0.04, 0, 0.006], [0.04, 0, -0.006], [0.04, 0.014, -0.006], [0.04, 0.014, 0.006], "window"));
        }
      });
    },
  },

  tower: {
    pad: { radius: 0.22, min: 0.085, soft: 0.9 },
    clear: 0.25,
    build(c) {
      const { rand } = c;
      c.blot(0, 0, 0.2, "#6f6a4c", 0.6, 1.2);
      c.put(0, 0, 0.2, (b) => {
        b.drum(0.07, 0.03, "ruin", { sides: 10, lid: "ruin" });
        b.drum(0.055, 0.24, "stone", { r1: 0.048, sides: 10, y: 0.02 });
        prop.crenels(b, 0.05, 0.26, "stone", 8);
        b.cone(0.04, 0.07, "slate", { sides: 10, y: 0.26 });
        b.at(0.056, 0.02, 0, 0, (d) => d.quad([0, 0, 0.009], [0, 0, -0.009], [0, 0.028, -0.009], [0, 0.028, 0.009], "door"));
        for (const [yy, a] of [[0.1, 1.2], [0.17, 3.0], [0.21, 5.0], [0.2, 0.2]]) {
          b.at(0, yy, 0, a, (d) => d.quad([0.053, 0, 0.006], [0.053, 0, -0.006], [0.053, 0.016, -0.006], [0.053, 0.016, 0.006], "window"));
        }
        b.at(-0.075, 0, 0.03, 0.5, (d) => {
          d.drum(0.036, 0.09, "stone", { sides: 8 });
          d.cone(0.04, 0.045, "slate", { sides: 8, y: 0.09 });
        });
      });
      // A plank walk out over the marsh.
      c.put(0.14, 0.06, -0.4, (b) => b.box(0.16, 0.004, 0.02, "wood", { y: 0.012 }));
      for (let i = 0; i < 4; i++) c.put(0.08 + i * 0.045, 0.04 + i * 0.018, 0, (b) => prop.post(b, 0.02));
      for (let i = 0; i < 3; i++) c.dead((rand() - 0.5) * 0.36, (rand() - 0.5) * 0.36, 0.6 + rand() * 0.3);
      c.mist(0, 0.1, 0, 0.5);
    },
  },

  temple: {
    pad: { radius: 0.32 },
    clear: 0.4,
    build(c) {
      c.blot(0, 0, 0.3, "#8b8474", 0.7, 1.2);
      c.path([[0.0, 0.34], [0.0, 0.1]], 0.05, "#a59c88", 0.9);
      const dark = [0.72, 0.68, 0.8];
      c.put(0, -0.04, Math.PI / 2, (b) => {
        // Nave with a steep roof, buttresses and a porch of pillars.
        b.box(0.24, 0.012, 0.14, "marble", { top: "marble" });
        b.at(0, 0.012, 0, 0, (d) => {
          d.house({ w: 0.2, d: 0.09, wall: 0.085, rise: 0.08, walls: "marble", roof: "slate", windows: 0, door: false, tint: dark, roofTint: [0.75, 0.7, 0.9] });
          for (const x of [-0.07, -0.02, 0.03, 0.08]) {
            for (const s of [-1, 1]) {
              d.at(x, 0, s * 0.05, 0, (e) => e.box(0.012, 0.06, 0.016, "marble", { tint: dark }));
              d.at(x - 0.025, 0.03, s * 0.0462, s > 0 ? 0 : Math.PI, (e) => e.quad([-0.006, 0, 0], [0.006, 0, 0], [0.006, 0.034, 0], [-0.006, 0.034, 0], "window", { tint: [0.9, 0.6, 1] }));
            }
          }
          // The tall middle spire and two lesser ones at the front.
          d.at(0.02, 0, 0, 0, (e) => {
            e.box(0.05, 0.2, 0.05, "marble", { tint: dark });
            e.cone(0.036, 0.2, "slate", { sides: 4, y: 0.2, tint: [0.7, 0.62, 0.9] });
          });
          for (const s of [-1, 1]) {
            d.at(-0.105, 0, s * 0.045, 0, (e) => {
              e.drum(0.022, 0.15, "marble", { sides: 8, tint: dark });
              e.cone(0.025, 0.11, "slate", { sides: 8, y: 0.15, tint: [0.7, 0.62, 0.9] });
            });
          }
          d.at(-0.1005, 0, 0, 0, (e) => e.quad([-0.001, 0, -0.012], [-0.001, 0, 0.012], [-0.001, 0.04, 0.012], [-0.001, 0.04, -0.012], "door"));
          for (const s of [-1, 1]) d.at(-0.135, -0.012, s * 0.03, 0, (e) => prop.pillar(e, 0.05, "marble"));
        });
      });
      c.flame(0, 0.47, -0.02, 1.3);
      c.flame(-0.03, 0.075, 0.115, 0.7);
      c.flame(0.03, 0.075, 0.115, 0.7);
    },
  },

  chapel: {
    pad: { radius: 0.2 },
    clear: 0.24,
    build(c) {
      const { rand } = c;
      c.blot(0, 0, 0.18, "#8b866a", 0.5, 1.2);
      c.put(0, -0.02, 0.4, (b) => {
        b.house({ w: 0.12, d: 0.065, wall: 0.052, rise: 0.048, walls: "stone", roof: "slate", windows: 4, tint: [0.92, 0.9, 0.86] });
        b.at(0.045, 0.085, 0, 0, (d) => {
          d.box(0.02, 0.035, 0.02, "stone");
          d.cone(0.017, 0.03, "slate", { sides: 4, y: 0.035 });
        });
      });
      for (let i = 0; i < 7; i++) c.put(-0.13 + (i % 4) * 0.03 + rand() * 0.01, 0.08 + Math.floor(i / 4) * 0.035, (rand() - 0.5) * 0.4, (b) => prop.grave(b));
      fence(c, [[-0.17, 0.05], [-0.17, 0.16], [0.0, 0.17]], { tile: "ruin", h: 0.01, thick: 0.008 });
      c.dead(0.13, 0.1, 0.7);
    },
  },

  cave: {
    pad: { radius: 0.2, lift: 0.05, soft: 1.2 },
    clear: 0.24,
    build(c) {
      const { rand } = c;
      c.blot(0.02, 0.12, 0.12, "#7a745e", 0.7);
      c.put(0, -0.03, 0, (b) => {
        b.rock(0.17, 0.15, 0.12, { seed: 4, tint: [0.88, 0.86, 0.82] });
        b.at(-0.13, 0, 0.03, 0.5, (d) => d.rock(0.09, 0.09, 0.08, { seed: 6 }));
        b.at(0.13, 0, 0.02, 1.5, (d) => d.rock(0.1, 0.11, 0.08, { seed: 8, tint: [0.84, 0.82, 0.8] }));
        // The mouth.
        const z = 0.098;
        b.quad([-0.035, 0, z], [0.035, 0, z], [0.03, 0.05, z - 0.012], [-0.03, 0.05, z - 0.012], "dark");
        b.tri([-0.03, 0.05, z - 0.012], [0.03, 0.05, z - 0.012], [0.0, 0.068, z - 0.02], "dark");
        b.at(-0.045, 0, z, 0.2, (d) => d.rock(0.02, 0.05, 0.02, { seed: 9 }));
        b.at(0.046, 0, z, 0.9, (d) => d.rock(0.022, 0.045, 0.02, { seed: 10 }));
      });
      for (const x of [-0.07, 0.07]) {
        c.put(x, 0.12, 0, (b) => prop.post(b, 0.03));
        c.fire(x, 0.12, 0.032, 0.6);
      }
      for (let i = 0; i < 6; i++) c.put((rand() - 0.5) * 0.36, 0.1 + rand() * 0.1, rand() * 6, (b) => b.rock(0.012 + rand() * 0.014, 0.012, 0.014, { seed: i + 20 }));
    },
  },

  mine: {
    pad: { radius: 0.36, soft: 0.8 },
    clear: 0.44,
    build(c) {
      const { rand } = c;
      c.blot(0, 0.02, 0.32, "#8c7d62", 0.75, 1.3);
      c.path([[0, -0.14], [0.02, 0.1], [0.18, 0.2], [0.34, 0.24]], 0.03, "#6d6252", 0.9);
      c.put(0, -0.22, 0, (b) => {
        b.rock(0.2, 0.16, 0.12, { seed: 2 });
        b.at(0.17, 0, 0.03, 1, (d) => d.rock(0.11, 0.1, 0.09, { seed: 5 }));
        b.at(-0.16, 0, 0.02, 2, (d) => d.rock(0.1, 0.12, 0.09, { seed: 7 }));
        // The adit, framed in timber.
        const z = 0.1;
        b.quad([-0.026, 0, z], [0.026, 0, z], [0.026, 0.045, z], [-0.026, 0.045, z], "dark");
        for (const x of [-0.03, 0.03]) b.at(x, 0, z + 0.004, 0, (d) => d.box(0.008, 0.05, 0.008, "wood"));
        b.at(0, 0.048, z + 0.004, 0, (d) => d.box(0.075, 0.008, 0.01, "wood"));
      });
      // Spoil heaps, huts, a hoist and stacked timber.
      for (const [x, z, s] of [[0.2, -0.02, 1], [0.27, 0.08, 0.7], [-0.22, 0.02, 0.8]]) {
        c.put(x, z, rand() * 6, (b) => b.rock(0.07 * s, 0.045 * s, 0.06 * s, { tile: "earth", seed: Math.round(x * 100), tint: [0.75, 0.72, 0.7] }));
      }
      [[-0.15, 0.18, 0.2], [-0.02, 0.24, -0.2], [0.12, 0.3, 0.1]].forEach(([x, z, r], i) => {
        c.put(x, z, r, (b) => b.house({ ...cottage(rand, "logs"), roof: "thatch", chimney: i === 0 }));
      });
      c.smoke(-0.13, 0.18, 0.085);
      c.put(0.09, 0.02, 0.6, (b) => {
        b.box(0.005, 0.07, 0.005, "wood");
        b.at(0.02, 0.065, 0, 0, (d) => d.box(0.05, 0.004, 0.004, "wood"));
        b.at(0.042, 0.03, 0, 0, (d) => d.box(0.0015, 0.036, 0.0015, "dark"));
        b.at(0.042, 0.018, 0, 0, (d) => prop.crate(d));
      });
      c.put(0.02, 0.08, 0.3, (b) => prop.cart(b));
      c.put(-0.07, 0.07, 0.5, (b) => prop.woodpile(b));
      c.put(-0.08, 0.085, 0.5, (b) => prop.woodpile(b));
      for (let i = 0; i < 3; i++) c.put(0.14 + i * 0.016, 0.16, 0, (b) => prop.barrel(b));
    },
  },

  barrows: {
    pad: { radius: 0.2, soft: 2.2 },
    pads: (rand) =>
      [[0, 0, 0.2, 0.085], [-0.36, -0.2, 0.15, 0.06], [0.33, -0.28, 0.16, 0.07], [0.3, 0.26, 0.14, 0.055], [-0.3, 0.3, 0.16, 0.065], [0.02, -0.46, 0.13, 0.05]].map(
        ([dx, dz, radius, lift]) => ({ dx: dx + (rand() - 0.5) * 0.06, dz: dz + (rand() - 0.5) * 0.06, radius: radius * 0.45, lift, soft: 1.6, grass: true }),
      ),
    clear: 0.62,
    build(c) {
      const { rand } = c;
      for (const m of c.f.pads) {
        // A stone doorway in the side of each mound, and a ring of kerb stones.
        const a = rand() * TAU;
        const r = m.radius * 1.75;
        c.put(m.dx + Math.cos(a) * r, m.dz + Math.sin(a) * r, -a + Math.PI / 2, (b) => {
          for (const x of [-0.012, 0.012]) b.at(x, 0, 0, 0, (d) => d.box(0.007, 0.026, 0.008, "ruin"));
          b.at(0, 0.026, 0, 0, (d) => d.box(0.04, 0.007, 0.01, "ruin"));
          b.quad([-0.009, 0, -0.002], [0.009, 0, -0.002], [0.009, 0.026, -0.002], [-0.009, 0.026, -0.002], "dark");
        });
        ring(7, m.radius * 2.3, (x, z, ang, i) => {
          if (i % 3 === 0) return;
          c.put(m.dx + x, m.dz + z, ang, (b) => b.rock(0.008, 0.012 + rand() * 0.012, 0.007, { tile: "ruin", seed: i }));
        }, rand() * 3);
      }
      c.put(0, 0, 0.3, (b) => b.rock(0.012, 0.05, 0.009, { tile: "ruin", seed: 3, flat: 0 }));
      for (let i = 0; i < 2; i++) c.dead((rand() - 0.5) * 0.9, (rand() - 0.5) * 0.9, 0.6);
    },
  },

  chasm: {
    pad: { radius: 0.05, soft: 0.2 },
    pads: (rand) =>
      Array.from({ length: 9 }, (_, i) => {
        const u = (i - 4) / 4;
        return { dx: u * 0.6, dz: Math.sin(u * 3.1) * 0.1 + (rand() - 0.5) * 0.04, radius: 0.15 - Math.abs(u) * 0.08, lift: -0.62, soft: 0.7, dry: true };
      }),
    clear: 0.5,
    build(c) {
      const { rand } = c;
      for (const m of c.f.pads) {
        // Scorched ground at the rim, a red glow welling up, and sparks.
        c.blot(m.dx, m.dz, m.radius * 2.6, "#2a211c", 0.9, 0.6);
        c.glowAt(m.dx, m.dz, 0.06, 2.0 * (m.radius / 0.15 + 0.3));
        if (rand() < 0.5) c.fire(m.dx, m.dz + 0.02, -0.1, 0.9);
      }
      for (let i = 0; i < 16; i++) {
        const m = c.f.pads[Math.floor(rand() * c.f.pads.length)];
        const side = rand() < 0.5 ? -1 : 1;
        c.put(m.dx + (rand() - 0.5) * 0.1, m.dz + side * (m.radius + 0.12 + rand() * 0.05), rand() * 6, (b) =>
          b.rock(0.02 + rand() * 0.025, 0.014 + rand() * 0.02, 0.02 + rand() * 0.02, { seed: i, tint: [0.7, 0.62, 0.6] }),
        );
      }
      // A rope-and-plank way down.
      c.put(-0.1, 0.2, 0.9, (b) => {
        prop.post(b, 0.03);
        b.at(0.02, 0, 0, 0, (d) => prop.post(d, 0.03));
      });
      c.smoke(0.1, 0, -0.2, 1.6);
      c.smoke(-0.2, 0.02, -0.3, 1.4);
    },
  },

  island_ruin: {
    pad: { radius: 0.2, min: 0.09, soft: 1.0 },
    clear: 0.3,
    build(c) {
      const { rand } = c;
      c.blot(0, 0, 0.2, "#77735a", 0.7, 1.2);
      c.put(0, 0, 0.6, (b) => {
        b.drum(0.06, 0.1, "ruin", { sides: 10, heights: [0.1, 0.12, 0.085, 0.04, 0.02, 0.05, 0.09, 0.11, 0.07, 0.03], shade: [0.6, 1] });
        b.drum(0.045, 0.006, "dark", { sides: 10, lid: "dark" });
        ring(5, 0.11, (x, z, a, i) => b.at(x, 0, z, a, (d) => prop.pillar(d, i % 2 ? 0.035 : 0.06)), 0.4);
        b.at(0.062, 0, 0, 0, (d) => d.quad([0, 0, 0.01], [0, 0, -0.01], [0, 0.03, -0.01], [0, 0.03, 0.01], "dark"));
      });
      for (let i = 0; i < 4; i++) c.dead((rand() - 0.5) * 0.3, (rand() - 0.5) * 0.3, 0.5 + rand() * 0.3);
      c.mist(0, 0.1, 0, 0.9);
      c.mist(0.15, 0.08, 0.1, 0.7);
      c.mist(-0.16, 0.08, -0.08, 0.7);
    },
  },

  ruin: {
    pad: { radius: 0.22 },
    clear: 0.28,
    build(c) {
      const { rand } = c;
      c.blot(0, 0, 0.2, "#807c66", 0.6, 1.2);
      c.put(-0.05, -0.04, 0, (b) => {
        b.at(0, 0, 0, 0, (d) => d.box(0.16, 0.05, 0.016, "ruin", { top: "ruin" }));
        b.at(-0.06, 0, 0, 0, (d) => d.box(0.04, 0.1, 0.016, "ruin"));
        b.at(-0.073, 0, 0.06, Math.PI / 2, (d) => d.box(0.12, 0.035, 0.016, "ruin", { top: "ruin" }));
        // An arch still standing.
        for (const x of [0.03, 0.075]) b.at(x, 0, 0.09, 0, (d) => d.box(0.012, 0.07, 0.014, "ruin"));
        b.at(0.0525, 0.07, 0.09, 0, (d) => d.box(0.06, 0.012, 0.014, "ruin"));
      });
      ring(5, 0.14, (x, z, a, i) => c.put(x + 0.03, z + 0.02, a, (b) => prop.pillar(b, 0.02 + (i % 3) * 0.02)), 1);
      for (let i = 0; i < 7; i++) c.put((rand() - 0.5) * 0.34, (rand() - 0.5) * 0.34, rand() * 6, (b) => b.rock(0.012 + rand() * 0.012, 0.008, 0.012, { tile: "ruin", seed: i }));
      for (let i = 0; i < 4; i++) c.shrub((rand() - 0.5) * 0.4, (rand() - 0.5) * 0.4, 0.35 + rand() * 0.25);
    },
  },

  watchtower: {
    pad: { radius: 0.14 },
    clear: 0.18,
    build(c) {
      c.blot(0, 0, 0.1, "#8d8262", 0.6);
      c.put(0, 0, 0.3, (b) => {
        b.drum(0.034, 0.11, "stone", { r1: 0.03, sides: 8 });
        b.drum(0.04, 0.03, "wood", { sides: 8, y: 0.105, tint: [0.85, 0.75, 0.62] });
        b.cone(0.043, 0.05, "thatch", { sides: 8, y: 0.135 });
        b.at(0.034, 0, 0, 0, (d) => d.quad([0, 0, 0.007], [0, 0, -0.007], [0, 0.024, -0.007], [0, 0.024, 0.007], "door"));
      });
      c.put(0.07, 0.04, 0.4, (b) => prop.woodpile(b));
    },
  },

  statue: {
    pad: { radius: 0.1 },
    clear: 0.14,
    build(c) {
      c.blot(0, 0, 0.08, "#8a8672", 0.6);
      c.put(0, 0, 0.5, (b) => {
        b.box(0.045, 0.012, 0.045, "ruin", { top: "ruin" });
        b.box(0.03, 0.04, 0.03, "ruin", { y: 0.012, top: "ruin" });
        b.drum(0.012, 0.06, "ruin", { r1: 0.008, sides: 7, y: 0.052 });
        b.at(0, 0.112, 0, 0, (d) => d.rock(0.008, 0.009, 0.008, { tile: "ruin", seed: 2, flat: 0 }));
        b.at(0.014, 0.06, 0, 0, (d) => d.box(0.003, 0.085, 0.003, "ruin"));
        b.at(-0.012, 0.085, 0, 0, (d) => d.box(0.02, 0.005, 0.005, "ruin"));
      });
    },
  },

  hut: {
    pad: { radius: 0.14, min: 0.07 },
    clear: 0.18,
    build(c) {
      c.blot(0, 0, 0.12, "#6e6848", 0.6);
      c.put(0, 0, 0.7, (b) => {
        for (const [x, z] of [[-0.03, -0.022], [0.03, -0.022], [-0.03, 0.022], [0.03, 0.022]]) b.at(x, 0, z, 0, (d) => d.box(0.004, 0.028, 0.004, "wood"));
        b.at(0, 0.026, 0, 0, (d) => d.house({ w: 0.075, d: 0.058, wall: 0.035, rise: 0.05, walls: "logs", roof: "thatch", windows: 1, chimney: true, roofTint: [0.8, 0.82, 0.7] }));
        b.at(0, 0, 0.045, 0, (d) => d.box(0.012, 0.004, 0.04, "wood", { y: 0.012 }));
      });
      c.put(0.07, 0.07, 0, (b) => b.drum(0.01, 0.012, "dark", { sides: 8, lid: "dark" }));
      c.fire(0.07, 0.07, 0.004, 0.7);
      c.smoke(0.02, 0, 0.1);
      c.dead(-0.1, 0.06, 0.6);
    },
  },

  stone_circle: {
    pad: { radius: 0.24 },
    clear: 0.3,
    build(c) {
      const { rand } = c;
      c.blot(0, 0, 0.22, "#8a9058", 0.4, 1.2);
      ring(9, 0.18, (x, z, a, i) => {
        c.put(x, z, -a, (b) => {
          if (i === 4) b.tilt(1.2, 0, (d) => d.rock(0.014, 0.05, 0.009, { tile: "ruin", seed: i, flat: 0 }));
          else b.rock(0.014 + rand() * 0.006, 0.045 + rand() * 0.025, 0.009, { tile: "ruin", seed: i, flat: 0 });
        });
      }, 0.2);
      c.put(0, 0, 0.4, (b) => b.box(0.05, 0.014, 0.028, "ruin", { top: "ruin" }));
    },
  },

  great_tree: {
    pad: { radius: 0.14 },
    clear: 0.3,
    build(c) {
      const { rand } = c;
      c.blot(0, 0, 0.2, "#6a5340", 0.5, 1.2);
      c.tree(0, 0, 1.7, { light: 0xc8503a, dark: 0x5a1c1c, girth: 1.5 });
      c.tree(0.05, 0.03, 1.2, { light: 0xd0603e, dark: 0x5a1c1c });
      c.tree(-0.05, -0.02, 1.3, { light: 0xb8442f, dark: 0x4a1616 });
      for (let i = 0; i < 5; i++) c.put((rand() - 0.5) * 0.14, (rand() - 0.5) * 0.14, rand() * 6, (b) => b.rock(0.02, 0.012, 0.012, { tile: "wood", seed: i, tint: [0.6, 0.5, 0.45] }));
    },
  },

  camp: {
    pad: { radius: 0.2 },
    clear: 0.24,
    build(c) {
      const { rand } = c;
      c.blot(0, 0, 0.18, "#8f8262", 0.65, 1.2);
      ring(4, 0.1, (x, z, a) => c.put(x, z, -a + Math.PI / 2 + Math.PI, (b) => prop.tent(b, 0.85 + rand() * 0.25, [0.95, 0.9, 0.8])), 0.5);
      c.fire(0, 0);
      c.smoke(0, 0, 0.02, 0.6);
      c.put(0.15, 0.08, 0, (b) => prop.flag(b, 0.09));
      c.put(-0.14, 0.1, 0.3, (b) => prop.crate(b));
      c.put(-0.12, 0.12, 0.3, (b) => prop.barrel(b));
      for (let i = 0; i < 5; i++) c.put(-0.18 + i * 0.03, -0.17, 0.1 * i, (b) => b.box(0.02, 0.03, 0.006, "wood", { tint: [0.8, 0.7, 0.6] }));
    },
  },

  bridge: {
    clear: 0.16,
    build(c) {
      // A stone bridge along the nearest road, arched over the water.
      const len = 0.86;
      const half = 0.042;
      const n = 10;
      c.b.at(c.f.x, 0, c.f.z, -c.f.road, (b) => {
        const y = (u) => 0.062 + 0.034 * (1 - (2 * u - 1) ** 2);
        for (let i = 0; i < n; i++) {
          const u0 = i / n;
          const u1 = (i + 1) / n;
          const x0 = (u0 - 0.5) * len;
          const x1 = (u1 - 0.5) * len;
          b.quad([x0, y(u0), half], [x1, y(u1), half], [x1, y(u1), -half], [x0, y(u0), -half], "earth", { tint: [1, 0.95, 0.85] });
          for (const s of [1, -1]) {
            const a = [x0, y(u0) - 0.03, s * half];
            const e = [x1, y(u1) - 0.03, s * half];
            const top0 = [x0, y(u0) + 0.014, s * half];
            const top1 = [x1, y(u1) + 0.014, s * half];
            if (s > 0) b.quad(a, e, top1, top0, "stone", { shade: [0.75, 1] });
            else b.quad(e, a, top0, top1, "stone", { shade: [0.75, 1] });
          }
        }
        for (const x of [-0.15, 0.15]) b.at(x, -0.14, 0, 0, (d) => d.box(0.05, 0.215, half * 2.15, "stone", { shade: [0.5, 0.9], lid: false }));
      });
    },
  },
};

export const MODEL_NAMES = Object.keys(MODELS);

// Work out where each feature stands, before the land is shaped, so the land can make
// room for it.
export function planLandmarks(grid, features, places) {
  return features.map((raw, index) => {
    const model = MODELS[raw.model];
    if (!model) throw new Error(`Map feature ${index} names no known model: "${raw.model}"`);
    const place = raw.place ? places.get(raw.place) : null;
    let hex = raw.hex ?? null;
    let x;
    let z;
    if (raw.at) [x, z] = grid.fromPercent(raw.at[0], raw.at[1]);
    else {
      if (!hex && place) {
        const [px, pz] = grid.fromPercent(place.x, place.y);
        hex = grid.id(...grid.at(px, pz));
      }
      if (!hex) throw new Error(`Map feature ${index} ("${raw.model}") has no hex, place or spot`);
      [x, z] = grid.centre(...grid.parse(hex));
    }
    const seed = Math.round(x * 131 + z * 977) + index;
    const rand = rng(seed);
    const rot = raw.turn !== undefined ? (raw.turn * Math.PI) / 180 : (rand() - 0.5) * 0.9;
    const cos = Math.cos(rot);
    const sin = Math.sin(rot);
    const world = (dx, dz) => [x + dx * cos + dz * sin, z - dx * sin + dz * cos];
    const pads = (model.pads ? model.pads(rand) : []).map((p) => ({ ...p, world: world(p.dx, p.dz) }));
    return {
      model: raw.model,
      place: raw.place ?? null,
      name: place?.name ?? raw.name ?? null,
      hex,
      x,
      z,
      rot,
      seed,
      world,
      pad: model.pad ?? null,
      pads,
      clear: model.clear ?? 0.3,
      top: 0.3,
    };
  });
}

// Smoke, fire and mist: soft squares that face the camera, rise and fade.
function particles(list, additive) {
  const n = list.length;
  const centre = new Float32Array(n * 3);
  const data = new Float32Array(n * 4); // seed, kind, size, rise
  list.forEach((p, i) => {
    centre.set([p.x, p.y, p.z], i * 3);
    data.set([p.seed, p.kind, p.size, p.rise], i * 4);
  });
  const g = new THREE.InstancedBufferGeometry();
  g.setAttribute("position", new THREE.Float32BufferAttribute([-0.5, -0.5, 0, 0.5, -0.5, 0, 0.5, 0.5, 0, -0.5, 0.5, 0], 3));
  g.setIndex([0, 1, 2, 0, 2, 3]);
  g.setAttribute("aCentre", new THREE.InstancedBufferAttribute(centre, 3));
  g.setAttribute("aData", new THREE.InstancedBufferAttribute(data, 4));
  g.instanceCount = n;
  const material = new THREE.ShaderMaterial({
    transparent: true,
    depthWrite: false,
    blending: additive ? THREE.AdditiveBlending : THREE.NormalBlending,
    uniforms: { uTime: { value: 0 }, uGlow: { value: 0 }, uTint: { value: new THREE.Color(1, 1, 1) } },
    vertexShader: `
      attribute vec3 aCentre;
      attribute vec4 aData;
      uniform float uTime;
      varying float vKind;
      varying float vAlpha;
      varying vec2 vAt;
      void main() {
        float kind = aData.y;
        float rate = kind < 0.5 ? 0.09 : kind < 2.5 ? 0.9 : 0.05;
        float t = fract(uTime * rate + aData.x);
        vec3 p = aCentre;
        float size = aData.z;
        vAlpha = 1.0;
        if (kind < 0.5) { // smoke
          p.y += t * aData.w;
          p.x += (sin(aData.x * 40.0 + t * 3.0) * 0.02 + 0.06) * t * aData.w * 4.0;
          size *= 0.4 + t * 1.6;
          vAlpha = (1.0 - t) * smoothstep(0.0, 0.12, t) * 0.55;
        } else if (kind < 2.5) { // fire, flame
          p.y += t * aData.w;
          p.x += sin(aData.x * 30.0 + t * 9.0) * 0.004;
          size *= 1.0 - t * 0.7;
          vAlpha = (1.0 - t) * 0.55;
        } else if (kind < 3.5) { // a glow from below
          vAlpha = 0.5 + 0.2 * sin(uTime * 1.3 + aData.x * 20.0);
        } else { // a patch of mist that hangs
          p.x += sin(uTime * 0.11 + aData.x * 9.0) * 0.08;
          p.z += cos(uTime * 0.09 + aData.x * 7.0) * 0.06;
          vAlpha = 0.36 + 0.1 * sin(uTime * 0.3 + aData.x * 11.0);
        }
        vKind = kind;
        vAt = position.xy * 2.0;
        vec4 mv = modelViewMatrix * vec4(p, 1.0);
        mv.xy += position.xy * size;
        gl_Position = projectionMatrix * mv;
      }`,
    fragmentShader: `
      uniform float uGlow;
      uniform vec3 uTint;
      varying float vKind;
      varying float vAlpha;
      varying vec2 vAt;
      void main() {
        float soft = smoothstep(1.0, 0.0, length(vAt));
        vec3 col = vec3(0.9, 0.9, 0.88) * uTint;
        float a = soft * soft * vAlpha;
        if (vKind > 0.5 && vKind < 1.5) col = mix(vec3(1.0, 0.3, 0.05), vec3(1.0, 0.8, 0.35), soft) * (0.8 + uGlow * 0.7);
        else if (vKind > 1.5 && vKind < 2.5) col = mix(vec3(0.45, 0.1, 0.95), vec3(0.9, 0.6, 1.0), soft) * (0.85 + uGlow * 0.7);
        else if (vKind > 2.5 && vKind < 3.5) col = vec3(1.0, 0.2, 0.04) * (0.6 + uGlow * 0.6);
        gl_FragColor = vec4(col, a);
        #include <tonemapping_fragment>
        #include <colorspace_fragment>
      }`,
  });
  const mesh = new THREE.Mesh(g, material);
  mesh.renderOrder = additive ? 8 : 7;
  mesh.frustumCulled = false;
  return mesh;
}

export function buildLandmarks(terrain, features, { low }) {
  const builder = new Builder(terrain.seed + 5);
  const foliage = [];
  const fx = { soft: [], bright: [] };
  const decal = terrain.decal.ctx;
  const treeCache = new Map();
  const treeGeo = (key, make) => {
    if (!treeCache.has(key)) treeCache.set(key, make());
    return treeCache.get(key);
  };
  const addFoliage = (geo, x, z, s, rot) => {
    const g = geo.clone();
    g.applyMatrix4(new THREE.Matrix4().compose(new THREE.Vector3(x, terrain.heightAt(x, z) - 0.003, z), new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(0, 1, 0), rot), new THREE.Vector3(s, s, s)));
    foliage.push(g);
  };

  for (const f of features) {
    const model = MODELS[f.model];
    const rand = rng(f.seed + 1);
    let top = 0;
    const c = {
      f,
      b: builder,
      rand,
      terrain,
      // Draw at a spot given from the feature's middle; the piece stands on the land there.
      put(dx, dz, rot, fn, scale = 1) {
        const [x, z] = f.world(dx, dz);
        const mark = builder.pos.length;
        const y0 = terrain.heightAt(x, z);
        builder.at(x, y0, z, f.rot + rot, fn, scale * SCALE);
        for (let i = mark + 1; i < builder.pos.length; i += 3) top = Math.max(top, builder.pos[i] - y0);
      },
      // Painted ground: a worn patch, a path, a field.
      blot(dx, dz, r, colour, alpha = 0.7, ragged = 1) {
        const [x, z] = f.world(dx, dz);
        const n = Math.round(18 * ragged);
        decal.fillStyle = colour;
        for (let i = 0; i < n; i++) {
          const a = rand() * TAU;
          const d = rand() * r * 0.55;
          decal.globalAlpha = alpha * (0.25 + rand() * 0.2);
          decal.beginPath();
          decal.ellipse(x + Math.cos(a) * d, z + Math.sin(a) * d, r * (0.45 + rand() * 0.3), r * (0.35 + rand() * 0.3), rand() * 3, 0, TAU);
          decal.fill();
        }
        decal.globalAlpha = 1;
      },
      path(points, width, colour, alpha = 0.85) {
        decal.strokeStyle = colour;
        decal.globalAlpha = alpha;
        decal.lineWidth = width;
        decal.lineCap = decal.lineJoin = "round";
        decal.beginPath();
        points.forEach(([dx, dz], i) => {
          const [x, z] = f.world(dx, dz);
          if (i) decal.lineTo(x, z);
          else decal.moveTo(x, z);
        });
        decal.stroke();
        decal.globalAlpha = 1;
      },
      // A field: a hedge painted on the ground, and a sheet of crop rows just above it.
      field(dx, dz, w, d, turn, tint, across) {
        const [x, z] = f.world(dx, dz);
        decal.save();
        decal.translate(x, z);
        decal.rotate(-(f.rot + turn));
        decal.fillStyle = "rgba(70,84,40,0.9)";
        decal.fillRect(-w / 2 - 0.014, -d / 2 - 0.014, w + 0.028, d + 0.028);
        decal.restore();
        const cells = 4;
        builder.at(x, 0, z, f.rot + turn, (b) => {
          for (let i = 0; i < cells; i++) {
            for (let k = 0; k < 2; k++) {
              const x0 = -w / 2 + (w * i) / cells;
              const x1 = x0 + w / cells;
              const z0 = -d / 2 + (d * k) / 2;
              const z1 = z0 + d / 2;
              const y = (px, pz) => {
                const cos = Math.cos(f.rot + turn);
                const sin = Math.sin(f.rot + turn);
                return terrain.heightAt(x + px * cos + pz * sin, z - px * sin + pz * cos) + 0.004;
              };
              const corners = [[x0, y(x0, z1), z1], [x1, y(x1, z1), z1], [x1, y(x1, z0), z0], [x0, y(x0, z0), z0]];
              const shade = 0.92 + rand() * 0.16;
              const t = [tint[0] * shade, tint[1] * shade, tint[2] * shade];
              if (across) b.quad(corners[0], corners[1], corners[2], corners[3], "crop", { tint: t });
              else b.quad(corners[1], corners[2], corners[3], corners[0], "crop", { tint: t });
            }
          }
        });
      },
      tree(dx, dz, scale, { light = 0x86a548, dark = 0x2c4520, fruit = null, girth = 1 } = {}) {
        const [x, z] = f.world(dx, dz);
        const geo = treeGeo(`leaf${light}${dark}`, () => leafTree(21, 2, new THREE.Color(light), new THREE.Color(dark)));
        const s = TREE_HEIGHT * scale;
        addFoliage(geo, x, z, s, rand() * TAU);
        top = Math.max(top, s);
        if (girth > 1) builder.at(x, terrain.heightAt(x, z), z, 0, (b) => b.drum(0.02 * girth, s * 0.45, "wood", { r1: 0.012 * girth, sides: 7, tint: [0.55, 0.42, 0.36] }));
        if (fruit) {
          const col = new THREE.Color(fruit);
          for (let i = 0; i < 14; i++) {
            const a = rand() * TAU;
            const up = 0.5 + rand() * 0.4;
            const r = 0.33 * s * Math.sin(up * 2.2);
            builder.at(x + Math.cos(a) * r, terrain.heightAt(x, z) + s * up, z + Math.sin(a) * r, 0, (b) => b.rock(0.006, 0.006, 0.006, { tile: "cloth", seed: i, detail: 0, flat: 0, tint: [col.r * 1.6, col.g * 1.6, col.b * 1.6] }));
          }
        }
      },
      shrub(dx, dz, scale) {
        const [x, z] = f.world(dx, dz);
        addFoliage(treeGeo("bush", () => bush(22, new THREE.Color(0x7f9a44), new THREE.Color(0x34491f))), x, z, TREE_HEIGHT * scale, rand() * TAU);
      },
      dead(dx, dz, scale) {
        const [x, z] = f.world(dx, dz);
        addFoliage(treeGeo("dead", () => deadTree(23)), x, z, TREE_HEIGHT * scale, rand() * TAU);
      },
      _fx(list, kind, dx, y, dz, size, rise, n) {
        const [x, z] = f.world(dx, dz);
        const y0 = terrain.heightAt(x, z) + y;
        for (let i = 0; i < n; i++) list.push({ x, y: y0, z, seed: rand(), kind, size, rise });
      },
      smoke(dx, dz, y, size = 1) {
        this._fx(fx.soft, 0, dx, y, dz, 0.05 * size, 0.16 * size, low ? 3 : 5);
      },
      mist(dx, y, dz, size = 1) {
        this._fx(fx.soft, 4, dx, y, dz, 0.5 * size, 0, 2);
      },
      fire(dx, dz, y = 0.004, size = 1) {
        this._fx(fx.bright, 1, dx, y, dz, 0.03 * size, 0.028 * size, 5);
      },
      flame(dx, y, dz, size = 1) {
        this._fx(fx.bright, 2, dx, y, dz, 0.035 * size, 0.035 * size, 6);
      },
      // A glow at a set height above the water line, whatever the ground does there.
      glowAt(dx, dz, height, size = 1) {
        const [x, z] = f.world(dx, dz);
        fx.bright.push({ x, y: height, z, seed: rand(), kind: 3, size: 0.16 * size, rise: 0 });
      },
    };
    if (f.model === "bridge") f.road = roadBearing(terrain, f.x, f.z);
    model.build(c);
    f.top = Math.min(MAX_TOP, Math.max(0.1, top));
  }

  const group = new THREE.Group();
  const material = kitMaterial();
  const mesh = new THREE.Mesh(builder.geometry(), material);
  mesh.castShadow = true;
  mesh.receiveShadow = true;
  group.add(mesh);
  if (foliage.length) {
    const leaves = new THREE.Mesh(merge(foliage), leafMaterial());
    leaves.castShadow = true;
    leaves.receiveShadow = true;
    group.add(leaves);
  }
  const soft = particles(fx.soft, false);
  const bright = particles(fx.bright, true);
  group.add(soft, bright);
  return {
    group,
    triangles: builder.pos.length / 9,
    setGlow(v) {
      material.emissiveIntensity = v * 3.2;
      bright.material.uniforms.uGlow.value = v;
    },
    setTint(colour) {
      soft.material.uniforms.uTint.value.copy(colour);
    },
    update(time) {
      soft.material.uniforms.uTime.value = time;
      bright.material.uniforms.uTime.value = time;
    },
  };
}

// The compass direction of the road nearest a point, as an angle for a bridge.
function roadBearing(terrain, x, z) {
  let best = Infinity;
  let angle = 0;
  for (const road of terrain.roads) {
    for (let i = 1; i < road.line.length; i++) {
      const [x0, z0] = road.line[i - 1];
      const [x1, z1] = road.line[i];
      const d = Math.hypot((x0 + x1) / 2 - x, (z0 + z1) / 2 - z);
      if (d < best) {
        best = d;
        angle = Math.atan2(z1 - z0, x1 - x0);
      }
    }
  }
  return angle;
}
