// The building kit: one painted texture sheet (walls, roofs, doors, windows) and a
// builder that turns boxes, roofs and towers into one mesh.

import * as THREE from "./three.module.js";
import { noise2, rng } from "./noise.js";

const TILE = 256;
const SIDE = 4;
const NAMES = [
  "timber", "stone", "ruin", "tile",
  "thatch", "slate", "wood", "cloth",
  "window", "door", "marble", "dark",
  "banner", "logs", "crop", "earth",
];
export const TILE_SPAN = 0.3; // how much wall one tile covers, in hex radii

function rgb(r, g, b, a = 1) {
  return `rgba(${Math.round(r)},${Math.round(g)},${Math.round(b)},${a})`;
}

function speckle(ctx, rand, n, lo, hi, alpha) {
  for (let i = 0; i < n; i++) {
    const v = lo + rand() * (hi - lo);
    ctx.fillStyle = rgb(v, v, v, alpha);
    ctx.fillRect(rand() * TILE, rand() * TILE, 1 + rand() * 2, 1 + rand() * 2);
  }
}

function blocks(ctx, rand, { base, row, min, max, mortar, vary = 18, moss = 0, gaps = 0 }) {
  ctx.fillStyle = mortar;
  ctx.fillRect(0, 0, TILE, TILE);
  for (let y = 0, r = 0; y < TILE; y += row, r++) {
    let x = r % 2 ? -rand() * min : 0;
    while (x < TILE) {
      const w = min + rand() * (max - min);
      const d = (rand() - 0.5) * 2 * vary;
      if (rand() < gaps) ctx.fillStyle = rgb(30, 28, 26);
      else ctx.fillStyle = rgb(base[0] + d, base[1] + d, base[2] + d * 0.9);
      ctx.fillRect(x + 1, y + 1, w - 2, row - 2);
      ctx.fillStyle = "rgba(255,255,255,0.13)";
      ctx.fillRect(x + 1, y + 1, w - 2, 2);
      ctx.fillStyle = "rgba(0,0,0,0.16)";
      ctx.fillRect(x + 1, y + row - 3, w - 2, 2);
      x += w;
    }
  }
  for (let i = 0; i < moss; i++) {
    const x = rand() * TILE;
    const y = rand() * TILE;
    const r = 8 + rand() * 26;
    const g = ctx.createRadialGradient(x, y, 0, x, y, r);
    g.addColorStop(0, "rgba(74,96,48,0.75)");
    g.addColorStop(1, "rgba(74,96,48,0)");
    ctx.fillStyle = g;
    ctx.fillRect(x - r, y - r, r * 2, r * 2);
  }
  speckle(ctx, rand, 900, 40, 220, 0.08);
}

function grain(ctx, rand, base, { vertical = true, n = 900, len = 40, dark = 0.2 } = {}) {
  ctx.fillStyle = rgb(...base);
  ctx.fillRect(0, 0, TILE, TILE);
  for (let i = 0; i < n; i++) {
    const v = rand() < 0.5 ? 0 : 255;
    ctx.strokeStyle = rgb(v, v, v * 0.9, dark * (0.3 + rand() * 0.7));
    ctx.lineWidth = 0.6 + rand() * 1.2;
    const x = rand() * TILE;
    const y = rand() * TILE;
    const l = len * (0.3 + rand());
    ctx.beginPath();
    ctx.moveTo(x, y);
    if (vertical) ctx.lineTo(x + (rand() - 0.5) * 3, y + l);
    else ctx.lineTo(x + l, y + (rand() - 0.5) * 3);
    ctx.stroke();
  }
}

const PAINT = {
  timber(ctx, rand) {
    grain(ctx, rand, [214, 200, 168], { n: 240, len: 26, dark: 0.07 });
    ctx.strokeStyle = "#4a3524";
    ctx.lineCap = "butt";
    const beam = (x0, y0, x1, y1, w = 9) => {
      ctx.lineWidth = w;
      ctx.beginPath();
      ctx.moveTo(x0, y0);
      ctx.lineTo(x1, y1);
      ctx.stroke();
    };
    for (const y of [5, 128, 251]) beam(0, y, TILE, y);
    for (let x = 0; x <= TILE; x += 64) beam(x, 0, x, TILE);
    beam(64, 128, 128, 251, 7);
    beam(192, 5, 128, 128, 7);
    beam(0, 128, 64, 5, 7);
    speckle(ctx, rand, 700, 0, 90, 0.07);
  },
  // Rows of a crop, pale so a tint can make it wheat, greens or bare earth.
  crop(ctx, rand) {
    ctx.fillStyle = "#b9b4a4";
    ctx.fillRect(0, 0, TILE, TILE);
    for (let x = 0; x < TILE; x += 16) {
      const g = ctx.createLinearGradient(x, 0, x + 16, 0);
      g.addColorStop(0, "rgba(40,30,16,0.55)");
      g.addColorStop(0.3, "rgba(255,255,240,0.3)");
      g.addColorStop(0.75, "rgba(255,255,240,0.1)");
      g.addColorStop(1, "rgba(40,30,16,0.55)");
      ctx.fillStyle = g;
      ctx.fillRect(x, 0, 16, TILE);
      for (let i = 0; i < 46; i++) {
        const v = rand() < 0.5 ? 255 : 30;
        ctx.fillStyle = rgb(v, v, v * 0.8, 0.22);
        ctx.fillRect(x + 3 + rand() * 9, rand() * TILE, 2 + rand() * 3, 2 + rand() * 4);
      }
    }
  },
  stone(ctx, rand) {
    blocks(ctx, rand, { base: [146, 140, 128], row: 22, min: 26, max: 48, mortar: "#5d584f" });
  },
  ruin(ctx, rand) {
    blocks(ctx, rand, { base: [150, 146, 130], row: 24, min: 24, max: 50, mortar: "#5a574a", vary: 24, moss: 10, gaps: 0.03 });
  },
  marble(ctx, rand) {
    blocks(ctx, rand, { base: [176, 166, 184], row: 42, min: 50, max: 90, mortar: "#5b4a6a", vary: 10 });
    ctx.strokeStyle = "rgba(96,70,128,0.35)";
    for (let i = 0; i < 14; i++) {
      ctx.lineWidth = 0.8 + rand();
      ctx.beginPath();
      let x = rand() * TILE;
      let y = rand() * TILE;
      ctx.moveTo(x, y);
      for (let k = 0; k < 6; k++) ctx.lineTo((x += (rand() - 0.3) * 40), (y += (rand() - 0.5) * 30));
      ctx.stroke();
    }
  },
  tile(ctx, rand) {
    ctx.fillStyle = "#4c261a";
    ctx.fillRect(0, 0, TILE, TILE);
    const row = 16;
    for (let y = -row, r = 0; y < TILE; y += row, r++) {
      for (let x = r % 2 ? -7 : 0; x < TILE; x += 14) {
        const d = (rand() - 0.5) * 34;
        ctx.fillStyle = rgb(168 + d, 92 + d * 0.6, 60 + d * 0.4);
        ctx.beginPath();
        ctx.moveTo(x + 1, y);
        ctx.lineTo(x + 13, y);
        ctx.lineTo(x + 13, y + row - 4);
        ctx.quadraticCurveTo(x + 7, y + row + 3, x + 1, y + row - 4);
        ctx.fill();
        ctx.fillStyle = "rgba(255,220,190,0.16)";
        ctx.fillRect(x + 2, y + 1, 3, row - 6);
      }
      ctx.fillStyle = "rgba(0,0,0,0.25)";
      ctx.fillRect(0, y + row - 2, TILE, 2);
    }
  },
  slate(ctx, rand) {
    ctx.fillStyle = "#2c3238";
    ctx.fillRect(0, 0, TILE, TILE);
    const row = 15;
    for (let y = 0, r = 0; y < TILE; y += row, r++) {
      for (let x = r % 2 ? -9 : 0; x < TILE; x += 18) {
        const d = (rand() - 0.5) * 26;
        ctx.fillStyle = rgb(96 + d, 106 + d, 118 + d);
        ctx.fillRect(x + 1, y + 1, 16, row - 2);
        ctx.fillStyle = "rgba(255,255,255,0.1)";
        ctx.fillRect(x + 1, y + 1, 16, 2);
      }
    }
  },
  thatch(ctx, rand) {
    grain(ctx, rand, [176, 150, 88], { n: 2600, len: 34, dark: 0.3 });
    for (let y = 46; y < TILE; y += 52) {
      const g = ctx.createLinearGradient(0, y - 10, 0, y + 6);
      g.addColorStop(0, "rgba(60,44,20,0)");
      g.addColorStop(0.8, "rgba(60,44,20,0.5)");
      g.addColorStop(1, "rgba(60,44,20,0)");
      ctx.fillStyle = g;
      ctx.fillRect(0, y - 10, TILE, 16);
    }
  },
  wood(ctx, rand) {
    grain(ctx, rand, [112, 84, 56], { n: 900, len: 60, dark: 0.22 });
    for (let x = 0; x < TILE; x += 20) {
      ctx.fillStyle = `rgba(0,0,0,${0.05 + rand() * 0.16})`;
      ctx.fillRect(x, 0, 20, TILE);
      ctx.fillStyle = "rgba(20,12,6,0.6)";
      ctx.fillRect(x, 0, 2, TILE);
    }
  },
  logs(ctx, rand) {
    grain(ctx, rand, [120, 92, 62], { vertical: false, n: 800, len: 70, dark: 0.2 });
    for (let y = 0; y < TILE; y += 24) {
      const g = ctx.createLinearGradient(0, y, 0, y + 24);
      g.addColorStop(0, "rgba(255,235,200,0.2)");
      g.addColorStop(0.5, "rgba(0,0,0,0)");
      g.addColorStop(1, "rgba(0,0,0,0.6)");
      ctx.fillStyle = g;
      ctx.fillRect(0, y, TILE, 24);
    }
  },
  cloth(ctx, rand) {
    grain(ctx, rand, [226, 216, 194], { n: 200, len: 80, dark: 0.07 });
    for (let x = 0; x < TILE; x += 42) {
      const g = ctx.createLinearGradient(x, 0, x + 42, 0);
      g.addColorStop(0, "rgba(0,0,0,0.13)");
      g.addColorStop(0.5, "rgba(255,255,255,0.08)");
      g.addColorStop(1, "rgba(0,0,0,0.13)");
      ctx.fillStyle = g;
      ctx.fillRect(x, 0, 42, TILE);
    }
  },
  banner(ctx, rand) {
    grain(ctx, rand, [150, 38, 30], { n: 200, len: 80, dark: 0.1 });
    ctx.fillStyle = "#d8b04a";
    ctx.beginPath();
    ctx.moveTo(128, 60);
    ctx.lineTo(180, 128);
    ctx.lineTo(128, 196);
    ctx.lineTo(76, 128);
    ctx.fill();
    ctx.fillStyle = "#96261e";
    ctx.beginPath();
    ctx.arc(128, 128, 22, 0, 7);
    ctx.fill();
  },
  window(ctx) {
    ctx.fillStyle = "#3d2c1e";
    ctx.fillRect(0, 0, TILE, TILE);
    ctx.fillStyle = "#232a33";
    for (const [x, y] of [[26, 26], [136, 26], [26, 136], [136, 136]]) ctx.fillRect(x, y, 94, 94);
    ctx.fillStyle = "rgba(150,170,190,0.25)";
    for (const [x, y] of [[26, 26], [136, 26], [26, 136], [136, 136]]) ctx.fillRect(x, y, 94, 30);
  },
  door(ctx, rand) {
    ctx.fillStyle = "#2c2118";
    ctx.fillRect(0, 0, TILE, TILE);
    ctx.fillStyle = "#6a4a2c";
    ctx.beginPath();
    ctx.moveTo(22, TILE);
    ctx.lineTo(22, 110);
    ctx.quadraticCurveTo(128, -40, 234, 110);
    ctx.lineTo(234, TILE);
    ctx.fill();
    ctx.fillStyle = "rgba(20,12,6,0.55)";
    for (let x = 22; x < 234; x += 42) ctx.fillRect(x, 0, 4, TILE);
    ctx.fillStyle = "#26262a";
    ctx.fillRect(22, 120, 212, 12);
    ctx.fillRect(22, 206, 212, 12);
    speckle(ctx, rand, 300, 0, 80, 0.1);
  },
  dark(ctx) {
    const g = ctx.createLinearGradient(0, 0, 0, TILE);
    g.addColorStop(0, "#0b0908");
    g.addColorStop(1, "#1d1813");
    ctx.fillStyle = g;
    ctx.fillRect(0, 0, TILE, TILE);
  },
  // Bare ground and natural rock: mottled, cracked, no courses.
  earth(ctx, rand) {
    grain(ctx, rand, [128, 118, 100], { n: 500, len: 14, dark: 0.14 });
    for (let i = 0; i < 60; i++) {
      const x = rand() * TILE;
      const y = rand() * TILE;
      const r = 10 + rand() * 30;
      const v = rand() < 0.5 ? 255 : 0;
      const g = ctx.createRadialGradient(x, y, 0, x, y, r);
      g.addColorStop(0, rgb(v, v, v, 0.13));
      g.addColorStop(1, rgb(v, v, v, 0));
      ctx.fillStyle = g;
      ctx.fillRect(x - r, y - r, r * 2, r * 2);
    }
    ctx.strokeStyle = "rgba(30,24,18,0.45)";
    for (let i = 0; i < 22; i++) {
      ctx.lineWidth = 0.8 + rand() * 1.2;
      ctx.beginPath();
      let x = rand() * TILE;
      let y = rand() * TILE;
      ctx.moveTo(x, y);
      for (let k = 0; k < 5; k++) ctx.lineTo((x += (rand() - 0.5) * 36), (y += rand() * 26));
      ctx.stroke();
    }
    speckle(ctx, rand, 1400, 30, 230, 0.1);
  },
};

// What glows at night: window panes.
function paintGlow(ctx, name) {
  ctx.fillStyle = "#000";
  ctx.fillRect(0, 0, TILE, TILE);
  if (name !== "window") return;
  for (const [x, y] of [[26, 26], [136, 26], [26, 136], [136, 136]]) {
    const g = ctx.createRadialGradient(x + 47, y + 60, 4, x + 47, y + 47, 80);
    g.addColorStop(0, "#fff0b8");
    g.addColorStop(1, "#e08a2c");
    ctx.fillStyle = g;
    ctx.fillRect(x, y, 94, 94);
  }
}

let sheet = null;

export function kitTextures() {
  if (sheet) return sheet;
  const size = TILE * SIDE;
  const make = () => {
    const c = document.createElement("canvas");
    c.width = c.height = size;
    return c;
  };
  const colour = make();
  const glow = make();
  const cc = colour.getContext("2d", { willReadFrequently: true });
  const gc = glow.getContext("2d");
  NAMES.forEach((name, i) => {
    for (const [ctx, fn] of [[cc, (c) => PAINT[name](c, rng(i * 13 + 5))], [gc, (c) => paintGlow(c, name)]]) {
      ctx.save();
      ctx.translate((i % SIDE) * TILE, Math.floor(i / SIDE) * TILE);
      ctx.beginPath();
      ctx.rect(0, 0, TILE, TILE);
      ctx.clip();
      fn(ctx);
      ctx.restore();
    }
  });
  // A bump map from the brightness of the paint.
  const src = cc.getImageData(0, 0, size, size).data;
  const normal = make();
  const nc = normal.getContext("2d");
  const out = nc.createImageData(size, size);
  const lum = (x, y) => {
    const k = (Math.min(size - 1, Math.max(0, y)) * size + Math.min(size - 1, Math.max(0, x))) * 4;
    return (src[k] * 0.3 + src[k + 1] * 0.59 + src[k + 2] * 0.11) / 255;
  };
  for (let y = 0; y < size; y++) {
    for (let x = 0; x < size; x++) {
      const dx = (lum(x + 1, y) - lum(x - 1, y)) * 2.4;
      const dy = (lum(x, y + 1) - lum(x, y - 1)) * 2.4;
      const l = Math.hypot(dx, dy, 1);
      out.data.set([(-dx / l) * 127 + 128, (dy / l) * 127 + 128, (1 / l) * 127 + 128, 255], (y * size + x) * 4);
    }
  }
  nc.putImageData(out, 0, 0);
  const tex = (canvas, srgbSpace) => {
    const t = new THREE.CanvasTexture(canvas);
    t.flipY = false;
    t.anisotropy = 4;
    if (srgbSpace) t.colorSpace = THREE.SRGBColorSpace;
    return t;
  };
  sheet = { map: tex(colour, true), emissiveMap: tex(glow, true), normalMap: tex(normal, false) };
  return sheet;
}

export function kitMaterial() {
  const t = kitTextures();
  return new THREE.MeshStandardMaterial({
    map: t.map,
    normalMap: t.normalMap,
    normalScale: new THREE.Vector2(0.9, 0.9),
    emissiveMap: t.emissiveMap,
    emissive: new THREE.Color(0xffffff),
    emissiveIntensity: 0,
    vertexColors: true,
    roughness: 0.9,
    side: THREE.DoubleSide,
  });
}

const WHITE = [1, 1, 1];

// Collects textured shapes into one mesh. Shapes are drawn in the local frame set by
// `at`, with y up and the ground at 0.
export class Builder {
  constructor(seed = 1) {
    this.pos = [];
    this.nor = [];
    this.uv = [];
    this.col = [];
    this.rand = rng(seed);
    this.matrix = new THREE.Matrix4();
    this.stack = [];
    this._v = new THREE.Vector3();
    this._n = new THREE.Vector3();
    this._nm = new THREE.Matrix3();
  }

  // Run `fn` with the frame moved to (x, y, z), turned `rot` about the upright.
  at(x, y, z, rot, fn, scale = 1) {
    this.stack.push(this.matrix.clone());
    const m = new THREE.Matrix4().compose(
      new THREE.Vector3(x, y, z),
      new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(0, 1, 0), rot),
      new THREE.Vector3(scale, scale, scale),
    );
    this.matrix.multiply(m);
    fn(this);
    this.matrix = this.stack.pop();
  }

  tilt(rx, rz, fn) {
    this.stack.push(this.matrix.clone());
    this.matrix.multiply(new THREE.Matrix4().makeRotationFromEuler(new THREE.Euler(rx, 0, rz)));
    fn(this);
    this.matrix = this.stack.pop();
  }

  _rect(tile, w, h) {
    const i = NAMES.indexOf(tile);
    if (i < 0) throw new Error(`No kit tile "${tile}"`);
    const pad = 3 / TILE;
    const whole = tile === "window" || tile === "door" || tile === "banner";
    if (tile === "crop") h = TILE_SPAN;
    const fw = whole ? 1 - pad * 2 : Math.min(1 - pad * 2, w / TILE_SPAN);
    const fh = whole ? 1 - pad * 2 : Math.min(1 - pad * 2, h / TILE_SPAN);
    let ox = whole ? pad : pad + this.rand() * (1 - pad * 2 - fw);
    if (tile === "crop") ox = Math.floor(ox * 16) / 16 + pad; // keep whole rows
    // Wall tiles are painted from the top down, so keep the wall's foot on a course line.
    const oy = whole ? pad : pad + Math.floor(this.rand() * 4) * 0.125 * (1 - pad * 2 - fh);
    const u0 = ((i % SIDE) + ox) / SIDE;
    const v0 = (Math.floor(i / SIDE) + oy) / SIDE;
    return [u0, v0, u0 + fw / SIDE, v0 + fh / SIDE];
  }

  // A four-cornered face: bottom-left, bottom-right, top-right, top-left as seen from
  // outside. `shade` is [bottom, top] brightness, for a little grounding shadow.
  quad(a, b, c, d, tile, { tint = WHITE, shade = [1, 1], size = null } = {}) {
    const w = size ? size[0] : Math.hypot(b[0] - a[0], b[1] - a[1], b[2] - a[2]);
    const h = size ? size[1] : Math.hypot(d[0] - a[0], d[1] - a[1], d[2] - a[2]);
    const [u0, v0, u1, v1] = this._rect(tile, w, h);
    const uvs = [[u0, v1], [u1, v1], [u1, v0], [u0, v0]];
    this._face([a, b, c, d], uvs, [shade[0], shade[0], shade[1], shade[1]], tint, [0, 1, 2, 0, 2, 3]);
  }

  tri(a, b, c, tile, { tint = WHITE, shade = [1, 1] } = {}) {
    const w = Math.hypot(b[0] - a[0], b[1] - a[1], b[2] - a[2]);
    const [u0, v0, u1, v1] = this._rect(tile, w, w * 0.6);
    this._face([a, b, c], [[u0, v1], [u1, v1], [(u0 + u1) / 2, v0]], [shade[0], shade[0], shade[1]], tint, [0, 1, 2]);
  }

  _face(points, uvs, shades, tint, order) {
    const p = points.map((q) => new THREE.Vector3(q[0], q[1], q[2]).applyMatrix4(this.matrix));
    const n = new THREE.Vector3().subVectors(p[1], p[0]).cross(new THREE.Vector3().subVectors(p[2], p[0])).normalize();
    for (const i of order) {
      this.pos.push(p[i].x, p[i].y, p[i].z);
      this.nor.push(n.x, n.y, n.z);
      this.uv.push(uvs[i][0], uvs[i][1]);
      this.col.push(tint[0] * shades[i], tint[1] * shades[i], tint[2] * shades[i]);
    }
  }

  // A box standing on the ground, centred on the frame.
  box(w, h, d, tile, { tint = WHITE, top = tile, topTint = tint, shade = [0.72, 1], y = 0, lid = true } = {}) {
    const x = w / 2;
    const z = d / 2;
    const y1 = y + h;
    const o = { tint, shade };
    this.quad([-x, y, z], [x, y, z], [x, y1, z], [-x, y1, z], tile, o);
    this.quad([x, y, z], [x, y, -z], [x, y1, -z], [x, y1, z], tile, o);
    this.quad([x, y, -z], [-x, y, -z], [-x, y1, -z], [x, y1, -z], tile, o);
    this.quad([-x, y, -z], [-x, y, z], [-x, y1, z], [-x, y1, -z], tile, o);
    if (lid) this.quad([-x, y1, z], [x, y1, z], [x, y1, -z], [-x, y1, -z], top, { tint: topTint });
  }

  // A pitched roof with its ridge along x, standing on walls of size w by d at height y.
  gableRoof(w, d, y, rise, tile, { tint = WHITE, over = 0.012 } = {}) {
    const x = w / 2 + over;
    const z = d / 2 + over;
    const drop = (over * rise) / (d / 2);
    const slope = Math.hypot(z, rise + drop);
    const o = { tint, size: [x * 2, slope], shade: [0.82, 1.05] };
    this.quad([-x, y - drop, z], [x, y - drop, z], [x, y + rise, 0], [-x, y + rise, 0], tile, o);
    this.quad([x, y - drop, -z], [-x, y - drop, -z], [-x, y + rise, 0], [x, y + rise, 0], tile, o);
  }

  hipRoof(w, d, y, rise, tile, { tint = WHITE, over = 0.012, ridge = 0.4 } = {}) {
    const x = w / 2 + over;
    const z = d / 2 + over;
    const rx = (w / 2) * ridge;
    const o = { tint, shade: [0.82, 1.05] };
    this.quad([-x, y, z], [x, y, z], [rx, y + rise, 0], [-rx, y + rise, 0], tile, o);
    this.quad([x, y, -z], [-x, y, -z], [-rx, y + rise, 0], [rx, y + rise, 0], tile, o);
    this.tri([x, y, z], [x, y, -z], [rx, y + rise, 0], tile, o);
    this.tri([-x, y, -z], [-x, y, z], [-rx, y + rise, 0], tile, o);
  }

  // A round tower or drum. `r1` is the radius at the top.
  drum(r, h, tile, { r1 = r, sides = 10, tint = WHITE, y = 0, shade = [0.72, 1], lid = null, lidTint = tint, arc = [0, Math.PI * 2], heights = null } = {}) {
    const [a0, a1] = arc;
    for (let i = 0; i < sides; i++) {
      const ta = a0 + ((a1 - a0) * i) / sides;
      const tb = a0 + ((a1 - a0) * (i + 1)) / sides;
      const ha = heights ? heights[i] : h;
      const hb = heights ? heights[(i + 1) % heights.length] : h;
      const a = [Math.cos(ta) * r, y, -Math.sin(ta) * r];
      const b = [Math.cos(tb) * r, y, -Math.sin(tb) * r];
      const c = [Math.cos(tb) * r1, y + hb, -Math.sin(tb) * r1];
      const d = [Math.cos(ta) * r1, y + ha, -Math.sin(ta) * r1];
      this.quad(a, b, c, d, tile, { tint, shade, size: [((a1 - a0) / sides) * r, h] });
      if (lid) this.tri(d, c, [0, y + h, 0], lid, { tint: lidTint });
    }
  }

  cone(r, h, tile, { sides = 10, tint = WHITE, y = 0, over = 0 } = {}) {
    const rr = r + over;
    for (let i = 0; i < sides; i++) {
      const ta = (Math.PI * 2 * i) / sides;
      const tb = (Math.PI * 2 * (i + 1)) / sides;
      this.tri([Math.cos(ta) * rr, y, -Math.sin(ta) * rr], [Math.cos(tb) * rr, y, -Math.sin(tb) * rr], [0, y + h, 0], tile, { tint, shade: [0.8, 1.05] });
    }
  }

  // A rough boulder or standing stone, shaded smooth so it reads as worn rock.
  rock(rx, ry, rz, { tile = "earth", tint = [1.0, 1.02, 1.08], seed = 1, detail = 2, flat = 0.2 } = {}) {
    const g = new THREE.IcosahedronGeometry(1, detail);
    const p = g.attributes.position;
    const v = new THREE.Vector3();
    const pts = [];
    const nors = [];
    for (let i = 0; i < p.count; i++) {
      v.fromBufferAttribute(p, i).normalize();
      const bump = 0.74 + 0.52 * noise2(v.x * 1.9 + seed * 3.1, v.y * 1.9 + v.z * 2.3, seed) + 0.1 * noise2(v.x * 6 + seed, v.z * 6 + v.y * 5, seed + 3);
      pts.push([v.x * bump * rx, Math.max(-flat, v.y * bump) * ry + flat * ry, v.z * bump * rz]);
      nors.push([v.x / rx, (v.y + 0.25) / ry, v.z / rz]);
    }
    const [u0, v0, u1, v1] = this._rect(tile, rx * 2, ry * 2);
    const normalMatrix = new THREE.Matrix3().getNormalMatrix(this.matrix);
    for (let i = 0; i < pts.length; i++) {
      const q = new THREE.Vector3(...pts[i]).applyMatrix4(this.matrix);
      const n = new THREE.Vector3(...nors[i]).applyMatrix3(normalMatrix).normalize();
      const s = 0.62 + 0.42 * Math.min(1, pts[i][1] / (ry * 1.1) + 0.25);
      this.pos.push(q.x, q.y, q.z);
      this.nor.push(n.x, n.y, n.z);
      // Wrap the texture around the stone by its bearing and height.
      const a = Math.atan2(pts[i][2], pts[i][0]) / (Math.PI * 2) + 0.5;
      this.uv.push(u0 + (u1 - u0) * Math.abs(a * 2 - 1), v0 + (v1 - v0) * Math.min(1, Math.max(0, 1 - pts[i][1] / (ry * 1.3))));
      this.col.push(tint[0] * s, tint[1] * s, tint[2] * s);
    }
    g.dispose();
  }

  // A house: walls, a pitched roof with its ridge along x, a door and windows.
  house({ w = 0.1, d = 0.07, wall = 0.045, rise = 0.04, walls = "timber", roof = "thatch", tint = WHITE, roofTint = WHITE, door = true, windows = 2, chimney = false, hip = false, upper = null } = {}) {
    const x = w / 2;
    const z = d / 2;
    const o = { tint, shade: [0.7, 1] };
    this.quad([-x, 0, z], [x, 0, z], [x, wall, z], [-x, wall, z], walls, o);
    this.quad([x, 0, z], [x, 0, -z], [x, wall, -z], [x, wall, z], walls, o);
    this.quad([x, 0, -z], [-x, 0, -z], [-x, wall, -z], [x, wall, -z], walls, o);
    this.quad([-x, 0, -z], [-x, 0, z], [-x, wall, z], [-x, wall, -z], walls, o);
    if (hip) this.hipRoof(w, d, wall, rise, roof, { tint: roofTint });
    else {
      const gable = upper ?? walls;
      this.tri([x, wall, z], [x, wall, -z], [x, wall + rise, 0], gable, { tint });
      this.tri([-x, wall, -z], [-x, wall, z], [-x, wall + rise, 0], gable, { tint });
      this.gableRoof(w, d, wall, rise, roof, { tint: roofTint });
    }
    const e = 0.0012;
    if (door) {
      const dw = 0.009;
      const dh = Math.min(0.028, wall * 0.62);
      this.quad([-dw, 0, z + e], [dw, 0, z + e], [dw, dh, z + e], [-dw, dh, z + e], "door");
    }
    const ws = 0.0075;
    const wy = Math.min(wall - ws - 0.006, wall * 0.62);
    for (let i = 0; i < windows; i++) {
      const sx = (i % 2 ? 1 : -1) * (x * 0.55);
      const sz = i < 2 ? z + e : -z - e;
      const flip = i < 2 ? 1 : -1;
      this.quad([sx - ws * flip, wy - ws, sz], [sx + ws * flip, wy - ws, sz], [sx + ws * flip, wy + ws, sz], [sx - ws * flip, wy + ws, sz], "window");
    }
    if (chimney) {
      this.at(x * 0.5, wall + rise * 0.35, -z * 0.3, 0, (b) => b.box(0.014, rise * 0.95, 0.014, "stone", { tint: [0.8, 0.78, 0.75] }));
    }
  }

  geometry() {
    const g = new THREE.BufferGeometry();
    g.setAttribute("position", new THREE.Float32BufferAttribute(this.pos, 3));
    g.setAttribute("normal", new THREE.Float32BufferAttribute(this.nor, 3));
    g.setAttribute("uv", new THREE.Float32BufferAttribute(this.uv, 2));
    g.setAttribute("color", new THREE.Float32BufferAttribute(this.col, 3));
    return g;
  }
}
