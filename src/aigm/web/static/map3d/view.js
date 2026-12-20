// The 3D hex map. `createMap(container, data, options)` draws a map file and returns a
// small API the page drives: lighting, layers, fog of war, the "you are here" hex, and
// a callback when the player taps a hex.

import * as THREE from "./three.module.js";
import { OrbitControls } from "./OrbitControls.js";
import { HexGrid } from "./hexgrid.js";
import { TERRAIN, Terrain, detailTexture, terrainMaterial } from "./terrain.js";
import { makeWater } from "./water.js";
import { scatterFlora } from "./flora.js";
import { buildLandmarks, planLandmarks } from "./landmarks.js";
import { LIGHTING, Atmosphere } from "./atmosphere.js";

export { LIGHTING };
export const LAYERS = ["names", "grid", "mist", "marks"];

export function supported() {
  try {
    return !!document.createElement("canvas").getContext("webgl2");
  } catch {
    return false;
  }
}

export function createMap(container, data, options = {}) {
  return new MapView(container, data, options);
}

class MapView {
  constructor(container, data, { quality, lighting = "afternoon", places = [], onHex = null, label = "Map", still = false } = {}) {
    this.container = container;
    this.data = data;
    this.onHex = onHex;
    this.still = still; // true stops water, mist and smoke moving (reduced motion)
    // High detail unless the page asks for low: a phone measured 40 to 50 frames a second in
    // high, and slow frames step the detail down by themselves (see _measure).
    this.quality = quality === "low" ? "low" : "high";
    const low = this.quality === "low";
    this.grid = new HexGrid(data.cols, data.rows);
    this.places = new Map(places.map((p) => [p.id, p]));

    const renderer = new THREE.WebGLRenderer({ antialias: !low, powerPreference: "high-performance" });
    this.renderer = renderer;
    this.maxRatio = low ? 1.5 : 2;
    this.ratio = Math.min(window.devicePixelRatio || 1, this.maxRatio);
    renderer.setPixelRatio(this.ratio);
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.shadowMap.enabled = true;
    renderer.shadowMap.type = THREE.PCFShadowMap;
    renderer.domElement.className = "map3d-canvas";
    renderer.domElement.setAttribute("role", "img");
    renderer.domElement.setAttribute("aria-label", label);
    container.appendChild(renderer.domElement);

    this.scene = new THREE.Scene();
    this.camera = new THREE.PerspectiveCamera(32, 1, 0.5, 400);

    // Everything on the map: features with their hex, world spot and place.
    this.features = planLandmarks(this.grid, data.features ?? [], this.places);
    this.byHex = new Map();
    for (const f of this.features) {
      if (!f.hex) continue;
      if (!this.byHex.has(f.hex)) this.byHex.set(f.hex, []);
      this.byHex.get(f.hex).push(f);
    }

    const terrain = new Terrain(this.grid, data, { step: low ? 0.14 : 0.1, decalPx: low ? 40 : 80 });
    this.terrain = terrain;
    for (const f of this.features) {
      if (f.pad) terrain.addPad(f.x, f.z, f.pad.radius, f.pad);
      for (const p of f.pads) terrain.addPad(p.world[0], p.world[1], p.radius, p);
    }
    terrain.build();

    this.detail = detailTexture(terrain.seed);
    this.objects = new THREE.Group();
    this.scene.add(this.objects);
    this.flora = scatterFlora(terrain, this.features, { low });
    this.objects.add(this.flora.group);
    this.landmarks = buildLandmarks(terrain, this.features, { low });
    this.objects.add(this.landmarks.group);

    const aniso = Math.min(8, renderer.capabilities.getMaxAnisotropy());
    this.decal = terrain.decalTexture(aniso);
    this.detail.anisotropy = aniso;
    this.landMaterial = terrainMaterial(this.detail, this.decal);
    const land = new THREE.Mesh(terrain.geometry, this.landMaterial);
    land.receiveShadow = true;
    land.castShadow = !low;
    this.scene.add(land);
    this.scene.add(this._base());

    this.water = makeWater(this.grid, terrain.heightTexture(), this.detail);
    this.scene.add(this.water);

    this.atmosphere = new Atmosphere(this, { low });
    this.layers = { names: true, grid: false, mist: true, marks: true };
    this.explored = null;
    this.here = null;
    this.picked = null;
    this.marks = [];

    this._labels();
    this._controls();
    this._events();
    this.setLighting(lighting, { instant: true });
    this.resize();
    this.resetView({ instant: true });

    this._then = performance.now();
    this.time = 0;
    this._frames = { n: 0, ms: 0 };
    this.ease = 1;
    this._lastInput = performance.now();
    this._tick = this._tick.bind(this);
    this._raf = requestAnimationFrame(this._tick);
  }

  // The slab the land stands on, like the base of a tabletop model.
  _base() {
    const { width, height } = this.grid;
    const t = this.terrain;
    const group = new THREE.Group();
    const side = new THREE.MeshStandardMaterial({ color: 0x4a3b2c, roughness: 1 });
    const depth = -0.7;
    const wall = (points) => {
      const pos = [];
      const idx = [];
      points.forEach(([x, z], i) => {
        pos.push(x, t.heightAt(x, z), z, x, depth, z);
        if (i) {
          const a = (i - 1) * 2;
          idx.push(a, a + 1, a + 2, a + 2, a + 1, a + 3);
        }
      });
      const g = new THREE.BufferGeometry();
      g.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3));
      g.setIndex(idx);
      g.computeVertexNormals();
      const m = new THREE.Mesh(g, side);
      m.material.side = THREE.DoubleSide;
      return m;
    };
    const n = 200;
    const edge = (fn) => Array.from({ length: n + 1 }, (_, i) => fn(i / n));
    group.add(wall(edge((u) => [u * width, 0])));
    group.add(wall(edge((u) => [u * width, height])));
    group.add(wall(edge((u) => [0, u * height])));
    group.add(wall(edge((u) => [width, u * height])));
    const table = new THREE.Mesh(
      new THREE.PlaneGeometry(width * 12, height * 12).rotateX(-Math.PI / 2),
      new THREE.MeshStandardMaterial({ color: 0x2a221b, roughness: 1 }),
    );
    table.position.set(width / 2, depth, height / 2);
    table.receiveShadow = true;
    group.add(table);
    return group;
  }

  _controls() {
    const controls = new OrbitControls(this.camera, this.renderer.domElement);
    controls.enableDamping = true;
    controls.dampingFactor = 0.12;
    controls.screenSpacePanning = false;
    controls.mouseButtons = { LEFT: THREE.MOUSE.PAN, MIDDLE: THREE.MOUSE.DOLLY, RIGHT: THREE.MOUSE.ROTATE };
    controls.touches = { ONE: THREE.TOUCH.PAN, TWO: THREE.TOUCH.DOLLY_ROTATE };
    controls.minPolarAngle = 0.05;
    controls.maxPolarAngle = 1.13;
    controls.minDistance = 1.6;
    controls.zoomToCursor = true;
    controls.addEventListener("change", () => {
      // Keep the view on the map, looking at the ground and not through it.
      const t = controls.target;
      const cx = THREE.MathUtils.clamp(t.x, 0, this.grid.width);
      const cz = THREE.MathUtils.clamp(t.z, 0, this.grid.height);
      const cy = Math.max(0, this.terrain.heightAt(cx, cz));
      if (cx !== t.x || cz !== t.z || Math.abs(cy - t.y) > 0.002) {
        const dy = (cy - t.y) * (Math.abs(cy - t.y) > 0.6 ? 1 : 0.2);
        this.camera.position.x += cx - t.x;
        this.camera.position.z += cz - t.z;
        this.camera.position.y += dy;
        t.set(cx, t.y + dy, cz);
      }
      const floor = this.terrain.heightAt(this.camera.position.x, this.camera.position.z) + 0.25;
      if (this.camera.position.y < floor) this.camera.position.y = floor;
      this._lastInput = performance.now();
    });
    this.controls = controls;
  }

  _fitDistance() {
    const { width, height } = this.grid;
    const fov = THREE.MathUtils.degToRad(this.camera.fov);
    const byHeight = (height * 0.56) / Math.tan(fov / 2);
    const byWidth = (width * 0.53) / (Math.tan(fov / 2) * this.camera.aspect);
    return Math.max(byHeight, byWidth);
  }

  resetView({ instant = false } = {}) {
    const { width, height } = this.grid;
    const d = this._fitDistance();
    this.controls.maxDistance = d * 1.15;
    this._flyTo(new THREE.Vector3(width / 2, 0, height / 2), d, 0.42, 0, instant);
  }

  focus(hexId, { distance = 9 } = {}) {
    const [col, row] = this.grid.parse(hexId);
    const [x, z] = this.grid.centre(col, row);
    const az = this.controls.getAzimuthalAngle();
    this._flyTo(new THREE.Vector3(x, 0, z), distance, 0.85, az, false);
  }

  _flyTo(target, distance, polar, azimuth, instant) {
    const end = new THREE.Vector3().setFromSphericalCoords(distance, polar, azimuth).add(target);
    if (instant || window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      this.controls.target.copy(target);
      this.camera.position.copy(end);
      this.controls.update();
      return;
    }
    this._fly = { t: 0, from: this.camera.position.clone(), to: end, target0: this.controls.target.clone(), target1: target };
  }

  _events() {
    const el = this.renderer.domElement;
    let down = null;
    el.addEventListener("pointerdown", (e) => {
      down = { x: e.clientX, y: e.clientY, t: performance.now() };
      this._fly = null;
      this._lastInput = performance.now();
    });
    el.addEventListener("pointerup", (e) => {
      if (!down) return;
      const moved = Math.hypot(e.clientX - down.x, e.clientY - down.y);
      const held = performance.now() - down.t;
      down = null;
      if (moved < 6 && held < 500) this._tap(e.clientX, e.clientY);
    });
    el.addEventListener("wheel", () => (this._lastInput = performance.now()), { passive: true });
    this._resize = () => this.resize();
    window.addEventListener("resize", this._resize);
    if ("ResizeObserver" in window) {
      this._observer = new ResizeObserver(this._resize);
      this._observer.observe(this.container);
    }
  }

  // The hex under a point on the screen, by walking the view ray down to the land.
  hexAtScreen(clientX, clientY) {
    const rect = this.renderer.domElement.getBoundingClientRect();
    const ndc = new THREE.Vector2(((clientX - rect.left) / rect.width) * 2 - 1, -((clientY - rect.top) / rect.height) * 2 + 1);
    const ray = new THREE.Raycaster();
    ray.setFromCamera(ndc, this.camera);
    const { origin, direction } = ray.ray;
    if (direction.y >= 0) return null;
    let t = Math.max(0, (origin.y - 4) / -direction.y);
    const p = new THREE.Vector3();
    for (let i = 0; i < 2000; i++) {
      p.copy(direction).multiplyScalar(t).add(origin);
      if (p.y <= Math.max(0, this.terrain.heightAt(p.x, p.z))) break;
      t += 0.04;
    }
    if (p.x < 0 || p.z < 0 || p.x > this.grid.width || p.z > this.grid.height) return null;
    const [col, row] = this.grid.at(p.x, p.z);
    return this.grid.inside(col, row) ? this.grid.id(col, row) : null;
  }

  hexInfo(id) {
    const [col, row] = this.grid.parse(id);
    const letter = this.terrain.letter(col, row);
    const known = this.isExplored(id);
    return {
      id,
      explored: known,
      terrain: known ? TERRAIN[letter].name : null,
      places: known ? (this.byHex.get(id) ?? []).filter((f) => f.place).map((f) => f.place) : [],
    };
  }

  // The hex a place stands in, or null when the map does not show it.
  placeHex(place) {
    return this.features.find((f) => f.place === place)?.hex ?? null;
  }

  _tap(x, y) {
    const id = this.hexAtScreen(x, y);
    this.pick(id);
    if (id && this.onHex) this.onHex(this.hexInfo(id));
  }

  pick(id) {
    this.picked = id;
    const u = this.landMaterial.userData.uniforms.uPick.value;
    if (!id) return u.set(0, 0, 0);
    const [x, z] = this.grid.centre(...this.grid.parse(id));
    u.set(x, z, 1);
  }

  setHere(id) {
    this.here = id || null;
    const u = this.landMaterial.userData.uniforms.uHere.value;
    if (!this.here) u.set(0, 0, 0);
    else {
      const [x, z] = this.grid.centre(...this.grid.parse(this.here));
      u.set(x, z, 1);
    }
    this._placeLabels();
  }

  // Hexes the party has seen; `null` shows the whole map.
  setExplored(ids) {
    this.explored = ids ? new Set(ids) : null;
    this.atmosphere.setExplored(this.explored);
    this._placeLabels();
  }

  isExplored(id) {
    return !this.explored || this.explored.has(id);
  }

  setMarks(marks) {
    this.marks = marks ?? [];
    this._labels();
  }

  setLayer(name, on) {
    if (!(name in this.layers)) throw new Error(`No map layer "${name}"`);
    this.layers[name] = !!on;
    if (name === "grid") this.landMaterial.userData.uniforms.uGrid.value = on ? 1 : 0;
    if (name === "mist") this.atmosphere.setMist(on);
    this._placeLabels();
  }

  setLighting(name, { instant = false } = {}) {
    if (!LIGHTING[name]) throw new Error(`No lighting "${name}"`);
    this.lighting = name;
    this.atmosphere.set(name, instant);
  }

  // Names and markers are HTML over the canvas, so the text stays sharp.
  _labels() {
    if (this.labelBox) this.labelBox.remove();
    const box = document.createElement("div");
    box.className = "map3d-labels";
    this.container.appendChild(box);
    this.labelBox = box;
    this.labels = [];
    for (const f of this.features) {
      if (!f.place || !f.hex) continue;
      const el = document.createElement("button");
      el.type = "button";
      el.className = "map3d-label";
      el.textContent = f.name;
      if (this.marks.some((m) => m.hex === f.hex && m.title)) el.setAttribute("aria-label", `${f.name}, job`);
      el.addEventListener("click", () => {
        this.pick(f.hex);
        if (this.onHex) this.onHex({ ...this.hexInfo(f.hex), place: f.place });
      });
      box.appendChild(el);
      this.labels.push({ el, f, kind: "names", lift: f.top + 0.12 });
    }
    for (const mark of this.marks) {
      const [x, z] = this.grid.centre(...this.grid.parse(mark.hex));
      const el = document.createElement("span");
      el.className = `map3d-mark map3d-mark-${mark.kind ?? "job"}`;
      if (mark.title) el.title = mark.title;
      box.appendChild(el);
      this.labels.push({ el, f: { x, z, hex: mark.hex }, kind: "marks", lift: 0.5 });
    }
    const here = document.createElement("span");
    here.className = "map3d-here";
    here.setAttribute("aria-hidden", "true");
    box.appendChild(here);
    this.hereEl = here;
    this._placeLabels();
  }

  _placeLabels() {
    if (!this.labels) return;
    const w = this.container.clientWidth;
    const h = this.container.clientHeight;
    const v = new THREE.Vector3();
    // `half` keeps a name's whole box inside the map's frame; `up` lifts it clear of the marker.
    const put = (el, x, z, lift, show, half = 0, up = 0) => {
      v.set(x, this.terrain.heightAt(x, z) + lift, z).project(this.camera);
      const ok = show && v.z < 1 && Math.abs(v.x) < 1.1 && Math.abs(v.y) < 1.1;
      el.hidden = !ok;
      const px = Math.min(Math.max(((v.x + 1) / 2) * w, half), Math.max(half, w - half));
      const py = ((1 - v.y) / 2) * h - up;
      if (ok) el.style.transform = `translate(-50%, -100%) translate(${px}px, ${py}px)`;
      return [px, py];
    };
    // A name that would cover one already placed is left out; zooming in brings it back.
    const taken = [];
    const free = ([px, py], half) => {
      const box = [px - half, py - 34, px + half, py - 10];
      if (taken.some((t) => box[0] < t[2] && box[2] > t[0] && box[1] < t[3] && box[3] > t[1])) return false;
      taken.push(box);
      return true;
    };
    const first = (l) => (l.f.hex === this.here ? 0 : 1);
    for (const { el, f, kind, lift } of [...this.labels].sort((a, b) => first(a) - first(b))) {
      const on = this.layers[kind] && this.isExplored(f.hex);
      if (kind !== "names") put(el, f.x, f.z, lift, on);
      else {
        const half = (el.dataset.w ??= el.offsetWidth || 80) / 2;
        const up = f.hex === this.here ? 18 : 0;
        if (!free(put(el, f.x, f.z, lift, on, half, up), half)) el.hidden = true;
      }
    }
    if (this.here) {
      const [x, z] = this.grid.centre(...this.grid.parse(this.here));
      const top = Math.max(0.35, ...(this.byHex.get(this.here) ?? []).map((f) => f.top + 0.3));
      put(this.hereEl, x, z, top, true);
    } else this.hereEl.hidden = true;
  }

  resize() {
    const w = Math.max(1, this.container.clientWidth);
    const h = Math.max(1, this.container.clientHeight);
    this.renderer.setSize(w, h, false);
    this.camera.aspect = w / h;
    this.camera.updateProjectionMatrix();
    if (this.controls) this.controls.maxDistance = this._fitDistance() * 1.15;
  }

  _tick(now) {
    this._raf = requestAnimationFrame(this._tick);
    if (document.hidden) return;
    // Rest at half speed when nobody is touching the map.
    const idle = now - this._lastInput > 2500 && !this._fly && !this.atmosphere.changing;
    this._skip = idle ? !this._skip : false;
    if (this._skip) return;
    const dt = Math.min(0.1, (now - this._then) / 1000);
    this._then = now;
    if (!this.still) this.time += dt;
    const time = this.time;
    if (this._fly) {
      const f = this._fly;
      f.t = Math.min(1, f.t + dt / 0.9);
      const k = f.t * f.t * (3 - 2 * f.t);
      this.camera.position.lerpVectors(f.from, f.to, k);
      this.controls.target.lerpVectors(f.target0, f.target1, k);
      if (f.t >= 1) this._fly = null;
    }
    this.controls.update();
    this.flora.update(this.camera.position);
    this.water.material.uniforms.uTime.value = time;
    this.atmosphere.update(dt, time);
    this.landmarks.update(time);
    this._placeLabels();
    this.renderer.render(this.scene, this.camera);
    this._measure(dt, idle);
  }

  // When frames run slow, first draw fewer detailed trees, then drop the resolution a
  // step at a time, so laptops and phones stay smooth.
  _measure(dt, idle) {
    if (idle) return;
    const f = this._frames;
    f.n += 1;
    f.ms += dt * 1000;
    if (f.n < 40) return;
    const avg = f.ms / f.n;
    this.fps = Math.round(1000 / avg);
    f.n = 0;
    f.ms = 0;
    const slow = this.quality === "low" ? 37 : 21;
    if (avg <= slow) return;
    if (this.ease > 0.4) {
      this.ease = Math.max(0.4, this.ease - 0.3);
      this.flora.setEase(this.ease);
    } else if (this.ratio > 0.75) {
      this.ratio = Math.max(0.75, this.ratio - 0.25);
      this.renderer.setPixelRatio(this.ratio);
      this.resize();
    }
  }

  dispose() {
    cancelAnimationFrame(this._raf);
    window.removeEventListener("resize", this._resize);
    if (this._observer) this._observer.disconnect();
    this.controls.dispose();
    this.scene.traverse((o) => {
      if (o.geometry) o.geometry.dispose();
      if (o.material) for (const m of [].concat(o.material)) m.dispose();
    });
    this.renderer.dispose();
    this.renderer.domElement.remove();
    this.labelBox.remove();
  }
}
