// Trees, bushes, reeds and rocks, scattered by the terrain and drawn as instances.

import * as THREE from "./three.module.js";
import { clamp, fbm, hash2, noise2, rng, smoothstep } from "./noise.js";

export const TREE_HEIGHT = 0.22; // a full-grown tree, in hex radii; landmarks are sized against it

const tmpColor = new THREE.Color();

export function merge(parts) {
  let count = 0;
  for (const p of parts) count += p.attributes.position.count;
  const position = new Float32Array(count * 3);
  const normal = new Float32Array(count * 3);
  const color = new Float32Array(count * 3);
  const uv = new Float32Array(count * 2);
  let at = 0;
  for (const p of parts) {
    const g = p.index ? p.toNonIndexed() : p;
    position.set(g.attributes.position.array, at * 3);
    normal.set(g.attributes.normal.array, at * 3);
    color.set(g.attributes.color.array, at * 3);
    if (g.attributes.uv) uv.set(g.attributes.uv.array, at * 2);
    at += g.attributes.position.count;
  }
  const out = new THREE.BufferGeometry();
  out.setAttribute("position", new THREE.BufferAttribute(position, 3));
  out.setAttribute("normal", new THREE.BufferAttribute(normal, 3));
  out.setAttribute("color", new THREE.BufferAttribute(color, 3));
  out.setAttribute("uv", new THREE.BufferAttribute(uv, 2));
  return out;
}

function paint(geometry, fn) {
  const pos = geometry.attributes.position;
  const nor = geometry.attributes.normal;
  const color = new Float32Array(pos.count * 3);
  for (let i = 0; i < pos.count; i++) {
    fn(tmpColor, pos.getX(i), pos.getY(i), pos.getZ(i), nor.getX(i), nor.getY(i), nor.getZ(i));
    color.set([tmpColor.r, tmpColor.g, tmpColor.b], i * 3);
  }
  geometry.setAttribute("color", new THREE.BufferAttribute(color, 3));
  return geometry;
}

// A soft lump of leaves: a noisy ball whose normals lean outward from the crown's
// middle, so the whole crown shades as one round mass.
function blob(cx, cy, cz, r, squash, detail, seed, crown, light, dark) {
  const g = new THREE.IcosahedronGeometry(1, detail);
  const pos = g.attributes.position;
  const nor = g.attributes.normal;
  const v = new THREE.Vector3();
  const n = new THREE.Vector3();
  for (let i = 0; i < pos.count; i++) {
    v.fromBufferAttribute(pos, i).normalize();
    const bump = 0.8 + 0.4 * noise2(v.x * 2.3 + seed, v.y * 2.3 + v.z * 1.7, seed);
    n.copy(v);
    v.multiplyScalar(r * bump);
    v.y *= squash;
    v.add(new THREE.Vector3(cx, cy, cz));
    pos.setXYZ(i, v.x, v.y, v.z);
    const out = new THREE.Vector3(v.x - crown.x, (v.y - crown.y) * 0.8, v.z - crown.z).normalize();
    n.lerp(out, 0.55).normalize();
    nor.setXYZ(i, n.x, n.y, n.z);
  }
  return paint(g, (c, x, y, z, nx, ny) => {
    const up = clamp((y - crown.y) / crown.r * 0.5 + 0.5);
    const shade = smoothstep(0.05, 0.95, up * 0.75 + ny * 0.35 + 0.08);
    c.copy(dark).lerp(light, shade);
  });
}

function trunk(height, radius, colour, sides = 5) {
  const g = new THREE.CylinderGeometry(radius * 0.6, radius, height, sides, 1, true).toNonIndexed();
  g.translate(0, height / 2, 0);
  return paint(g, (c, x, y) => c.copy(colour).multiplyScalar(0.7 + 0.3 * (y / height)));
}

export function leafTree(seed, detail, light, dark) {
  const rand = rng(seed);
  const fine = detail > 1;
  if (fine) detail = 1;
  const parts = [trunk(0.5, 0.045, new THREE.Color(0x4a3a2a))];
  const crown = { x: 0, y: 0.66, z: 0, r: 0.36 };
  parts.push(blob(0, 0.68, 0, 0.3, 0.95, detail, seed, crown, light, dark));
  const lumps = detail > 0 ? 5 : 3;
  if (!fine) detail = 0;
  for (let i = 0; i < lumps; i++) {
    const a = (i / lumps) * Math.PI * 2 + rand() * 0.8;
    const d = 0.17 + rand() * 0.07;
    parts.push(blob(Math.cos(a) * d, 0.52 + rand() * 0.2, Math.sin(a) * d, 0.17 + rand() * 0.06, 0.85, detail, seed + i * 7 + 1, crown, light, dark));
  }
  return merge(parts);
}

// A fir: drooping tiers of boughs with ragged tips, shaded as one soft cone.
function pine(seed, sides, light, dark) {
  const rand = rng(seed);
  const parts = [trunk(0.3, 0.03, new THREE.Color(0x3d3026))];
  const tiers = sides > 7 ? 6 : 4;
  for (let t = 0; t < tiers; t++) {
    const k = t / (tiers - 1);
    const y0 = 0.14 + k * 0.6;
    const r = 0.3 * (1 - k * 0.78);
    const h = 0.3 - k * 0.1;
    const g = new THREE.ConeGeometry(r, h, sides * 2, 1, true);
    const pos = g.attributes.position;
    const twist = rand() * 6.283;
    for (let i = 0; i < pos.count; i++) {
      const y = pos.getY(i);
      if (y > 0) continue;
      // Every other rim point is a bough tip that reaches out and hangs down.
      const a = Math.atan2(pos.getZ(i), pos.getX(i)) + twist;
      const tip = Math.round((a / 6.283) * sides * 2) % 2 === 0;
      const reach = tip ? 1.12 + rand() * 0.14 : 0.74 + rand() * 0.08;
      pos.setXYZ(i, pos.getX(i) * reach, y - (tip ? 0.05 + rand() * 0.03 : -0.02), pos.getZ(i) * reach);
    }
    g.computeVertexNormals();
    const flat = g.toNonIndexed();
    flat.translate(0, y0 + h / 2, 0);
    paint(flat, (c, x, y, z) => {
      const out = Math.hypot(x, z) / (r * 1.15);
      c.copy(dark).lerp(light, clamp(0.05 + out * out * 0.75 + k * 0.25));
    });
    parts.push(flat);
  }
  return merge(parts);
}

export function deadTree(seed) {
  const rand = rng(seed);
  const bark = new THREE.Color(0x5a5146);
  const parts = [trunk(0.75, 0.04, bark)];
  for (let i = 0; i < 4; i++) {
    const g = new THREE.CylinderGeometry(0.006, 0.018, 0.32, 4, 1, true).toNonIndexed();
    g.translate(0, 0.16, 0);
    g.rotateZ(0.6 + rand() * 0.6);
    g.rotateY(rand() * 6.3);
    g.translate(0, 0.35 + rand() * 0.3, 0);
    parts.push(paint(g, (c) => c.copy(bark)));
  }
  return merge(parts);
}

export function bush(seed, light, dark) {
  const crown = { x: 0, y: 0.2, z: 0, r: 0.4 };
  return merge([
    blob(0, 0.2, 0, 0.36, 0.7, 0, seed, crown, light, dark),
    blob(0.25, 0.14, 0.1, 0.24, 0.7, 0, seed + 3, crown, light, dark),
  ]);
}

function reeds(seed) {
  const rand = rng(seed);
  const parts = [];
  const straw = new THREE.Color(0xb8a25a);
  const olive = new THREE.Color(0x6f7a3a);
  for (let i = 0; i < 11; i++) {
    const h = 0.55 + rand() * 0.45;
    const g = new THREE.ConeGeometry(0.03, h, 3, 1, true).toNonIndexed();
    g.translate(0, h / 2, 0);
    g.rotateZ((rand() - 0.5) * 0.35);
    g.rotateX((rand() - 0.5) * 0.35);
    g.translate((rand() - 0.5) * 0.55, 0, (rand() - 0.5) * 0.55);
    const tint = rand();
    parts.push(paint(g, (c, x, y) => c.copy(olive).lerp(straw, clamp(y / h + tint * 0.4 - 0.2))));
  }
  return merge(parts);
}

// A tussock of grass blades, and a few flowers on stems: ground cover near the camera.
function tuft(seed) {
  const rand = rng(seed);
  const pos = [];
  const col = [];
  const base = new THREE.Color(0x5d7a30);
  const tip = new THREE.Color(0xb4c866);
  for (let i = 0; i < 9; i++) {
    const a = rand() * 6.283;
    const r = rand() * 0.5;
    const x = Math.cos(a) * r;
    const z = Math.sin(a) * r;
    const h = 0.5 + rand() * 0.5;
    const w = 0.13;
    const lean = 0.35;
    const ta = rand() * 6.283;
    pos.push(x - Math.cos(ta) * w, 0, z - Math.sin(ta) * w, x + Math.cos(ta) * w, 0, z + Math.sin(ta) * w, x + Math.cos(a) * lean * h, h, z + Math.sin(a) * lean * h);
    col.push(base.r, base.g, base.b, base.r, base.g, base.b, tip.r, tip.g, tip.b);
  }
  return flat(pos, col);
}

function flowers(seed) {
  const rand = rng(seed);
  const pos = [];
  const col = [];
  for (let i = 0; i < 4; i++) {
    const x = (rand() - 0.5) * 0.9;
    const z = (rand() - 0.5) * 0.9;
    const h = 0.5 + rand() * 0.4;
    const s = 0.13;
    pos.push(x - 0.03, 0, z, x + 0.03, 0, z, x, h, z);
    col.push(0.2, 0.3, 0.12, 0.2, 0.3, 0.12, 0.3, 0.4, 0.16);
    pos.push(x - s, h, z, x + s, h, z, x, h + s * 0.6, z - s, x - s, h, z, x, h + s * 0.6, z + s, x + s, h, z);
    for (let k = 0; k < 6; k++) col.push(1, 1, 1);
  }
  return flat(pos, col);
}

function flat(pos, col) {
  // Each blade twice, once per facing, so both sides are lit from above.
  for (let i = 0, n0 = pos.length; i < n0; i += 9) {
    pos.push(pos[i + 3], pos[i + 4], pos[i + 5], pos[i], pos[i + 1], pos[i + 2], pos[i + 6], pos[i + 7], pos[i + 8]);
    col.push(col[i + 3], col[i + 4], col[i + 5], col[i], col[i + 1], col[i + 2], col[i + 6], col[i + 7], col[i + 8]);
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3));
  g.setAttribute("color", new THREE.Float32BufferAttribute(col, 3));
  const n = new Float32Array(pos.length);
  for (let i = 1; i < n.length; i += 3) n[i] = 1; // lit like the ground it grows from
  g.setAttribute("normal", new THREE.BufferAttribute(n, 3));
  g.setAttribute("uv", new THREE.BufferAttribute(new Float32Array((pos.length / 3) * 2), 2));
  return g;
}

function rock(seed) {
  const g = new THREE.IcosahedronGeometry(1, 1);
  const pos = g.attributes.position;
  const v = new THREE.Vector3();
  for (let i = 0; i < pos.count; i++) {
    v.fromBufferAttribute(pos, i).normalize();
    const bump = 0.7 + 0.6 * noise2(v.x * 1.7 + seed, v.y * 1.7 + v.z * 2.1, seed);
    pos.setXYZ(i, v.x * bump, Math.max(-0.15, v.y * bump * 0.7), v.z * bump * 0.85);
  }
  g.computeVertexNormals();
  const a = new THREE.Color(0x8f897e);
  const b = new THREE.Color(0x5f5a53);
  return paint(g, (c, x, y, z, nx, ny) => c.copy(b).lerp(a, clamp(0.3 + ny * 0.7)));
}

// A bumpy, mottled texture that makes the smooth leaf balls read as foliage.
let leafSheet = null;
export function leafMaterial() {
  if (!leafSheet) leafSheet = leafTextures();
  return new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 0.95, map: leafSheet.map, normalMap: leafSheet.normalMap, normalScale: new THREE.Vector2(0.8, 0.8) });
}

function leafTextures() {
  const size = 128;
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = size;
  const ctx = canvas.getContext("2d");
  ctx.fillStyle = "#808080";
  ctx.fillRect(0, 0, size, size);
  const rand = rng(5);
  for (let i = 0; i < 420; i++) {
    const x = rand() * size;
    const y = rand() * size;
    const r = 3 + rand() * 6;
    const v = Math.round(80 + rand() * 130);
    for (const [ox, oy] of [[0, 0], [size, 0], [-size, 0], [0, size], [0, -size]]) {
      const grad = ctx.createRadialGradient(x + ox, y + oy, 0, x + ox, y + oy, r);
      grad.addColorStop(0, `rgba(${v},${v},${v},0.9)`);
      grad.addColorStop(1, `rgba(${v},${v},${v},0)`);
      ctx.fillStyle = grad;
      ctx.beginPath();
      ctx.arc(x + ox, y + oy, r, 0, 7);
      ctx.fill();
    }
  }
  const src = ctx.getImageData(0, 0, size, size).data;
  const hAt = (x, y) => src[(((y + size) % size) * size + ((x + size) % size)) * 4] / 255;
  const normal = ctx.createImageData(size, size);
  const colour = ctx.createImageData(size, size);
  for (let y = 0; y < size; y++) {
    for (let x = 0; x < size; x++) {
      const k = (y * size + x) * 4;
      const dx = (hAt(x + 1, y) - hAt(x - 1, y)) * 2.2;
      const dy = (hAt(x, y + 1) - hAt(x, y - 1)) * 2.2;
      const l = Math.hypot(dx, dy, 1);
      normal.data.set([(-dx / l) * 127 + 128, (-dy / l) * 127 + 128, (1 / l) * 127 + 128, 255], k);
      const v = 150 + hAt(x, y) * 105;
      colour.data.set([v, v, v, 255], k);
    }
  }
  const make = (img, srgbSpace) => {
    const c = document.createElement("canvas");
    c.width = c.height = size;
    c.getContext("2d").putImageData(img, 0, 0);
    const t = new THREE.CanvasTexture(c);
    t.wrapS = t.wrapT = THREE.RepeatWrapping;
    t.repeat.set(3, 3);
    if (srgbSpace) t.colorSpace = THREE.SRGBColorSpace;
    return t;
  };
  return { map: make(colour, true), normalMap: make(normal, false) };
}

export function scatterFlora(terrain, features, { low }) {
  const { grid } = terrain;
  const seed = terrain.seed;
  const C = (hex) => new THREE.Color(hex);
  const leaf = (sd, a, b) => ({ close: leafTree(sd, 2, C(a), C(b)), geo: leafTree(sd, 1, C(a), C(b)), far: leafTree(sd, 0, C(a), C(b)) });
  const fir = (sd, a, b) => ({ geo: pine(sd, 8, C(a), C(b)), far: pine(sd, 5, C(a), C(b)), leafy: true });
  const kinds = {
    leafA: { ...leaf(1, 0x8fb04a, 0x243c1c), h: TREE_HEIGHT, leafy: true },
    leafB: { ...leaf(2, 0x6f9440, 0x1f3620), h: TREE_HEIGHT * 1.08, leafy: true },
    leafC: { ...leaf(3, 0xa3a84c, 0x35401e), h: TREE_HEIGHT * 0.9, leafy: true },
    pineA: { ...fir(4, 0x55754a, 0x16261c), h: TREE_HEIGHT * 1.2 },
    pineB: { ...fir(5, 0x486642, 0x14221a), h: TREE_HEIGHT * 1.05 },
    dead: { geo: deadTree(6), h: TREE_HEIGHT * 0.8 },
    bush: { geo: bush(7, C(0x7f9a44), C(0x2c4220)), h: TREE_HEIGHT * 0.42, leafy: true },
    reeds: { geo: reeds(8), h: TREE_HEIGHT * 0.42, noShadow: true },
    rock: { geo: rock(9), h: 0.07 },
    tuft: { geo: tuft(10), h: 0.034, noShadow: true, cover: true },
    flowers: { geo: flowers(11), h: 0.028, noShadow: true, cover: true },
  };
  const lists = Object.fromEntries(Object.keys(kinds).map((k) => [k, []]));
  const clear = features.filter((f) => f.clear > 0);
  const blocked = (x, z) => clear.some((f) => (f.x - x) ** 2 + (f.z - z) ** 2 < f.clear * f.clear);
  const w = {};
  const cell = 0.18;
  const nx = Math.floor(grid.width / cell);
  const nz = Math.floor(grid.height / cell);
  for (let j = 0; j < nz; j++) {
    for (let i = 0; i < nx; i++) {
      const r1 = hash2(i, j, seed + 100);
      const r2 = hash2(i, j, seed + 101);
      const r3 = hash2(i, j, seed + 102);
      const r4 = hash2(i, j, seed + 103);
      const x = (i + 0.15 + r1 * 0.7) * cell;
      const z = (j + 0.15 + r2 * 0.7) * cell;
      const h = terrain.heightAt(x, z);
      const river = terrain.riverAt(x, z);
      const road = terrain.roadAt(x, z);
      const slope = terrain.slopeAt(x, z);
      const put = (kind, scale, tint = 1) => lists[kind].push({ x, y: h, z, s: scale, rot: r4 * 6.283, tint, lean: r3 });
      terrain.weightsAt(x, z, w);
      if (w.s > 0.35) {
        // Marsh: reeds at the water's edge, a few dead trees and bushes on the islands.
        if (blocked(x, z)) continue;
        if (h > -0.05 && h < 0.05 && r3 < 0.8) put("reeds", 0.8 + r4 * 0.6);
        else if (h > 0.05 && r3 < 0.1) put(r4 < 0.45 ? "dead" : "bush", 0.7 + r4 * 0.5);
        else if (h > 0.03 && r3 > 0.86) put("reeds", 0.6 + r4 * 0.4);
        continue;
      }
      if (h < 0.035) {
        if (h > -0.03 && w.w > 0.05 && r3 < 0.3 && !blocked(x, z)) put("reeds", 0.7 + r4 * 0.5);
        continue;
      }
      if (river > 0.5 || road > 0.3 || blocked(x, z)) continue;
      const mount = w.m + w.M;
      if (mount > 0.4 || slope > 1.0) {
        if (r3 < 0.1 && slope < 1.6 && h < 1.5) put("rock", 0.6 + r4 * 1.4);
        else if (h < 1.1 && slope < 0.9 && r3 > 0.9) put(r4 < 0.5 ? "pineA" : "pineB", 0.6 + r4 * 0.3);
        continue;
      }
      const wood = terrain.forestAt(x, z);
      const edge = smoothstep(0.18, 0.5, wood);
      const clump = fbm(x * 0.8, z * 0.8, 2, seed + 55);
      let chance = edge * 0.97;
      if (wood < 0.18) chance = w.c > 0.4 ? 0.012 : clump > 0.62 ? 0.3 : 0.022 + w.h * 0.03;
      if (r3 > chance) {
        if (w.h > 0.4 && r3 > 0.985) put("rock", 0.6 + r4);
        else if (wood < 0.18 && r3 > 0.972) put("bush", 0.5 + r4 * 0.5);
        continue;
      }
      const dark = w.i + w.F * 0.45;
      const size = 0.72 + r4 * 0.5 + edge * 0.1;
      if (r1 < dark) put(r2 < 0.5 ? "pineA" : "pineB", size, 0.85 + r3 * 0.3);
      else put(r2 < 0.4 ? "leafA" : r2 < 0.75 ? "leafB" : "leafC", size * (wood < 0.18 ? 0.9 : 1), 0.85 + r3 * 0.3);
    }
  }

  // Ground cover on open land: grass tussocks and wildflowers. Not on phones.
  if (!low) {
    const step = 0.06;
    const petals = [[1, 1, 1], [1, 0.85, 0.3], [0.75, 0.55, 1], [1, 0.5, 0.45]];
    for (let j = 0; j < Math.floor(grid.height / step); j++) {
      for (let i = 0; i < Math.floor(grid.width / step); i++) {
        const r3 = hash2(i, j, seed + 202);
        if (r3 > 0.7) continue;
        const x = (i + hash2(i, j, seed + 200)) * step;
        const z = (j + hash2(i, j, seed + 201)) * step;
        const kind = terrain.kindAt(x, z);
        if ("wmMc".includes(kind)) continue;
        const h = terrain.heightAt(x, z);
        if (h < 0.045 || h > 0.8 || terrain.forestAt(x, z) > 0.4 || terrain.roadAt(x, z) > 0.2 || blocked(x, z)) continue;
        const patch = fbm(x * 0.6, z * 0.6, 3, seed + 31);
        const flower = r3 < 0.05 && patch < 0.55;
        const dry = smoothstep(0.35, 0.75, patch);
        const p = petals[Math.floor(hash2(i, j, seed + 203) * 4)];
        lists[flower ? "flowers" : "tuft"].push({
          x, y: h, z, s: 0.7 + r3 * 0.9, rot: r3 * 40, lean: 0.5,
          rgb: flower ? p : [0.85 + dry * 0.5, 0.95 + dry * 0.15, 0.8 - dry * 0.2],
        });
      }
    }
  }

  const group = new THREE.Group();
  const leafy = leafMaterial();
  const plain = new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 0.95 });
  const thin = new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 1, side: THREE.DoubleSide });
  const dummy = new THREE.Object3D();
  // Split the map into tiles, so tiles out of view are not drawn.
  const tiles = low ? [5, 3] : [6, 4];
  let count = 0;
  for (const [name, list] of Object.entries(lists)) {
    const kind = kinds[name];
    const buckets = new Map();
    for (const item of list) {
      const key = Math.min(tiles[0] - 1, Math.floor((item.x / grid.width) * tiles[0])) + "," + Math.min(tiles[1] - 1, Math.floor((item.z / grid.height) * tiles[1]));
      if (!buckets.has(key)) buckets.set(key, []);
      buckets.get(key).push(item);
    }
    for (const items of buckets.values()) {
      const material = name === "reeds" ? thin : kind.leafy ? leafy : plain;
      const mesh = new THREE.InstancedMesh(kind.geo, material, items.length);
      items.forEach((it, k) => {
        dummy.position.set(it.x, it.y - 0.004, it.z);
        dummy.rotation.set((it.lean - 0.5) * 0.12, it.rot, 0);
        const s = kind.h * it.s;
        dummy.scale.set(s * (0.92 + it.lean * 0.2), s, s * (0.92 + it.lean * 0.2));
        dummy.updateMatrix();
        mesh.setMatrixAt(k, dummy.matrix);
        const t = it.tint;
        if (it.rgb) mesh.setColorAt(k, tmpColor.setRGB(...it.rgb));
        else mesh.setColorAt(k, tmpColor.setRGB(t * (0.94 + it.lean * 0.12), t, t * (0.9 + it.lean * 0.1)));
      });
      mesh.castShadow = !kind.noShadow;
      mesh.receiveShadow = true;
      mesh.computeBoundingSphere();
      mesh.userData = { close: kind.close ?? kind.geo, near: kind.geo, far: kind.far ?? kind.geo, shadow: !kind.noShadow, cover: !!kind.cover };
      group.add(mesh);
      if (!kind.cover) count += items.length;
    }
  }
  // Far tiles draw simpler trees without shadows; near tiles get the full ones. `ease`
  // shrinks those distances when the device is struggling.
  let ease = 1;
  const update = (eye) => {
    for (const mesh of group.children) {
      const b = mesh.boundingSphere;
      const gap = eye.distanceTo(b.center) - b.radius;
      const u = mesh.userData;
      if (u.cover) {
        mesh.visible = gap < 6 * ease;
        continue;
      }
      const geo = low || gap > 12 * ease ? u.far : gap < 4.5 * ease ? u.close : u.near;
      if (mesh.geometry !== geo) mesh.geometry = geo;
      mesh.castShadow = u.shadow && gap < (low ? 9 : 18) * ease;
    }
  };
  const setEase = (v) => (ease = v);
  return { group, count, update, setEase };
}
