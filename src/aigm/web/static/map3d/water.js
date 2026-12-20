// Lakes, rivers and marsh pools: one sheet of water at height 0. The land's height
// texture tells the shader how deep it is, so shores fade and deep water darkens.

import * as THREE from "./three.module.js";

export function makeWater(grid, heightTex, detail) {
  const uniforms = THREE.UniformsUtils.merge([
    THREE.UniformsLib.fog,
    {
      uTime: { value: 0 },
      uSunDir: { value: new THREE.Vector3(0.4, 0.8, 0.3) },
      uSunColor: { value: new THREE.Color(1, 0.95, 0.85) },
      uSky: { value: new THREE.Color(0.6, 0.72, 0.85) },
      uShallow: { value: new THREE.Color(0x4a8a7c) },
      uDeep: { value: new THREE.Color(0x16405c) },
      uLight: { value: 1 },
    },
  ]);
  uniforms.uHeight = { value: heightTex };
  uniforms.uDetail = { value: detail };
  const material = new THREE.ShaderMaterial({
    uniforms,
    fog: true,
    transparent: true,
    depthWrite: false,
    vertexShader: `
      varying vec2 vUv;
      varying vec3 vWorld;
      #include <fog_pars_vertex>
      void main() {
        vUv = uv;
        vec4 world = modelMatrix * vec4(position, 1.0);
        vWorld = world.xyz;
        vec4 mvPosition = viewMatrix * world;
        gl_Position = projectionMatrix * mvPosition;
        #include <fog_vertex>
      }`,
    fragmentShader: `
      uniform sampler2D uHeight;
      uniform sampler2D uDetail;
      uniform float uTime;
      uniform float uLight;
      uniform vec3 uSunDir;
      uniform vec3 uSunColor;
      uniform vec3 uSky;
      uniform vec3 uShallow;
      uniform vec3 uDeep;
      varying vec2 vUv;
      varying vec3 vWorld;
      #include <common>
      #include <fog_pars_fragment>
      void main() {
        vec4 land = texture2D(uHeight, vUv);
        float depth = -(land.r - 0.5);
        if (depth < -0.004 || land.g > 0.5) discard;
        vec2 p = vWorld.xz;
        vec2 r1 = texture2D(uDetail, p * 0.9 + vec2(uTime * 0.012, uTime * 0.008)).rb - 0.5;
        vec2 r2 = texture2D(uDetail, p * 2.3 - vec2(uTime * 0.02, -uTime * 0.014)).br - 0.5;
        vec3 N = normalize(vec3((r1.x + r2.x) * 0.55, 1.0, (r1.y + r2.y) * 0.55));
        vec3 V = normalize(cameraPosition - vWorld);
        float fresnel = pow(1.0 - max(dot(N, V), 0.0), 4.0);
        float deep = smoothstep(0.0, 0.2, depth);
        vec3 col = mix(uShallow, uDeep, deep) * uLight;
        col = mix(col, uSky, clamp(0.07 + fresnel * 0.55, 0.0, 1.0));
        col += uSky * smoothstep(0.62, 0.9, r1.x + r2.y + 0.5) * 0.12;
        float spec = pow(max(dot(reflect(-normalize(uSunDir), N), V), 0.0), 160.0);
        col += uSunColor * spec * 0.9;
        float lap = 0.5 + 0.5 * sin(uTime * 0.8 + p.x * 3.0 + p.y * 2.0 + r1.x * 6.0);
        float foam = smoothstep(0.03 + lap * 0.015, 0.0, depth) * (0.55 + r2.x);
        col = mix(col, vec3(0.92, 0.95, 0.95) * uLight, clamp(foam, 0.0, 1.0) * 0.6);
        float alpha = smoothstep(-0.004, 0.025, depth) * mix(0.55, 0.96, deep);
        gl_FragColor = vec4(col, alpha);
        #include <tonemapping_fragment>
        #include <colorspace_fragment>
        #include <fog_fragment>
      }`,
  });
  const geometry = new THREE.PlaneGeometry(grid.width, grid.height, 1, 1);
  geometry.rotateX(-Math.PI / 2);
  geometry.translate(grid.width / 2, 0, grid.height / 2);
  // PlaneGeometry's v runs bottom to top; the land's runs top to bottom.
  const uv = geometry.attributes.uv;
  for (let i = 0; i < uv.count; i++) uv.setY(i, 1 - uv.getY(i));
  const mesh = new THREE.Mesh(geometry, material);
  mesh.renderOrder = 2;
  return mesh;
}
