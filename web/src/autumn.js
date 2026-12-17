import * as THREE from 'three';
import { EffectComposer } from 'three/addons/postprocessing/EffectComposer.js';
import { RenderPass } from 'three/addons/postprocessing/RenderPass.js';
import { ShaderPass } from 'three/addons/postprocessing/ShaderPass.js';
import { OutputPass } from 'three/addons/postprocessing/OutputPass.js';

// Late October in Latgale (Kalkūni, 55.9° N): about 14:30, the sun 15° above the horizon in the
// south-west behind thin overcast, +6 °C, drizzle, wet facades, yellowed grass and fallen leaves.
// The PDF textures stay as they are: wetness, stains and leaves are layered on top in the shaders.

const SUN_ELEVATION = THREE.MathUtils.degToRad(15);
const SUN_AZIMUTH = THREE.MathUtils.degToRad(40);   // from the entrance side (-z), toward +x
const SKY_ZENITH = new THREE.Color(0x737f88);
const SKY_HORIZON = new THREE.Color(0xa9b0b3);
const SKY_GROUND = new THREE.Color(0x6d6a5f);
const FOG_DENSITY = 0.0105;
const BUILDING = { x0: -0.1, x1: 64.1, z0: -0.1, z1: 9.9, roof: 15.25 };

// Exterior materials of the GLB (names from blender/build_k16.py) and what the weather does to them.
const WEATHER = {
  k16_stone: { wet: 1 },
  k16_plinth: { wet: 1 },
  k16_insert: { wet: 0.9 },
  k16_seam: { wet: 1 },
  k16_screen: { wet: 1 },
  k16_concrete: { wet: 1, puddles: 1, leaves: 0.25 },
  k16_roof: { wet: 1, puddles: 1 },
  k16_flashing: { wet: 1 },
  k16_metal_dark: { wet: 1 },
  k16_drip: { wet: 1 },
  k16_vent: { wet: 1 },
  k16_brick: { wet: 0.7 },
  k16_door_planks: { wet: 0.4 },
  k16_porch: { wet: 1, puddles: 1, leaves: 0.35 },
  k16_moss: { wet: 1 },
  k16_galvanized: { wet: 1 },
  k16_curb: { wet: 1, leaves: 0.2 },
  k16_bench_wood: { wet: 1, leaves: 0.15 },
  k16_mat: { wet: 0.6 },
  k16_asphalt: { wet: 1, puddles: 1, leaves: 0.3 },
  k16_grass: { wet: 0.8, leaves: 1, grass: 1 },
};
const INTERIOR_ENV = 0.35;

const NOISE_GLSL = /* glsl */ `
float k16hash(vec2 p) { p = fract(p * vec2(123.34, 456.21)); p += dot(p, p + 45.32); return fract(p.x * p.y); }
float k16noise(vec2 p) {
  vec2 i = floor(p), f = fract(p);
  f = f * f * (3.0 - 2.0 * f);
  return mix(mix(k16hash(i), k16hash(i + vec2(1.0, 0.0)), f.x), mix(k16hash(i + vec2(0.0, 1.0)), k16hash(i + vec2(1.0, 1.0)), f.x), f.y);
}
float k16fbm(vec2 p) {
  float s = 0.0, a = 0.5;
  for (int i = 0; i < 5; i++) { s += a * k16noise(p); p = p * 2.03 + 7.1; a *= 0.5; }
  return s;
}
`;

const SURFACE_GLSL = /* glsl */ `
uniform float uK16Time;
uniform float uK16Rain;
uniform float uK16Wet;
uniform float uK16Puddles;
uniform float uK16Leaves;
uniform float uK16Grass;
varying vec3 vK16Pos;
varying vec3 vK16Nrm;
${NOISE_GLSL}
// one leaf per cell: an ellipse with a random angle, a random autumn colour
float k16Leaf(vec2 p, float scale, float density, inout vec3 col) {
  vec2 q = p * scale;
  vec2 c = floor(q);
  vec2 f = fract(q);
  vec2 ctr = vec2(k16hash(c + 3.1), k16hash(c + 7.7)) * 0.6 + 0.2;
  float a = k16hash(c + 11.3) * 6.2832;
  vec2 d = mat2(cos(a), -sin(a), sin(a), cos(a)) * (f - ctr);
  d.y *= 1.9;
  float m = step(1.0 - density, k16hash(c)) * (1.0 - smoothstep(0.16, 0.21, length(d)));
  float t = k16hash(c + 1.3);
  vec3 lc = t < 0.35 ? vec3(0.42, 0.11, 0.02) : t < 0.7 ? vec3(0.60, 0.34, 0.03) : t < 0.88 ? vec3(0.17, 0.07, 0.02) : vec3(0.52, 0.42, 0.06);
  col = mix(col, lc, m);
  return m;
}
`;

function patchSurface(material, cfg, time, rain) {
  material.envMapIntensity = 1.0;
  material.onBeforeCompile = (shader) => {
    Object.assign(shader.uniforms, {
      uK16Time: time,
      uK16Rain: rain,
      uK16Wet: { value: cfg.wet ?? 0 },
      uK16Puddles: { value: cfg.puddles ?? 0 },
      uK16Leaves: { value: cfg.leaves ?? 0 },
      uK16Grass: { value: cfg.grass ?? 0 },
    });
    shader.vertexShader = 'varying vec3 vK16Pos;\nvarying vec3 vK16Nrm;\n' + shader.vertexShader.replace(
      '#include <project_vertex>',
      '#include <project_vertex>\nvK16Pos = (modelMatrix * vec4(transformed, 1.0)).xyz;\nvK16Nrm = normalize(mat3(modelMatrix) * objectNormal);',
    );
    shader.fragmentShader = SURFACE_GLSL + shader.fragmentShader
      .replace('#include <roughnessmap_fragment>', /* glsl */ `#include <roughnessmap_fragment>
      vec3 k16P = vK16Pos;
      vec3 k16N = normalize(vK16Nrm);
      bool k16Out = k16P.x < ${BUILDING.x0.toFixed(2)} || k16P.x > ${BUILDING.x1.toFixed(2)} || k16P.z < ${BUILDING.z0.toFixed(2)} || k16P.z > ${BUILDING.z1.toFixed(2)} || k16P.y > ${BUILDING.roof.toFixed(2)};
      float k16Up = clamp(k16N.y, 0.0, 1.0);
      if (uK16Grass > 0.5) {
        // October lawn: tired olive green with straw-coloured patches
        float g = k16fbm(k16P.xz * 0.07);
        diffuseColor.rgb = mix(diffuseColor.rgb * vec3(0.74, 0.72, 0.46), vec3(0.20, 0.16, 0.055), smoothstep(0.32, 0.78, g) * 0.8);
      }
      float k16LeafMask = 0.0;
      if (uK16Leaves > 0.0 && k16Up > 0.7 && k16Out) {
        float dens = uK16Leaves * smoothstep(0.28, 0.8, k16fbm(k16P.xz * 0.11 + 3.0));
        k16LeafMask += k16Leaf(k16P.xz, 4.3, dens * 0.55, diffuseColor.rgb);
        k16LeafMask += k16Leaf(k16P.xz + 0.37, 7.1, dens * 0.45, diffuseColor.rgb);
      }
      float k16Wetness = 0.0;
      float k16Puddle = 0.0;
      if (k16Out && uK16Wet > 0.0) {
        // rain streaks below sills and joints, rising damp near the ground
        float vert = 1.0 - abs(k16N.y);
        float streak = smoothstep(0.55, 0.95, k16noise(vec2((k16P.x + k16P.z) * 5.5, k16P.y * 0.22))) * vert;
        float damp = 1.0 - smoothstep(-0.9, 0.45, k16P.y);
        k16Wetness = uK16Wet * clamp(0.42 + 0.58 * k16Up + 0.55 * streak + 0.6 * damp, 0.0, 1.0);
        diffuseColor.rgb *= 1.0 - 0.36 * k16Wetness;
        roughnessFactor = mix(roughnessFactor, roughnessFactor * 0.42, k16Wetness);
        if (uK16Puddles > 0.0 && k16Up > 0.95) {
          float pn = k16fbm(k16P.xz * 0.17) + 0.22 * k16noise(k16P.xz * 1.9);
          k16Puddle = smoothstep(0.64, 0.69, pn) * uK16Puddles * (1.0 - k16LeafMask * 0.7);
          roughnessFactor = mix(roughnessFactor, 0.025, k16Puddle);
        }
      }`)
      .replace('#include <metalnessmap_fragment>', /* glsl */ `#include <metalnessmap_fragment>
      // standing water: a mirror of the grey sky over a dark bottom (faked as a partly metallic grey)
      diffuseColor.rgb = mix(diffuseColor.rgb, vec3(0.3), k16Puddle);
      metalnessFactor = mix(metalnessFactor, 0.5, k16Puddle);`)
      .replace('#include <normal_fragment_begin>', '#include <normal_fragment_begin>\nvec3 k16GeomN = normal;')
      .replace('#include <normal_fragment_maps>', /* glsl */ `#include <normal_fragment_maps>
      if (k16Puddle > 0.0) {
        normal = normalize(mix(normal, k16GeomN, k16Puddle));
        // drizzle rings on standing water
        vec2 rp = k16P.xz * 2.6;
        vec2 rc = floor(rp);
        vec2 dv = fract(rp) - (vec2(k16hash(rc), k16hash(rc + 17.0)) * 0.6 + 0.2);
        float ph = fract(uK16Time * 0.9 + k16hash(rc + 5.0));
        float r = length(dv);
        float ring = sin((r - ph * 0.42) * 75.0) * (1.0 - ph) * (1.0 - smoothstep(0.0, 0.07, abs(r - ph * 0.42)));
        vec2 g = dv / max(r, 1e-4) * ring * 0.22 * k16Puddle * uK16Rain;
        normal = normalize(normal + (viewMatrix * vec4(g.x, 0.0, g.y, 0.0)).xyz);
      }`);
  };
  material.customProgramCacheKey = () => 'k16-autumn';
  material.needsUpdate = true;
}

function makeSky(sunDir, time) {
  const geo = new THREE.SphereGeometry(450, 48, 24);
  const mat = new THREE.ShaderMaterial({
    side: THREE.BackSide,
    depthWrite: false,
    fog: false,
    uniforms: {
      uTime: time,
      uSun: { value: sunDir.clone() },
      uZenith: { value: SKY_ZENITH },
      uHorizon: { value: SKY_HORIZON },
      uGround: { value: SKY_GROUND },
    },
    vertexShader: /* glsl */ `
      varying vec3 vDir;
      void main() {
        vDir = position;
        vec4 p = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
        gl_Position = p.xyww;
      }`,
    fragmentShader: /* glsl */ `
      uniform float uTime;
      uniform vec3 uSun, uZenith, uHorizon, uGround;
      varying vec3 vDir;
      ${NOISE_GLSL}
      void main() {
        vec3 d = normalize(vDir);
        float h = d.y;
        vec3 col = mix(uHorizon, uZenith, smoothstep(0.0, 0.55, h));
        // low stratocumulus deck drifting from the west
        vec2 uv = d.xz / (max(h, 0.0) + 0.12) * 1.6 + vec2(uTime * 0.012, uTime * 0.004);
        float c = k16fbm(uv);
        float c2 = k16fbm(uv * 2.7 + 11.0);
        float cover = smoothstep(0.3, 0.75, c) * smoothstep(0.0, 0.12, h);
        col = mix(col, col * vec3(0.80, 0.82, 0.85), cover);
        col = mix(col, col * 1.12, smoothstep(0.55, 0.9, c2) * cover * 0.6);
        // the sun only as a brighter patch through thin cloud
        float s = max(dot(d, uSun), 0.0);
        float thin = 1.0 - 0.85 * smoothstep(0.35, 0.8, c);
        col += vec3(1.0, 0.86, 0.66) * (pow(s, 6.0) * 0.18 + pow(s, 64.0) * 0.35 + pow(s, 900.0) * 1.5 * thin) * thin;
        if (h < 0.0) col = mix(uHorizon, uGround, smoothstep(0.0, -0.25, h));
        gl_FragColor = vec4(col, 1.0);
      }`,
  });
  const sky = new THREE.Mesh(geo, mat);
  sky.frustumCulled = false;
  sky.renderOrder = -10;
  return sky;
}

function makeDrizzle(time) {
  const N = 9000;
  const BOX = new THREE.Vector3(46, 22, 46);
  const offsets = new Float32Array(N * 2 * 3);
  const ends = new Float32Array(N * 2);
  for (let i = 0; i < N; i++) {
    const x = Math.random(), y = Math.random(), z = Math.random();
    offsets.set([x, y, z, x, y, z], i * 6);
    ends[i * 2 + 1] = 1;
  }
  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.BufferAttribute(offsets, 3));
  geo.setAttribute('aEnd', new THREE.BufferAttribute(ends, 1));
  const mat = new THREE.ShaderMaterial({
    transparent: true,
    depthWrite: false,
    uniforms: { uTime: time, uCam: { value: new THREE.Vector3() }, uBox: { value: BOX }, uFog: { value: SKY_HORIZON } },
    vertexShader: /* glsl */ `
      uniform float uTime;
      uniform vec3 uCam, uBox;
      attribute float aEnd;
      varying float vA;
      void main() {
        vec3 vel = vec3(0.9, -6.5, 0.5);                 // drizzle with a light south-west wind
        vec3 base = uCam - uBox * 0.5;
        vec3 p = base + mod(position * uBox + vel * uTime - base, uBox);
        p -= vel * 0.035 * aEnd;
        // dry under the roof
        bool inside = p.x > -0.2 && p.x < 64.2 && p.z > -0.2 && p.z < 10.0 && p.y < 15.7;
        vec4 mv = modelViewMatrix * vec4(p, 1.0);
        vA = inside ? 0.0 : 0.22 * (1.0 - smoothstep(5.0, 22.0, -mv.z));
        gl_Position = projectionMatrix * mv;
        if (inside) gl_Position = vec4(2.0, 2.0, 2.0, 1.0);
      }`,
    fragmentShader: /* glsl */ `
      uniform vec3 uFog;
      varying float vA;
      void main() { gl_FragColor = vec4(uFog * 1.15, vA); }`,
  });
  const lines = new THREE.LineSegments(geo, mat);
  lines.frustumCulled = false;
  lines.renderOrder = 5;
  return lines;
}

const GradeShader = {
  uniforms: { tDiffuse: { value: null }, uTime: { value: 0 }, uRes: { value: new THREE.Vector2(1, 1) } },
  vertexShader: /* glsl */ `varying vec2 vUv; void main() { vUv = uv; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }`,
  fragmentShader: /* glsl */ `
    uniform sampler2D tDiffuse;
    uniform float uTime;
    uniform vec2 uRes;
    varying vec2 vUv;
    float h(vec2 p) { return fract(sin(dot(p, vec2(12.9898, 78.233))) * 43758.5453); }
    void main() {
      vec3 c = texture2D(tDiffuse, vUv).rgb;
      float l = dot(c, vec3(0.2126, 0.7152, 0.0722));
      c = mix(vec3(l), c, 0.8);                                   // muted October colour
      c *= mix(vec3(0.93, 0.98, 1.05), vec3(1.03, 1.0, 0.95), smoothstep(0.02, 0.5, l));   // cool shadows, warmer lights
      c = mix(c, vec3(l) * vec3(0.98, 1.0, 1.02), 0.04);
      float v = length((vUv - 0.5) * vec2(uRes.x / uRes.y, 1.0));
      c *= mix(1.0, 0.8, smoothstep(0.45, 1.05, v));                // vignette
      c += (h(vUv * uRes + fract(uTime) * 91.7) - 0.5) * 0.012 * (0.4 + l);   // film grain
      gl_FragColor = vec4(c, 1.0);
    }`,
};

/**
 * `fpCamera` draws the first-person arms and weapon (objects on layer `fpLayer`) after the world, on a cleared depth
 * buffer: they never cut into a near wall. The lights shine on both layers; sky and drizzle stay on layer 0.
 */
export function setupAutumn(renderer, scene, camera, fpCamera, fpLayer) {
  const time = { value: 0 };
  const rain = { value: 1 };
  renderer.toneMapping = THREE.AgXToneMapping;
  renderer.toneMappingExposure = 1.15;

  const sunDir = new THREE.Vector3(Math.sin(SUN_AZIMUTH) * Math.cos(SUN_ELEVATION), Math.sin(SUN_ELEVATION), -Math.cos(SUN_AZIMUTH) * Math.cos(SUN_ELEVATION));
  scene.background = SKY_HORIZON.clone();
  scene.fog = new THREE.FogExp2(SKY_HORIZON.getHex(), FOG_DENSITY);

  const sky = makeSky(sunDir, time);
  scene.add(sky);

  // image-based light from the overcast sky: wet surfaces and glass reflect it
  const envScene = new THREE.Scene();
  envScene.add(makeSky(sunDir, { value: 0 }));
  const pmrem = new THREE.PMREMGenerator(renderer);
  scene.environment = pmrem.fromScene(envScene, 0.02, 0.1, 1000).texture;
  scene.environmentIntensity = 1.0;
  pmrem.dispose();

  const hemi = new THREE.HemisphereLight(0xa9b3ba, 0x5f584a, 0.9);
  const ambient = new THREE.AmbientLight(0xc8d0d6, 0.22);
  scene.add(hemi, ambient);
  const sun = new THREE.DirectionalLight(0xf1dfc2, 1.1);
  for (const l of [hemi, ambient, sun]) l.layers.enable(fpLayer);
  const center = new THREE.Vector3(32, 0, 4.9);
  sun.position.copy(center).addScaledVector(sunDir, 110);
  sun.target.position.copy(center);
  sun.castShadow = true;
  sun.shadow.mapSize.set(4096, 4096);
  Object.assign(sun.shadow.camera, { left: -62, right: 62, top: 34, bottom: -34, near: 20, far: 230 });
  sun.shadow.bias = -0.0005;
  sun.shadow.normalBias = 0.04;
  sun.shadow.radius = 4;            // soft edges under thin cloud
  scene.add(sun, sun.target);

  const drizzle = makeDrizzle(time);
  scene.add(drizzle);

  const target = new THREE.WebGLRenderTarget(1, 1, { type: THREE.HalfFloatType, samples: 4 });
  const composer = new EffectComposer(renderer, target);
  composer.addPass(new RenderPass(scene, camera));
  const fpPass = new RenderPass(scene, fpCamera);
  fpPass.clear = false;
  fpPass.clearDepth = true;
  // the world is already in the buffer: the arms are drawn without the background
  const renderWorld = fpPass.render.bind(fpPass);
  fpPass.render = (...args) => {
    const bg = scene.background;
    scene.background = null;
    renderWorld(...args);
    scene.background = bg;
  };
  composer.addPass(fpPass);
  const grade = new ShaderPass(GradeShader);
  composer.addPass(grade);
  composer.addPass(new OutputPass());

  const resize = () => {
    composer.setPixelRatio(renderer.getPixelRatio());
    composer.setSize(innerWidth, innerHeight);
    renderer.getDrawingBufferSize(grade.uniforms.uRes.value);
  };
  resize();

  return {
    /** Weather layers on the exterior materials of the loaded building. */
    patch(root) {
      const done = new Set();
      root.traverse((o) => {
        if (!o.isMesh) return;
        for (const m of Array.isArray(o.material) ? o.material : [o.material]) {
          if (done.has(m)) continue;
          done.add(m);
          const cfg = WEATHER[m.name];
          if (cfg) patchSurface(m, cfg, time, rain);
          else m.envMapIntensity = /glass/.test(m.name) ? 1.0 : INTERIOR_ENV;
        }
      });
    },
    update(dt) {
      time.value += dt;
      grade.uniforms.uTime.value = time.value;
      sky.position.copy(camera.position);
      drizzle.material.uniforms.uCam.value.copy(camera.position);
    },
    toggleRain() {
      drizzle.visible = !drizzle.visible;
      rain.value = drizzle.visible ? 1 : 0;
      return drizzle.visible;
    },
    render() { composer.render(); },
    resize,
  };
}
