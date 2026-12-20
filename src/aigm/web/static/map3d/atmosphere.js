// Light, sky, mist and the fog of war.

import * as THREE from "./three.module.js";

const deg = THREE.MathUtils.degToRad;

// Four lightings, named after the parts of the day. `sun` is [compass bearing the light
// comes from, height above the horizon], both in degrees.
export const LIGHTING = {
  morning: {
    sun: [100, 31], sunColor: 0xffdcb8, sunPower: 3.0, sky: 0xc6d0e4, ground: 0x736a58, skyPower: 1.25,
    fog: 0xd8d2ca, fogDensity: 0.005, back: 0x3a332c, exposure: 1.0, mist: 0.55, mistColor: 0xefe8de, glow: 0.2,
    waterSky: 0xd6cfca,
  },
  afternoon: {
    sun: [215, 52], sunColor: 0xfff1d8, sunPower: 3.1, sky: 0xcfe0f5, ground: 0x7b7560, skyPower: 1.0,
    fog: 0xc8d4dc, fogDensity: 0.004, back: 0x2e2a25, exposure: 1.0, mist: 0.2, mistColor: 0xe9e8e2, glow: 0,
    waterSky: 0xb9cfe6,
  },
  evening: {
    sun: [280, 23], sunColor: 0xffb47c, sunPower: 3.0, sky: 0xa6aed0, ground: 0x62564c, skyPower: 1.2,
    fog: 0xcdb2a0, fogDensity: 0.0045, back: 0x2b211d, exposure: 1.0, mist: 0.32, mistColor: 0xf0d8c4, glow: 0.75,
    waterSky: 0xd9ae90,
  },
  night: {
    sun: [160, 48], sunColor: 0x9db4ff, sunPower: 1.5, sky: 0x44588f, ground: 0x1c2230, skyPower: 1.0,
    fog: 0x131b2e, fogDensity: 0.0045, back: 0x06080d, exposure: 1.25, mist: 0.35, mistColor: 0x6a7aa0, glow: 1,
    waterSky: 0x22305a,
  },
};

const COLOURS = ["sunColor", "sky", "ground", "fog", "back", "mistColor", "waterSky"];
const NUMBERS = ["sunPower", "skyPower", "fogDensity", "exposure", "mist", "glow"];

function state(preset) {
  const s = {};
  for (const k of COLOURS) s[k] = new THREE.Color(preset[k]);
  for (const k of NUMBERS) s[k] = preset[k];
  const [bearing, lift] = preset.sun;
  // Bearing 0 is north (towards -z), 90 east (+x).
  s.dir = new THREE.Vector3(Math.sin(deg(bearing)) * Math.cos(deg(lift)), Math.sin(deg(lift)), -Math.cos(deg(bearing)) * Math.cos(deg(lift)));
  return s;
}

function mistMaterial(view, y, kind) {
  return new THREE.ShaderMaterial({
    transparent: true,
    depthWrite: false,
    uniforms: {
      uVis: { value: view.atmosphereVis },
      uHeight: { value: view.water.material.uniforms.uHeight.value },
      uDetail: { value: view.detail },
      uTime: { value: 0 },
      uColor: { value: new THREE.Color(1, 1, 1) },
      uLight: { value: new THREE.Color(1, 1, 1) },
      uY: { value: y },
      uVeil: { value: kind === "veil" ? 1 : 0 }, // the fog of war
      uValley: { value: 0 }, // loose mist on low ground
      uSeed: { value: y * 3.7 },
    },
    vertexShader: `
      varying vec2 vUv;
      varying vec3 vWorld;
      void main() {
        vUv = uv;
        vec4 world = modelMatrix * vec4(position, 1.0);
        vWorld = world.xyz;
        gl_Position = projectionMatrix * viewMatrix * world;
      }`,
    fragmentShader: `
      uniform sampler2D uVis;
      uniform sampler2D uHeight;
      uniform sampler2D uDetail;
      uniform float uTime;
      uniform float uY;
      uniform float uVeil;
      uniform float uValley;
      uniform float uSeed;
      uniform vec3 uColor;
      uniform vec3 uLight;
      varying vec2 vUv;
      varying vec3 vWorld;
      #include <common>
      void main() {
        vec2 p = vWorld.xz;
        float land = texture2D(uHeight, vUv).r - 0.5;
        float a = texture2D(uDetail, p * 0.045 + uSeed + vec2(uTime * 0.0035, uTime * 0.002)).b;
        float b = texture2D(uDetail, p * 0.13 - uSeed - vec2(uTime * 0.006, -uTime * 0.004)).b;
        float c = texture2D(uDetail, p * 0.41 + vec2(uTime * 0.012, 0.0)).b;
        float cloud = a * 0.55 + b * 0.3 + c * 0.15;
        float clear = uY - land; // the land rises out of the mist softly
        float rise = smoothstep(0.0, 0.3, clear);
        float hidden = 1.0 - texture2D(uVis, vUv).r;
        float veil = uVeil * hidden * smoothstep(0.08, 0.5, hidden + cloud * 0.5) * (0.82 + cloud * 0.36);
        float low = smoothstep(0.24, 0.02, land);
        float valley = uValley * low * smoothstep(0.5, 0.74, cloud + low * 0.1);
        float alpha = clamp(max(veil, valley * 0.6) * rise, 0.0, 0.97);
        if (alpha < 0.004) discard;
        // Billows: lit on top, grey in the folds.
        float fold = smoothstep(0.3, 0.75, b * 0.6 + c * 0.4);
        vec3 col = uColor * mix(0.62, 1.0, fold * 0.6 + cloud * 0.4) * uLight;
        gl_FragColor = vec4(col, alpha);
        #include <tonemapping_fragment>
        #include <colorspace_fragment>
      }`,
  });
}

export class Atmosphere {
  constructor(view, { low }) {
    this.view = view;
    const { scene, grid } = view;
    this.hemi = new THREE.HemisphereLight(0xffffff, 0x444444, 1);
    scene.add(this.hemi);
    this.sun = new THREE.DirectionalLight(0xffffff, 3);
    this.sun.castShadow = true;
    this.sun.shadow.mapSize.set(low ? 1024 : 2048, low ? 1024 : 2048);
    this.sun.shadow.bias = -0.0006;
    this.sun.shadow.normalBias = 0.03;
    this.sun.shadow.radius = 2.5;
    scene.add(this.sun, this.sun.target);
    scene.fog = new THREE.FogExp2(0xffffff, 0.01);
    scene.background = new THREE.Color(0x222222);

    // Which parts of the map the party has seen: a small texture, blurred at hex borders.
    this.visScale = 3;
    this.visW = Math.ceil(grid.width * this.visScale);
    this.visH = Math.ceil(grid.height * this.visScale);
    this.visData = new Uint8Array(this.visW * this.visH * 4).fill(255);
    const vis = new THREE.DataTexture(this.visData, this.visW, this.visH, THREE.RGBAFormat);
    vis.magFilter = vis.minFilter = THREE.LinearFilter;
    vis.needsUpdate = true;
    view.atmosphereVis = vis;
    this.vis = vis;

    this.sheets = [];
    const sheet = (y, kind, order) => {
      const g = new THREE.PlaneGeometry(grid.width, grid.height).rotateX(-Math.PI / 2);
      g.translate(grid.width / 2, y, grid.height / 2);
      const uv = g.attributes.uv;
      for (let i = 0; i < uv.count; i++) uv.setY(i, 1 - uv.getY(i));
      const mesh = new THREE.Mesh(g, mistMaterial(view, y, kind));
      mesh.renderOrder = order;
      mesh.userData.kind = kind;
      scene.add(mesh);
      this.sheets.push(mesh);
    };
    sheet(0.3, "valley", 3);
    if (!low) sheet(0.5, "valley", 4);
    sheet(0.85, "veil", 5);
    sheet(1.15, "veil", 6);
    this.mistOn = true;
    this.now = null;
    this.goal = null;
    this.changing = false;
  }

  set(name, instant) {
    this.goal = state(LIGHTING[name]);
    if (instant || !this.now) {
      this.now = state(LIGHTING[name]);
      this._apply();
    }
    this.changing = true;
  }

  setMist(on) {
    this.mistOn = on;
    this._apply();
  }

  setExplored(explored) {
    const { grid } = this.view;
    const { visW: w, visH: h, visScale: s } = this;
    const raw = new Float32Array(w * h);
    for (let j = 0; j < h; j++) {
      for (let i = 0; i < w; i++) {
        const [col, row] = grid.at((i + 0.5) / s, (j + 0.5) / s);
        const c = Math.min(grid.cols - 1, Math.max(0, col));
        const r = Math.min(grid.rows - 1, Math.max(0, row));
        raw[j * w + i] = !explored || explored.has(grid.id(c, r)) ? 1 : 0;
      }
    }
    // Two small blurs soften the hex borders.
    const tmp = new Float32Array(w * h);
    for (let pass = 0; pass < 2; pass++) {
      for (let j = 0; j < h; j++) {
        for (let i = 0; i < w; i++) {
          let sum = 0;
          let n = 0;
          for (let dj = -1; dj <= 1; dj++) {
            for (let di = -1; di <= 1; di++) {
              const x = i + di;
              const y = j + dj;
              if (x < 0 || y < 0 || x >= w || y >= h) continue;
              sum += raw[y * w + x];
              n++;
            }
          }
          tmp[j * w + i] = sum / n;
        }
      }
      raw.set(tmp);
    }
    for (let k = 0; k < w * h; k++) this.visData[k * 4] = raw[k] * 255;
    this.vis.needsUpdate = true;
  }

  _apply() {
    const s = this.now;
    const { view } = this;
    this.sun.color.copy(s.sunColor);
    this.sun.intensity = s.sunPower;
    this.hemi.color.copy(s.sky);
    this.hemi.groundColor.copy(s.ground);
    this.hemi.intensity = s.skyPower;
    view.scene.fog.color.copy(s.fog);
    view.scene.fog.density = s.fogDensity;
    view.scene.background.copy(s.back);
    view.renderer.toneMappingExposure = s.exposure;
    const wu = view.water.material.uniforms;
    wu.uSunDir.value.copy(s.dir);
    wu.uSunColor.value.copy(s.sunColor).multiplyScalar(Math.min(1, s.sunPower / 2.5));
    wu.uSky.value.copy(s.waterSky);
    wu.uLight.value = Math.min(1, 0.25 + s.skyPower * 0.5 + s.sunPower * 0.12);
    const light = new THREE.Color().copy(s.sunColor).multiplyScalar(s.sunPower * 0.2).add(new THREE.Color().copy(s.sky).multiplyScalar(s.skyPower * 0.55));
    for (const sheet of this.sheets) {
      const u = sheet.material.uniforms;
      u.uColor.value.copy(s.mistColor);
      u.uLight.value.set(Math.min(0.92, light.r), Math.min(0.92, light.g), Math.min(0.92, light.b));
      u.uValley.value = this.mistOn ? s.mist : 0;
    }
    view.landmarks.setGlow(s.glow);
    view.landmarks.setTint(light);
    this._aim();
  }

  // The sun follows the view, so shadows stay sharp where the player looks.
  _aim() {
    const { view, sun } = this;
    const target = view.controls ? view.controls.target : new THREE.Vector3(view.grid.width / 2, 0, view.grid.height / 2);
    const dist = view.controls ? view.camera.position.distanceTo(target) : 60;
    const size = THREE.MathUtils.clamp(dist * 0.55, 5, Math.max(view.grid.width, view.grid.height) * 0.62);
    sun.target.position.copy(target);
    sun.position.copy(target).addScaledVector(this.now.dir, 80);
    const cam = sun.shadow.camera;
    if (Math.abs(cam.right - size) > size * 0.05) {
      cam.left = cam.bottom = -size;
      cam.right = cam.top = size;
      cam.near = 10;
      cam.far = 160;
      cam.updateProjectionMatrix();
    }
  }

  update(dt, time) {
    for (const sheet of this.sheets) sheet.material.uniforms.uTime.value = time;
    if (this.changing) {
      const k = Math.min(1, dt / 0.35);
      let far = 0;
      for (const key of COLOURS) {
        this.now[key].lerp(this.goal[key], k);
        far = Math.max(far, Math.abs(this.now[key].r - this.goal[key].r));
      }
      for (const key of NUMBERS) {
        this.now[key] += (this.goal[key] - this.now[key]) * k;
        far = Math.max(far, Math.abs(this.now[key] - this.goal[key]) / (Math.abs(this.goal[key]) + 0.01) / 10);
      }
      this.now.dir.lerp(this.goal.dir, k).normalize();
      far = Math.max(far, this.now.dir.distanceTo(this.goal.dir));
      if (far < 0.004) this.changing = false;
      this._apply();
    } else this._aim();
  }
}
