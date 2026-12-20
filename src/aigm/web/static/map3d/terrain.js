// The land: one continuous height field shaped by the hex terrain letters, with
// rivers and roads cut in, and a painted overlay ("decal") for roads, banks and fields.

import * as THREE from "./three.module.js";
import { clamp, fbm, hash2, lerp, noise2, ridged, rng, smoothstep } from "./noise.js";

// What each terrain letter of a map file means. `base` is the height of the ground in
// hex radii (water lies at 0), `amp` how rough it is.
export const TERRAIN = {
  w: { name: "Lake", base: -0.34, amp: 0.03, shape: "flat" },
  s: { name: "Marsh", base: 0.04, amp: 0.075, shape: "marsh" },
  p: { name: "Plains", base: 0.13, amp: 0.06, shape: "flat" },
  c: { name: "Farmland", base: 0.13, amp: 0.02, shape: "flat" },
  f: { name: "Woods", base: 0.16, amp: 0.08, shape: "flat", trees: "leaf", density: 0.75 },
  F: { name: "Deep forest", base: 0.2, amp: 0.13, shape: "flat", trees: "mixed", density: 1 },
  i: { name: "Dark forest", base: 0.22, amp: 0.16, shape: "flat", trees: "pine", density: 1 },
  h: { name: "Hills", base: 0.34, amp: 0.6, shape: "hill" },
  m: { name: "Mountains", base: 0.8, amp: 1.25, shape: "ridge" },
  M: { name: "High peaks", base: 1.25, amp: 2.0, shape: "ridge" },
};
const LETTERS = Object.keys(TERRAIN);

const srgb = (hex) => new THREE.Color(hex);
const PALETTE = {
  grass: srgb(0x76923f),
  grassDry: srgb(0xa3a258),
  grassLush: srgb(0x5d8436),
  forest: srgb(0x475a2c),
  forestDark: srgb(0x36452a),
  marsh: srgb(0x6a7541),
  mud: srgb(0x5a5238),
  crop: srgb(0x93a04c),
  rock: srgb(0x8b857b),
  rockDark: srgb(0x625d57),
  scree: srgb(0x9a917f),
  snow: srgb(0xf1f4f7),
  bed: srgb(0x6f6a4c),
  sand: srgb(0xb7a67a),
};

function polyline(grid, pts, step = 0.12) {
  const curve = new THREE.CatmullRomCurve3(
    pts.map(([px, py]) => {
      const [x, z] = grid.fromPercent(px, py);
      return new THREE.Vector3(x, 0, z);
    }),
    false,
    "centripetal",
  );
  const n = Math.max(2, Math.ceil(curve.getLength() / step));
  return curve.getSpacedPoints(n).map((p) => [p.x, p.z]);
}

// A canvas the size of the map, drawn in world units.
function mapCanvas(grid, pxPerUnit) {
  const canvas = document.createElement("canvas");
  canvas.width = Math.round(grid.width * pxPerUnit);
  canvas.height = Math.round(grid.height * pxPerUnit);
  const ctx = canvas.getContext("2d", { willReadFrequently: false });
  ctx.scale(canvas.width / grid.width, canvas.height / grid.height);
  return { canvas, ctx };
}

function stroke(ctx, line, width, style) {
  ctx.strokeStyle = style;
  ctx.lineWidth = width;
  ctx.lineJoin = "round";
  ctx.lineCap = "round";
  ctx.beginPath();
  line.forEach(([x, z], i) => (i ? ctx.lineTo(x, z) : ctx.moveTo(x, z)));
  ctx.stroke();
}

export class Terrain {
  constructor(grid, data, { step = 0.1, decalPx = 64 } = {}) {
    this.grid = grid;
    this.data = data;
    this.seed = data.seed ?? 1;
    this.step = step;
    this.nx = Math.ceil(grid.width / step) + 1;
    this.nz = Math.ceil(grid.height / step) + 1;
    this.rivers = (data.rivers ?? []).map((r) => ({ width: r.width ?? 1, line: polyline(grid, r.points) }));
    this.roads = (data.roads ?? []).map((r) => ({ line: polyline(grid, r.points) }));
    this.pads = [];
    this.dry = []; // places where the water plane must not show (a chasm)
    this.green = []; // raised ground that stays grass however steep (a burial mound)
    this.decal = mapCanvas(grid, decalPx);
    this._paths();
  }

  letter(col, row) {
    const c = clamp(col, 0, this.grid.cols - 1);
    const r = clamp(row, 0, this.grid.rows - 1);
    const ch = this.data.terrain[r][c];
    return TERRAIN[ch] ? ch : "p";
  }

  // Rivers and roads drawn small, then read back, so heights can follow them.
  _paths() {
    const px = 20;
    const { canvas, ctx } = mapCanvas(this.grid, px);
    ctx.globalCompositeOperation = "lighter";
    for (const river of this.rivers) {
      const w = 0.3 * river.width;
      for (let i = 0; i < 10; i++) stroke(ctx, river.line, w * (5.2 - i * 0.5), "rgba(255,0,0,0.1)");
    }
    for (const road of this.roads) {
      for (let i = 0; i < 4; i++) stroke(ctx, road.line, 0.34 - i * 0.07, "rgba(0,255,0,0.3)");
    }
    const img = ctx.getImageData(0, 0, canvas.width, canvas.height);
    this._path = { data: img.data, w: canvas.width, h: canvas.height, px };
  }

  _pathAt(x, z, channel) {
    const p = this._path;
    const fx = clamp((x / this.grid.width) * p.w - 0.5, 0, p.w - 1.001);
    const fz = clamp((z / this.grid.height) * p.h - 0.5, 0, p.h - 1.001);
    const x0 = Math.floor(fx);
    const z0 = Math.floor(fz);
    const tx = fx - x0;
    const tz = fz - z0;
    const at = (xx, zz) => p.data[(zz * p.w + xx) * 4 + channel] / 255;
    return lerp(lerp(at(x0, z0), at(x0 + 1, z0), tx), lerp(at(x0, z0 + 1), at(x0 + 1, z0 + 1), tx), tz);
  }

  riverAt(x, z) {
    return this._pathAt(x, z, 0);
  }

  roadAt(x, z) {
    return this._pathAt(x, z, 1);
  }

  // How much of each terrain letter a point is, blended across warped hex borders.
  weightsAt(x, z, out = {}) {
    const s = this.seed;
    const wx = x + (fbm(x * 0.55, z * 0.55, 3, s + 3) - 0.5) * 1.25;
    const wz = z + (fbm(x * 0.55 + 40, z * 0.55, 3, s + 4) - 0.5) * 1.25;
    for (const l of LETTERS) out[l] = 0;
    const [col, row] = this.grid.at(wx, wz);
    let total = 0;
    const add = (c, r) => {
      const [cx, cz] = this.grid.centre(c, r);
      const k = Math.max(0, 1 - Math.hypot(cx - wx, cz - wz) / 1.5);
      if (!k) return;
      const w = k * k;
      out[this.letter(c, r)] += w;
      total += w;
    };
    add(col, row);
    for (const [c, r] of this.grid.neighbours(col, row)) add(c, r);
    for (const l of LETTERS) out[l] /= total;
    return out;
  }

  // Flat ground for a landmark. `lift` raises a knoll, `sink` cuts a hole.
  addPad(x, z, radius, { lift = 0, min = 0.1, dry = false, soft = 0.6, grass = false } = {}) {
    this.pads.push({ x, z, radius, lift, min, soft });
    if (grass) this.green.push({ x, z, radius: radius * (1 + soft) });
    if (dry) this.dry.push({ x, z, radius: radius * (1 + soft) * 1.15 });
  }

  _raw(x, z, w) {
    const s = this.seed;
    let h = 0;
    const flat = (fbm(x * 0.9, z * 0.9, 4, s) - 0.5) * 2;
    const hill = fbm(x * 0.5, z * 0.5, 4, s + 5) * 1.5 - 0.35;
    const ridge = ridged(x * 0.36, z * 0.36, 5, s + 9) * 1.25 - 0.08;
    const pools = (fbm(x * 3.4, z * 3.4, 3, s + 21) - 0.5) * 2;
    for (const l of LETTERS) {
      if (!w[l]) continue;
      const t = TERRAIN[l];
      const shape = t.shape === "hill" ? hill : t.shape === "ridge" ? ridge : t.shape === "marsh" ? pools : flat;
      h += w[l] * (t.base + t.amp * shape);
    }
    // Mountains rise steeply from their foot instead of ramping across a whole hex.
    const mount = w.m + w.M;
    if (mount > 0) h += (smoothstep(0.25, 0.75, mount) - mount) * 0.5;
    return h;
  }

  build() {
    const { nx, nz, step, grid } = this;
    const height = new Float32Array(nx * nz);
    const forest = new Float32Array(nx * nz); // tree density, for the colour and the scatter
    const kinds = new Uint8Array(nx * nz); // strongest letter
    const weights = new Array(nx * nz);
    const w = {};
    for (let j = 0; j < nz; j++) {
      for (let i = 0; i < nx; i++) {
        const x = Math.min(i * step, grid.width);
        const z = Math.min(j * step, grid.height);
        this.weightsAt(x, z, w);
        let h = this._raw(x, z, w);
        const river = this.riverAt(x, z);
        if (river > 0) {
          h = lerp(h, Math.min(h, 0.035), smoothstep(0.0, 0.5, river));
          h = lerp(h, -0.09, smoothstep(0.45, 0.95, river));
        }
        const road = this.roadAt(x, z);
        if (road > 0.2 && h > 0.02) h = lerp(h, Math.max(0.07, h * 0.9), 0.35);
        const k = j * nx + i;
        height[k] = h;
        forest[k] = w.f * TERRAIN.f.density + w.F + w.i;
        let best = "p";
        for (const l of LETTERS) if (w[l] > w[best]) best = l;
        kinds[k] = LETTERS.indexOf(best);
        weights[k] = [w.s, w.c, w.i, w.m + w.M, w.h, w.w, w.F];
      }
    }
    this.height = height;
    for (const pad of this.pads) this._applyPad(pad);
    this.forest = forest;
    this.kinds = kinds;
    this._weights = weights;
    this._mesh();
    this._paint();
    return this;
  }

  _applyPad({ x, z, radius, lift, min, soft }) {
    const { nx, nz, step, height } = this;
    const base = Math.max(min, this.heightAt(x, z)) + lift;
    const reach = radius * (1 + soft);
    const i0 = Math.max(0, Math.floor((x - reach) / step));
    const i1 = Math.min(nx - 1, Math.ceil((x + reach) / step));
    const j0 = Math.max(0, Math.floor((z - reach) / step));
    const j1 = Math.min(nz - 1, Math.ceil((z + reach) / step));
    for (let j = j0; j <= j1; j++) {
      for (let i = i0; i <= i1; i++) {
        const d = Math.hypot(i * step - x, j * step - z);
        const t = 1 - smoothstep(radius, reach, d);
        if (t > 0) height[j * nx + i] = lerp(height[j * nx + i], base, t);
      }
    }
  }

  _sample(field, x, z) {
    const { nx, nz, step } = this;
    const fx = clamp(x / step, 0, nx - 1.001);
    const fz = clamp(z / step, 0, nz - 1.001);
    const i = Math.floor(fx);
    const j = Math.floor(fz);
    const tx = fx - i;
    const tz = fz - j;
    const k = j * nx + i;
    return lerp(lerp(field[k], field[k + 1], tx), lerp(field[k + nx], field[k + nx + 1], tx), tz);
  }

  heightAt(x, z) {
    return this._sample(this.height, x, z);
  }

  forestAt(x, z) {
    return this._sample(this.forest, x, z);
  }

  slopeAt(x, z) {
    const e = this.step;
    const dx = this.heightAt(x + e, z) - this.heightAt(x - e, z);
    const dz = this.heightAt(x, z + e) - this.heightAt(x, z - e);
    return Math.hypot(dx, dz) / (2 * e);
  }

  kindAt(x, z) {
    const i = clamp(Math.round(x / this.step), 0, this.nx - 1);
    const j = clamp(Math.round(z / this.step), 0, this.nz - 1);
    return LETTERS[this.kinds[j * this.nx + i]];
  }

  _mesh() {
    const { nx, nz, step, grid, height } = this;
    const n = nx * nz;
    const position = new Float32Array(n * 3);
    const color = new Float32Array(n * 3);
    const uv = new Float32Array(n * 2);
    const rock = new Float32Array(n);
    const c = new THREE.Color();
    const P = PALETTE;
    const s = this.seed;
    for (let j = 0; j < nz; j++) {
      for (let i = 0; i < nx; i++) {
        const k = j * nx + i;
        const x = Math.min(i * step, grid.width);
        const z = Math.min(j * step, grid.height);
        const h = height[k];
        position.set([x, h, z], k * 3);
        uv.set([x / grid.width, z / grid.height], k * 2);
        const [marsh, crop, iron, mount, hills, , deep] = this._weights[k];
        const slope = this.slopeAt(x, z);
        const patch = fbm(x * 0.6, z * 0.6, 3, s + 31);
        const fine = fbm(x * 2.1, z * 2.1, 2, s + 32);
        c.copy(P.grass).lerp(P.grassDry, smoothstep(0.35, 0.75, patch) * 0.75);
        c.lerp(P.grassLush, smoothstep(0.55, 0.3, patch) * 0.6);
        c.lerp(P.grassDry, hills * 0.35);
        c.lerp(P.crop, crop * 0.7);
        const wood = clamp(this.forest[k]);
        c.lerp(P.forest, smoothstep(0.15, 0.6, wood) * 0.85);
        c.lerp(P.forestDark, (iron + deep * 0.5) * 0.7);
        c.lerp(P.marsh, marsh * 0.8);
        if (marsh > 0.2) c.lerp(P.mud, smoothstep(0.09, 0.0, h) * marsh);
        // Rock where it is steep, scree and snow up high.
        let r = smoothstep(0.55, 0.95, slope + mount * 0.3 + (fine - 0.5) * 0.25);
        r *= smoothstep(0.12, 0.32, h);
        r = Math.max(r, smoothstep(0.6, 1.25, h + (fine - 0.5) * 0.4) * 0.95);
                if (r > 0 && this.green.some((g) => Math.hypot(g.x - x, g.z - z) < g.radius)) r = 0;
        c.lerp(fine > 0.5 ? P.rock : P.scree, r * 0.5).lerp(P.rock, r * 0.5);
        if (r > 0) c.lerp(P.rockDark, r * smoothstep(0.8, 1.6, slope) * 0.6);
        const snow = smoothstep(1.55, 2.05, h + (patch - 0.5) * 0.7) * smoothstep(1.9, 0.9, slope);
        c.lerp(P.snow, snow);
        r *= 1 - snow;
        // Under water and on the shore.
        c.lerp(P.sand, smoothstep(0.07, 0.0, h) * (1 - marsh) * 0.8);
        c.lerp(P.bed, smoothstep(0.0, -0.12, h));
        // A chasm: dark rock that reddens with depth.
        for (const d of this.dry) {
          if (Math.hypot(d.x - x, d.z - z) > d.radius) continue;
          const deep = Math.max(smoothstep(0.1, -0.5, h), 1 - smoothstep(d.radius * 0.5, d.radius * 0.85, Math.hypot(d.x - x, d.z - z)));
          c.lerp(srgb(0x14100e), deep).lerp(srgb(0x6a1a08), smoothstep(-0.2, -0.55, h) * 0.8);
          r = Math.max(r, deep);
        }
        const shade = 0.9 + (fine - 0.5) * 0.3;
        color.set([c.r * shade, c.g * shade, c.b * shade], k * 3);
        rock[k] = clamp(r + snow * 0.5);
      }
    }
    const index = new Uint32Array((nx - 1) * (nz - 1) * 6);
    let q = 0;
    for (let j = 0; j < nz - 1; j++) {
      for (let i = 0; i < nx - 1; i++) {
        const a = j * nx + i;
        const b = a + 1;
        const d = a + nx;
        const e = d + 1;
        // Alternate the diagonal so slopes have no grain.
        if ((i + j) & 1) index.set([a, d, b, b, d, e], q);
        else index.set([a, d, e, a, e, b], q);
        q += 6;
      }
    }
    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute("position", new THREE.BufferAttribute(position, 3));
    geometry.setAttribute("color", new THREE.BufferAttribute(color, 3));
    geometry.setAttribute("uv", new THREE.BufferAttribute(uv, 2));
    geometry.setAttribute("aRock", new THREE.BufferAttribute(rock, 1));
    geometry.setIndex(new THREE.BufferAttribute(index, 1));
    geometry.computeVertexNormals();
    this.geometry = geometry;
  }

  // The painted overlay: river banks and roads. Landmarks paint their own ground later.
  _paint() {
    const { ctx } = this.decal;
    const rand = rng(this.seed + 77);
    for (const river of this.rivers) {
      const w = 0.3 * river.width;
      stroke(ctx, river.line, w * 3.3, "rgba(104,128,62,0.35)");
      stroke(ctx, river.line, w * 2.6, "rgba(150,142,98,0.4)");
      stroke(ctx, river.line, w * 2.1, "rgba(118,108,80,0.6)");
    }
    for (const road of this.roads) {
      stroke(ctx, road.line, 0.2, "rgba(120,112,70,0.3)");
      stroke(ctx, road.line, 0.13, "rgba(168,146,102,0.85)");
      stroke(ctx, road.line, 0.085, "rgba(186,165,120,0.9)");
      // Wheel ruts and worn patches.
      ctx.fillStyle = "rgba(110,92,64,0.3)";
      for (const [x, z] of road.line) {
        for (let i = 0; i < 3; i++) {
          ctx.beginPath();
          ctx.ellipse(x + (rand() - 0.5) * 0.09, z + (rand() - 0.5) * 0.09, 0.004 + rand() * 0.008, 0.003 + rand() * 0.004, rand() * 3, 0, 7);
          ctx.fill();
        }
      }
    }
  }

  // Height as a texture, for the water's depth and shore line.
  heightTexture() {
    const { nx, nz, height, step } = this;
    const data = new Uint8Array(nx * nz * 4);
    for (let k = 0; k < nx * nz; k++) {
      data[k * 4] = clamp((height[k] + 0.5) * 255, 0, 255);
      const x = (k % nx) * step;
      const z = Math.floor(k / nx) * step;
      let dry = 0;
      for (const d of this.dry) dry = Math.max(dry, 1 - smoothstep(d.radius * 0.8, d.radius, Math.hypot(d.x - x, d.z - z)));
      data[k * 4 + 1] = dry * 255;
      data[k * 4 + 3] = 255;
    }
    const tex = new THREE.DataTexture(data, nx, nz, THREE.RGBAFormat);
    tex.magFilter = THREE.LinearFilter;
    tex.minFilter = THREE.LinearFilter;
    tex.needsUpdate = true;
    return tex;
  }

  decalTexture(anisotropy = 4) {
    const tex = new THREE.CanvasTexture(this.decal.canvas);
    tex.flipY = false;
    tex.colorSpace = THREE.SRGBColorSpace;
    tex.anisotropy = anisotropy;
    tex.generateMipmaps = true;
    tex.minFilter = THREE.LinearMipmapLinearFilter;
    return tex;
  }
}

// A tiling texture of fine marks: grass blades in red, rock cracks in green, soft
// mottling in blue. The terrain shader multiplies its colours with it.
export function detailTexture(seed = 1, size = 512) {
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = size;
  const ctx = canvas.getContext("2d");
  const img = ctx.createImageData(size, size);
  const wrap = (x, y, f, sd) => {
    // Value noise that tiles: blend four shifted copies.
    const u = x / size;
    const v = y / size;
    const n = (a, b) => noise2(a * f, b * f, sd);
    return (
      n(x, y) * (1 - u) * (1 - v) + n(x - size, y) * u * (1 - v) + n(x, y - size) * (1 - u) * v + n(x - size, y - size) * u * v
    );
  };
  for (let y = 0; y < size; y++) {
    for (let x = 0; x < size; x++) {
      const k = (y * size + x) * 4;
      const soft = wrap(x, y, 1 / 48, seed) * 0.6 + wrap(x, y, 1 / 14, seed + 1) * 0.4;
      const grit = hash2(x, y, seed + 2);
      const strata = wrap(x, y * 3.2, 1 / 20, seed + 3) * 0.55 + wrap(x * 2, y * 2, 1 / 5, seed + 4) * 0.3 + grit * 0.15;
      img.data[k] = 128 + (wrap(x, y, 1 / 6, seed + 5) - 0.5) * 70 + (grit - 0.5) * 36;
      img.data[k + 1] = clamp(strata * 1.15, 0, 1) * 255;
      img.data[k + 2] = soft * 255;
      img.data[k + 3] = 255;
    }
  }
  ctx.putImageData(img, 0, 0);
  // Grass: clumps and blades, only in the red channel.
  const rand = rng(seed + 9);
  const wrapped = (x, y, fn) => {
    for (const [ox, oy] of [[0, 0], [size, 0], [-size, 0], [0, size], [0, -size]]) fn(x + ox, y + oy);
  };
  for (let i = 0; i < 2600; i++) {
    const light = rand() < 0.5;
    ctx.globalCompositeOperation = light ? "lighter" : "multiply";
    const r = 2 + rand() * 7;
    const amount = 0.25 + rand() * 0.45;
    wrapped(rand() * size, rand() * size, (x, y) => {
      const g = ctx.createRadialGradient(x, y, 0, x, y, r);
      if (light) {
        g.addColorStop(0, `rgba(${Math.round(110 * amount)},0,0,1)`);
        g.addColorStop(1, "rgba(0,0,0,1)");
      } else {
        g.addColorStop(0, `rgb(${Math.round(255 * (1 - amount))},255,255)`);
        g.addColorStop(1, "rgb(255,255,255)");
      }
      ctx.fillStyle = g;
      ctx.fillRect(x - r, y - r, r * 2, r * 2);
    });
  }
  ctx.lineCap = "round";
  for (let i = 0; i < 6000; i++) {
    const light = rand() < 0.6;
    ctx.globalCompositeOperation = light ? "lighter" : "multiply";
    const a = -Math.PI / 2 + (rand() - 0.5) * 1.3;
    const len = 2 + rand() * 5;
    ctx.strokeStyle = light ? `rgba(${Math.round(40 + rand() * 70)},0,0,0.8)` : `rgb(${Math.round(150 + rand() * 70)},255,255)`;
    ctx.lineWidth = 0.7 + rand() * 0.8;
    wrapped(rand() * size, rand() * size, (x, y) => {
      ctx.beginPath();
      ctx.moveTo(x, y);
      ctx.lineTo(x + Math.cos(a) * len, y + Math.sin(a) * len);
      ctx.stroke();
    });
  }
  const tex = new THREE.CanvasTexture(canvas);
  tex.wrapS = tex.wrapT = THREE.RepeatWrapping;
  tex.anisotropy = 4;
  return tex;
}

// The terrain's material: vertex colours, fine marks, the painted overlay, hex lines
// and a highlight for the chosen hex.
export function terrainMaterial(detail, decal) {
  const material = new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 0.94, metalness: 0 });
  const uniforms = {
    uDetail: { value: detail },
    uDecal: { value: decal },
    uGrid: { value: 0.0 },
    uPick: { value: new THREE.Vector3(0, 0, 0) }, // x, z, strength
    uHere: { value: new THREE.Vector3(0, 0, 0) },
  };
  material.userData.uniforms = uniforms;
  material.onBeforeCompile = (shader) => {
    Object.assign(shader.uniforms, uniforms);
    shader.vertexShader = shader.vertexShader
      .replace("#include <common>", "#include <common>\nattribute float aRock;\nvarying float vRock;\nvarying vec3 vWorld;\nvarying vec2 vMapUv2;")
      .replace("#include <begin_vertex>", "#include <begin_vertex>\nvRock = aRock;\nvWorld = position;\nvMapUv2 = uv;");
    shader.fragmentShader = shader.fragmentShader
      .replace(
        "#include <common>",
        `#include <common>
        uniform sampler2D uDetail;
        uniform sampler2D uDecal;
        uniform float uGrid;
        uniform vec3 uPick;
        uniform vec3 uHere;
        varying float vRock;
        varying vec3 vWorld;
        varying vec2 vMapUv2;
        // Distance from the nearest hex border, and that hex's centre.
        vec3 hexAt(vec2 p) {
          vec2 r = vec2(3.0, 1.7320508);
          vec2 h = r * 0.5;
          vec2 q = p - vec2(1.0, 0.8660254);
          vec2 a = mod(q, r) - h;
          vec2 b = mod(q - h, r) - h;
          vec2 g = dot(a, a) < dot(b, b) ? a : b;
          vec2 centre = p - g;
          g = abs(g);
          return vec3(0.8660254 - max(g.y, g.x * 0.8660254 + g.y * 0.5), centre);
        }`,
      )
      .replace(
        "#include <color_fragment>",
        `#include <color_fragment>
        {
          vec2 w = vWorld.xz;
          vec4 near = texture2D(uDetail, w * 3.1);
          vec4 far = texture2D(uDetail, w * 0.23 + 0.37);
          vec4 mid = texture2D(uDetail, w * 0.71 + 0.11);
          float grass = mix(0.5, 1.5, near.r) * mix(0.7, 1.3, mid.r) * mix(0.8, 1.2, far.b);
          diffuseColor.rgb = mix(diffuseColor.rgb, diffuseColor.rgb * vec3(1.16, 1.08, 0.72), smoothstep(0.55, 0.8, mid.b) * (1.0 - vRock) * 0.5);
          // Rock is textured from the side it faces, so cliffs do not smear.
          vec3 face = abs(normalize(cross(dFdx(vWorld), dFdy(vWorld))));
          face = pow(face, vec3(3.0));
          face /= face.x + face.y + face.z;
          float strata = texture2D(uDetail, vWorld.zy * vec2(1.3, 2.6)).g * face.x + texture2D(uDetail, vWorld.xy * vec2(1.3, 2.6)).g * face.z + near.g * face.y;
          float rock = mix(0.5, 1.4, strata) * mix(0.75, 1.2, far.g);
          diffuseColor.rgb *= mix(grass, rock, vRock);
          vec4 paint = texture2D(uDecal, vMapUv2);
          float worn = mix(0.85, 1.15, near.b);
          diffuseColor.rgb = mix(diffuseColor.rgb, paint.rgb * worn, paint.a * (1.0 - vRock * 0.5));
          vec3 hx = hexAt(w);
          float px = fwidth(hx.x) * 1.5;
          float line = (1.0 - smoothstep(0.012, 0.012 + px, hx.x)) * uGrid;
          diffuseColor.rgb = mix(diffuseColor.rgb, vec3(0.13, 0.11, 0.08), line * 0.5);
          float picked = step(distance(hx.yz, uPick.xy), 0.1) * uPick.z;
          float rim = 1.0 - smoothstep(0.03, 0.09, hx.x);
          diffuseColor.rgb = mix(diffuseColor.rgb, vec3(1.0, 0.93, 0.7), picked * (0.12 + rim * 0.6));
          float here = step(distance(hx.yz, uHere.xy), 0.1) * uHere.z;
          diffuseColor.rgb = mix(diffuseColor.rgb, vec3(0.75, 0.16, 0.1), here * rim * 0.85);
        }`,
      );
  };
  return material;
}
