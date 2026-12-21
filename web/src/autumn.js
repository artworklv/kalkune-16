import * as THREE from 'three';
import { EffectComposer } from 'three/addons/postprocessing/EffectComposer.js';
import { RenderPass } from 'three/addons/postprocessing/RenderPass.js';
import { ShaderPass } from 'three/addons/postprocessing/ShaderPass.js';
import { OutputPass } from 'three/addons/postprocessing/OutputPass.js';
import { GTAOPass } from 'three/addons/postprocessing/GTAOPass.js';
import { GTAOBlendShader } from 'three/addons/shaders/GTAOShader.js';
import { CopyShader } from 'three/addons/shaders/CopyShader.js';
import { createScope } from './scope.js';
import { UnrealBloomPass } from 'three/addons/postprocessing/UnrealBloomPass.js';

// Late October in Latgale (Kalkūni, 55.9° N), +6 °C: yellowed grass and fallen leaves. The clock and the weather
// come from the game server (`setEnv`); without a server the clock starts at 14:30 with drizzle and runs alone.
// The PDF textures stay as they are: wetness, stains and leaves are layered on top in the shaders.

const { degToRad: rad, lerp, smoothstep } = THREE.MathUtils;

/** The kinds of weather; the index is `weather` of the server. `sun` and `hemi` are light intensities by day. */
export const WEATHERS = [
  { id: 'clear', ru: 'ясно', cover: 0.10, sun: 2.2, hemi: 0.75, fog: 0.0030, rain: 0, snow: 0, wet: 0.15 },
  { id: 'cloudy', ru: 'облачно', cover: 0.50, sun: 1.6, hemi: 0.85, fog: 0.0045, rain: 0, snow: 0, wet: 0.20 },
  { id: 'overcast', ru: 'пасмурно', cover: 0.92, sun: 1.1, hemi: 0.90, fog: 0.0075, rain: 0, snow: 0, wet: 0.35 },
  { id: 'drizzle', ru: 'морось', cover: 0.92, sun: 1.1, hemi: 0.90, fog: 0.0105, rain: 0.35, snow: 0, wet: 1 },
  { id: 'rain', ru: 'дождь', cover: 1.00, sun: 0.5, hemi: 0.75, fog: 0.0160, rain: 1, snow: 0, wet: 1 },
  { id: 'fog', ru: 'туман', cover: 0.85, sun: 0.45, hemi: 0.85, fog: 0.0500, rain: 0, snow: 0, wet: 0.6 },
  { id: 'sleet', ru: 'мокрый снег', cover: 1.00, sun: 0.6, hemi: 0.85, fog: 0.0180, rain: 0.25, snow: 1, wet: 1 },
];
const FIELDS = ['cover', 'sun', 'hemi', 'fog', 'rain', 'snow', 'wet'];
const START_HOUR = 14.5, DAY_RATE = 1 / 60, START_WEATHER = 3;    // as the server (src/game.rs)
const BLEND_S = 20;         // real seconds from one weather to the next
const WET_S = 20, DRY_S = 180;

// The path of the sun: latitude 55.9°, declination -12.5° (late October), noon at 12:00. The azimuth offset turns
// the path so that the sun of 14:30 is 40° from the entrance side (-z) toward +x, 15° high. The moon uses the same
// path with its own declination, 12.6 h later.
const LATITUDE = rad(55.9), SUN_DECL = rad(-12.5), MOON_DECL = rad(15), MOON_LAG_H = 12.6, AZIMUTH_OFFSET = rad(2.1);
/** Direction to the sun (or the moon) at `hour` into `dir`. Returns the elevation (rad). */
function celestial(hour, decl, dir) {
  const H = (hour - 12) * Math.PI / 12;
  const sinEl = Math.sin(LATITUDE) * Math.sin(decl) + Math.cos(LATITUDE) * Math.cos(decl) * Math.cos(H);
  const az = Math.atan2(Math.sin(H), Math.cos(H) * Math.sin(LATITUDE) - Math.tan(decl) * Math.cos(LATITUDE)) + AZIMUTH_OFFSET;
  const c = Math.sqrt(1 - sinEl * sinEl);
  dir.set(Math.sin(az) * c, sinEl, -Math.cos(az) * c);
  return Math.asin(sinEl);
}

// Sky colours: clear and overcast, day and night.
const SKY = {
  dayClear: [new THREE.Color(0x3b6ea8), new THREE.Color(0xa7c3dc)],      // zenith, horizon
  dayOver: [new THREE.Color(0x737f88), new THREE.Color(0xa9b0b3)],
  nightClear: [new THREE.Color(0x04070d), new THREE.Color(0x0a111c)],
  nightOver: [new THREE.Color(0x090b0f), new THREE.Color(0x14161a)],
};
const GROUND_DAY = new THREE.Color(0x6d6a5f), GROUND_NIGHT = new THREE.Color(0x060606);
const HEMI_OVER = new THREE.Color(0xa9b3ba), HEMI_GROUND = new THREE.Color(0x5f584a);
const SUN_LOW = new THREE.Color(0xff9a5a), SUN_HIGH = new THREE.Color(0xf1dfc2), MOON = new THREE.Color(0x9db4d8);

// Dry places: under the roof of a house no rain falls and no surface is wet. A place is a rectangle (x0, z0, x1, z1)
// and the height of its roof. The first place is house 16; `addDry` adds the rectangles of houses 18, 14 and 22 and of
// the water tower (k16_meta.json).
// House 20 is the first place in the frame of house 20: `uK20Dry` = its game point (x, z) and the cosine and the sine
// of its turn (house20.js), `uK20DryUp` = the height of its 1st floor. Before the model is loaded this point is far away.
const DRY_MAX = 32;
const DRY = {
  uK16Dry: { value: Array.from({ length: DRY_MAX }, () => new THREE.Vector4()) },
  uK16DryTop: { value: new Array(DRY_MAX).fill(0) },
  uK16DryCount: { value: 1 },
  uK20Dry: { value: new THREE.Vector4(1e6, 1e6, 1, 0) },
  uK20DryUp: { value: 0 },
};
DRY.uK16Dry.value[0].set(-0.1, -0.1, 64.1, 9.9);
DRY.uK16DryTop.value[0] = 15.25;
// `pad` (m) makes each rectangle wider, `up` (m) lifts each roof.
const DRY_GLSL = /* glsl */ `
uniform vec4 uK16Dry[${DRY_MAX}];
uniform float uK16DryTop[${DRY_MAX}];
uniform int uK16DryCount;
uniform vec4 uK20Dry;
uniform float uK20DryUp;
bool k16Dry(vec3 p, float pad, float up) {
  for (int i = 0; i < ${DRY_MAX}; i++) {
    if (i >= uK16DryCount) break;
    vec4 b = uK16Dry[i];
    if (p.x > b.x - pad && p.x < b.z + pad && p.z > b.y - pad && p.z < b.w + pad && p.y < uK16DryTop[i] + up) return true;
  }
  vec2 d = p.xz - uK20Dry.xy;
  vec2 q = vec2(d.x * uK20Dry.z - d.y * uK20Dry.w, d.x * uK20Dry.w + d.y * uK20Dry.z);
  vec4 b = uK16Dry[0];
  return q.x > b.x - pad && q.x < b.z + pad && q.y > b.y - pad && q.y < b.w + pad && p.y < uK16DryTop[0] + uK20DryUp + up;
}
`;
// `places` = { rects, roof } each: `rects` = [x0, z0, x1, z1] each, with the outer wall faces on their edges; `roof` =
// the height of the roof surface above them. An edge moves in by 6 cm, so that the wall face on it is wet. An edge
// that one other rectangle covers moves out instead: no wet strip between the two. `frame20` = the frame of house 20
// (house20.js).
function addDry(places, frame20) {
  DRY.uK20Dry.value.set(frame20.x, frame20.z, frame20.cos, frame20.sin);
  DRY.uK20DryUp.value = frame20.y;
  const M = 0.06, EPS = 0.01;
  const rects = places.flatMap((p) => p.rects);
  const covered = (self, x0, z0, x1, z1) => rects.some((r) => r !== self && r[0] <= x0 + EPS && r[2] >= x1 - EPS && r[1] <= z0 + EPS && r[3] >= z1 - EPS);
  let n = 1;
  for (const place of places) {
    for (const r of place.rects) {
      const [x0, z0, x1, z1] = r;
      const move = (...strip) => (covered(r, ...strip) ? -2 * M : M);     // `strip` = the line 6 cm beyond the edge
      DRY.uK16Dry.value[n].set(
        x0 + move(x0 - M, z0, x0 - M, z1), z0 + move(x0, z0 - M, x1, z0 - M),
        x1 - move(x1 + M, z0, x1 + M, z1), z1 - move(x0, z1 + M, x1, z1 + M));
      DRY.uK16DryTop.value[n++] = place.roof - 0.05;
    }
  }
  DRY.uK16DryCount.value = n;
}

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
  k16_planter: { wet: 1 },
  k16_leaf: { wet: 0.8 },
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
  k16_dirt: { wet: 1, puddles: 1, leaves: 0.4 },
  // house 18
  k16_k18_brick: { wet: 0.7 },
  k16_k18_door: { wet: 0.4 },
  k16_k18_panel: { wet: 1 },
  k16_k18_infill: { wet: 0.8 },
  k16_k18_shield: { wet: 0.8 },
  k16_k18_gutter: { wet: 1 },
  // house 14
  k16_k14_brick: { wet: 0.7 },
  k16_k14_door: { wet: 0.4 },
  k16_k14_panel: { wet: 1 },
  k16_k14_infill: { wet: 0.8 },
  k16_k14_side: { wet: 0.8 },
  k16_k14_base: { wet: 1 },
  // house 22
  k16_k22_silicate: { wet: 0.7 },
  k16_k22_rainbrick: { wet: 0.7 },
  k16_k22_stone: { wet: 0.8 },
  k16_k22_cast: { wet: 0.9 },
  k16_k22_foundation: { wet: 1 },
  k16_k22_closure: { wet: 0.8 },
  k16_k22_bitumen: { wet: 1, puddles: 1 },
  // the water tower of Randene
  k16_wt_concrete: { wet: 1 },
  k16_wt_tank: { wet: 1 },
  k16_wt_tank_low: { wet: 1 },
  k16_wt_rust: { wet: 1 },
  k16_wt_booth: { wet: 1 },
  k16_wt_roof: { wet: 1 },
  k16_wt_door: { wet: 0.8 },
  k16_wt_red: { wet: 0.8 },
  k16_wt_white: { wet: 0.8 },
};
const INTERIOR_ENV = 0.35;

// Interior finishes and other textures without a normal map: relief from their colour map (graphics option "bump").
const BUMP = {
  k16_plaster: 1.5, k16_ceiling: 1, k16_whitewash: 1.5, k16_wallpaper: 2, k16_wallpaper_hall: 2, k16_kitchen_paint: 1,
  k16_stairpaint: 1.5, k16_tile_wall: 6, k16_tile_floor: 6, k16_kitchen_floor: 3, k16_terrazzo: 1.5, k16_linoleum: 1,
  k16_parquet: 4, k16_boards: 4, k16_roof: 2, k16_insulation: 3,
};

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
uniform float uK16WetAll;
uniform float uK16Wet;
uniform float uK16Puddles;
uniform float uK16Leaves;
uniform float uK16Grass;
varying vec3 vK16Pos;
varying vec3 vK16Nrm;
${NOISE_GLSL}
${DRY_GLSL}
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

function patchSurface(material, cfg, time, rain, wetAll) {
  material.envMapIntensity = 1.0;
  material.onBeforeCompile = (shader) => {
    Object.assign(shader.uniforms, {
      uK16Time: time,
      uK16Rain: rain,
      uK16WetAll: wetAll,
      uK16Wet: { value: cfg.wet ?? 0 },
      uK16Puddles: { value: cfg.puddles ?? 0 },
      uK16Leaves: { value: cfg.leaves ?? 0 },
      uK16Grass: { value: cfg.grass ?? 0 },
      ...DRY,
    });
    shader.vertexShader = 'varying vec3 vK16Pos;\nvarying vec3 vK16Nrm;\n' + shader.vertexShader.replace(
      '#include <project_vertex>',
      '#include <project_vertex>\nvK16Pos = (modelMatrix * vec4(transformed, 1.0)).xyz;\nvK16Nrm = normalize(mat3(modelMatrix) * objectNormal);',
    );
    shader.fragmentShader = SURFACE_GLSL + shader.fragmentShader
      .replace('#include <roughnessmap_fragment>', /* glsl */ `#include <roughnessmap_fragment>
      vec3 k16P = vK16Pos;
      vec3 k16N = normalize(vK16Nrm);
      bool k16Out = !k16Dry(k16P, 0.0, 0.0);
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
        k16Wetness = uK16Wet * uK16WetAll * clamp(0.42 + 0.58 * k16Up + 0.55 * streak + 0.6 * damp, 0.0, 1.0);
        diffuseColor.rgb *= 1.0 - 0.36 * k16Wetness;
        roughnessFactor = mix(roughnessFactor, roughnessFactor * 0.42, k16Wetness);
        if (uK16Puddles > 0.0 && k16Up > 0.95) {
          float pn = k16fbm(k16P.xz * 0.17) + 0.22 * k16noise(k16P.xz * 1.9);
          k16Puddle = smoothstep(0.64, 0.69, pn) * uK16Puddles * (1.0 - k16LeafMask * 0.7) * smoothstep(0.3, 0.8, uK16WetAll);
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

// `shared` = the uniforms that the sky of the scene and the sky of the environment map share.
function makeSky(time, shared) {
  const geo = new THREE.SphereGeometry(450, 48, 24);
  const mat = new THREE.ShaderMaterial({
    side: THREE.BackSide,
    depthWrite: false,
    fog: false,
    uniforms: { uTime: time, ...shared },
    vertexShader: /* glsl */ `
      varying vec3 vDir;
      void main() {
        vDir = position;
        vec4 p = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
        gl_Position = p.xyww;
      }`,
    fragmentShader: /* glsl */ `
      uniform float uTime, uCover, uNight, uDusk;
      uniform vec3 uSun, uMoon, uZenith, uHorizon, uGround;
      varying vec3 vDir;
      ${NOISE_GLSL}
      void main() {
        vec3 d = normalize(vDir);
        float h = d.y;
        vec3 col = mix(uHorizon, uZenith, smoothstep(0.0, 0.55, h));
        // the band of the sunset above the place of the sun
        vec2 toSun = normalize(uSun.xz + 1e-5);
        col += vec3(1.0, 0.54, 0.235) * uDusk * (1.0 - 0.8 * uCover) * pow(max(dot(normalize(d.xz + 1e-5), toSun), 0.0), 3.0) * (1.0 - smoothstep(0.0, 0.35, h));
        // low stratocumulus drifting from the west: single clouds in a clear sky, a closed deck in an overcast sky
        vec2 uv = d.xz / (max(h, 0.0) + 0.12) * 1.6 + vec2(uTime * 0.012, uTime * 0.004);
        float c = k16fbm(uv);
        float c2 = k16fbm(uv * 2.7 + 11.0);
        float lo = 0.75 - 0.49 * uCover;
        float cover = smoothstep(lo, lo + 0.45, c) * smoothstep(0.0, 0.12, h);
        vec3 lit = mix(uHorizon * 1.7 + 0.01, vec3(0.96, 0.95, 0.93), 1.0 - uNight);
        float clear = 1.0 - cover;
        // stars and the moon between the clouds
        float star = step(0.9985, k16hash(floor(d.xz / (h + 0.4) * 300.0))) * step(0.0, h);
        col += vec3(0.75, 0.8, 0.9) * star * uNight * clear;
        col += vec3(1.5, 1.52, 1.6) * smoothstep(0.9996, 0.9998, dot(d, uMoon)) * uNight * clear;
        col = mix(col, mix(lit, col * vec3(0.80, 0.82, 0.85), uCover), cover);
        col = mix(col, col * 1.12, smoothstep(0.55, 0.9, c2) * cover * 0.6);
        // the sun: a brighter patch through thin cloud, a disc in a clear sky
        float s = max(dot(d, uSun), 0.0);
        float thin = 1.0 - 0.85 * smoothstep(lo + 0.05, lo + 0.5, c);
        col += vec3(1.0, 0.86, 0.66) * (pow(s, 6.0) * 0.18 + pow(s, 64.0) * 0.35 + pow(s, 900.0) * 1.5 * thin) * thin * (1.0 - uNight);
        if (h < 0.0) col = mix(uHorizon, uGround, smoothstep(0.0, -0.25, h));
        gl_FragColor = vec4(col, 1.0);
      }`,
  });
  const sky = new THREE.Mesh(geo, mat);
  sky.frustumCulled = false;
  sky.renderOrder = -10;
  return sky;
}

// Rain streaks and snow flakes in a box round the camera. `u` = { uFog, uLight } of setupAutumn.
const DROPS = 16000;
function makePrecipitation(u) {
  const N = DROPS;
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
    uniforms: {
      uCam: { value: new THREE.Vector3() }, uBox: { value: BOX }, uFog: u.uFog, uLight: u.uLight, ...DRY,
      uFall: { value: new THREE.Vector3() },      // the way that the drops fell since the start (the speed changes with the weather)
      uVel: { value: new THREE.Vector3() }, uLen: { value: 0 }, uAlpha: { value: 0 }, uSnow: { value: 0 },
    },
    vertexShader: /* glsl */ `
      uniform vec3 uCam, uBox, uFall, uVel;
      uniform float uLen, uAlpha;
      attribute float aEnd;
      varying float vA;
      ${DRY_GLSL}
      void main() {
        vec3 base = uCam - uBox * 0.5;
        vec3 p = base + mod(position * uBox + uFall - base, uBox);
        p -= uVel * uLen * aEnd;
        // dry under the roof
        bool inside = k16Dry(p, 0.1, 0.45);
        vec4 mv = modelViewMatrix * vec4(p, 1.0);
        vA = inside ? 0.0 : uAlpha * (1.0 - smoothstep(5.0, 22.0, -mv.z));
        gl_Position = projectionMatrix * mv;
        if (inside) gl_Position = vec4(2.0, 2.0, 2.0, 1.0);
      }`,
    fragmentShader: /* glsl */ `
      uniform vec3 uFog, uLight;
      uniform float uSnow;
      varying float vA;
      void main() { gl_FragColor = vec4(mix(uFog * 1.15, uLight, uSnow), vA); }`,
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

// Light shafts from the low sun: the sky pixels (depth 1) on the way from the pixel to the sun, decaying. The output is
// the shafts only: the blending adds them to the picture.
const RaysShader = {
  uniforms: {
    tDepth: { value: null }, uSun: { value: new THREE.Vector2(0.5, 0.5) }, uAspect: { value: 1 },
    uStrength: { value: 0 }, uColor: { value: new THREE.Color(1.0, 0.88, 0.7).multiplyScalar(0.8) },
  },
  fragmentShader: /* glsl */ `
    uniform sampler2D tDepth;
    uniform vec2 uSun;
    uniform float uAspect;
    uniform float uStrength;
    uniform vec3 uColor;
    varying vec2 vUv;
    void main() {
      vec2 delta = (uSun - vUv) / 40.0;
      float jitter = fract(52.9829189 * fract(dot(gl_FragCoord.xy, vec2(0.06711056, 0.00583715))));
      vec2 uv = vUv + delta * jitter;
      float acc = 0.0, w = 1.0;
      for (int i = 0; i < 40; i++) {
        if (uv.x >= 0.0 && uv.x <= 1.0 && uv.y >= 0.0 && uv.y <= 1.0) acc += step(0.99999, texture2D(tDepth, uv).x) * w;
        w *= 0.965;
        uv += delta;
      }
      float fall = 1.0 - smoothstep(0.0, 0.9, length((vUv - uSun) * vec2(uAspect, 1.0)));
      gl_FragColor = vec4(uColor * acc / 40.0 * uStrength * fall, 0.0);
    }`,
};

// The eye focuses on the sights: the edge of the view blurs (12 golden-angle taps).
const AimBlurShader = {
  uniforms: {
    tDiffuse: { value: null }, uAmount: { value: 0 }, uInner: { value: 0.1 }, uOuter: { value: 0.4 }, uAspect: { value: 1 },
    uRes: { value: new THREE.Vector2(1, 1) },
  },
  vertexShader: /* glsl */ `varying vec2 vUv; void main() { vUv = uv; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }`,
  fragmentShader: /* glsl */ `
    uniform sampler2D tDiffuse;
    uniform float uAmount;
    uniform float uInner;
    uniform float uOuter;
    uniform float uAspect;
    uniform vec2 uRes;
    varying vec2 vUv;
    void main() {
      vec4 c0 = texture2D(tDiffuse, vUv);
      float k = uAmount * smoothstep(uInner, uOuter, length((vUv - 0.5) * vec2(uAspect, 1.0)));
      if (k < 0.01) { gl_FragColor = c0; return; }
      vec3 acc = c0.rgb;
      float r = k * 8.0;
      for (int i = 0; i < 12; i++) {
        float a = float(i) * 2.39996;
        float rr = r * sqrt((float(i) + 0.5) / 12.0);
        acc += texture2D(tDiffuse, vUv + vec2(cos(a), sin(a)) * rr / uRes).rgb;
      }
      gl_FragColor = vec4(acc / 13.0, c0.a);
    }`,
};

/**
 * `fpCamera` draws the first-person arms and weapon (objects on layer `fpLayer`) after the world, on a cleared depth
 * buffer: they never cut into a near wall. The lights shine on both layers; sky and drizzle stay on layer 0.
 * The world and the arms have MSAA in one buffer; the ambient occlusion (half size) and the light shafts come from the
 * world depth and are full-screen quads of the arms pass, drawn before the arms. Post-processing after that: the blur
 * of the view edge in the sights, bloom, the colour grade. `setGraphics` switches the options; the SVD scope draws first.
 */
export function setupAutumn(renderer, scene, camera, fpCamera, fpLayer) {
  const time = { value: 0 };
  const rain = { value: 0 };          // rings on the puddles
  const wetAll = { value: WEATHERS[START_WEATHER].wet };
  const light = { value: new THREE.Color(1, 1, 1) };      // the daylight on particles (fx.js, destruction.js)
  renderer.toneMapping = THREE.AgXToneMapping;

  // ---- clock and weather
  const base = { hour: START_HOUR, t: performance.now() / 1000, rate: DAY_RATE };
  const W = { ...WEATHERS[START_WEATHER] }, from = { ...W };     // the weather now (blended), and at the start of the blend
  let goal = START_WEATHER, blendStart = -Infinity, blendK = 1, first = true, lastNow = base.t;
  const absHour = (now) => base.hour + (now - base.t) * base.rate;
  const st = { abs: START_HOUR, hour: START_HOUR, clock: '', weather: '', ru: '', day: 1, sunEl: 0, rain: 0, wet: 1 };
  let clockMinute = -1;

  const sunDir = new THREE.Vector3(), moonDir = new THREE.Vector3(), shadowDir = new THREE.Vector3();
  const zenith = new THREE.Color(), horizon = new THREE.Color(), ground = new THREE.Color(), _c = new THREE.Color();
  const skyU = {
    uSun: { value: sunDir }, uMoon: { value: moonDir }, uZenith: { value: zenith }, uHorizon: { value: horizon }, uGround: { value: ground },
    uCover: { value: 0 }, uNight: { value: 0 }, uDusk: { value: 0 },
  };
  scene.background = horizon;
  scene.fog = new THREE.FogExp2(0, 0);
  scene.fog.color = horizon;

  const sky = makeSky(time, skyU);
  scene.add(sky);

  // image-based light from the sky: wet surfaces and glass reflect it. It is made again when the sky changes.
  const envScene = new THREE.Scene();
  envScene.add(makeSky({ value: 0 }, skyU));
  const pmrem = new THREE.PMREMGenerator(renderer);
  const env = { target: null, day: -1, k: -1, t: -Infinity };
  scene.environmentIntensity = 1.0;

  const hemi = new THREE.HemisphereLight(0xa9b3ba, 0x5f584a, 0.9);
  const ambient = new THREE.AmbientLight(0xc8d0d6, 0.22);
  scene.add(hemi, ambient);
  // one directional light: the sun by day, the moon by night
  const sun = new THREE.DirectionalLight(0xf1dfc2, 1.1);
  for (const l of [hemi, ambient, sun]) l.layers.enable(fpLayer);
  // the light looks at the middle of the regions near the camera (`fitShadow`): no corner of a region that is on is
  // more than 134 m from this point
  const center = new THREE.Vector3(55, 0, 20);
  const SUN_DIST = 160;             // from `center` to the light: more than the way to the farthest corner + `near`
  sun.target.position.copy(center);
  sun.castShadow = true;
  sun.shadow.mapSize.set(4096, 4096);
  Object.assign(sun.shadow.camera, { near: 20, far: 300 });
  sun.shadow.bias = -0.0004;
  sun.shadow.normalBias = 0.04;
  sun.shadow.radius = 4;            // soft edges under thin cloud
  // The map is drawn again only when the light moved by 0.4° (here) or the scene changed (lights.js).
  sun.shadow.autoUpdate = false;
  // layers 0 and 31: the shadow map does not depend on the camera that draws (main view, scope)
  sun.shadow.camera.layers.enable(31);
  scene.add(sun, sun.target);

  const drops = makePrecipitation({ uFog: skyU.uHorizon, uLight: light });
  const dropU = drops.material.uniforms;
  scene.add(drops);

  // Fits the shadow camera to the houses near the camera, seen along the light. Each house with its yard is a region:
  // a box from the ground (y -3) to above the roof (y 17). The shadow map is drawn in each frame: a house farther
  // than SHADOW_ON from the camera is not in it (0.4 million triangles for house 20), and the houses near the camera
  // get smaller texels. A region goes off again at SHADOW_OFF, so that a player at the limit sees no flicker.
  // `dir` = the direction to the light; the axes of the shadow camera are x = up × dir and y = dir × x.
  const SHADOW_ON = 80, SHADOW_OFF = 95;
  // `corner(a, b)` = the game point (x, z) of the corner a, b (0 or 1); `dist(p)` = from a point to the box on the ground;
  // `dy` lifts the box (house 20), `top` = its top above y 0 (the water tower)
  const shadowRegion = (corner, dist, dy = 0, top = 17) => {
    const pts = [];
    for (let i = 0; i < 8; i++) {
      const [x, z] = corner(i & 1, i >> 2);
      pts.push(new THREE.Vector3(x, (i & 2 ? top : -3) + dy, z));
    }
    return { pts, dist, on: true };
  };
  const shadowBox = (x0, z0, x1, z1, top = 17) => shadowRegion((a, b) => [a ? x1 : x0, b ? z1 : z0],
    (p) => Math.hypot(Math.max(x0 - p.x, 0, p.x - x1), Math.max(z0 - p.z, 0, p.z - z1)), 0, top);
  // house 16, house 18, house 14 with its road
  const shadowRegions = [shadowBox(-14, -14, 78, 24), shadowBox(70, -14, 114, 78), shadowBox(-30, -82, 8, -8)];
  const fixed = shadowRegions.length;
  const _sx = new THREE.Vector3(), _sy = new THREE.Vector3(), _sp = new THREE.Vector3();
  // the middle of the regions that are on: the light looks at it (the water tower is 190 m from the houses)
  function recenter() {
    let x0 = Infinity, z0 = Infinity, x1 = -Infinity, z1 = -Infinity;
    for (const r of shadowRegions) {
      if (!r.on) continue;
      for (const p of r.pts) {
        x0 = Math.min(x0, p.x); x1 = Math.max(x1, p.x);
        z0 = Math.min(z0, p.z); z1 = Math.max(z1, p.z);
      }
    }
    center.set((x0 + x1) / 2, 0, (z0 + z1) / 2);
    sun.target.position.copy(center);
    sun.target.updateMatrixWorld();
  }
  function fitShadow(dir) {
    let nearest = null, least = Infinity, any = false, changed = false;
    for (const r of shadowRegions) {
      const d = r.dist(camera.position), on = d < (r.on ? SHADOW_OFF : SHADOW_ON);
      if (on !== r.on) changed = sun.shadow.needsUpdate = true;      // other bounds: the map of the old bounds is wrong
      r.on = on;
      any ||= on;
      if (d < least) {
        least = d;
        nearest = r;
      }
    }
    if (!any) {
      changed ||= !nearest.on;
      nearest.on = true;
    }
    if (changed) recenter();
    const cam = sun.shadow.camera;
    _sx.set(dir.z, 0, -dir.x).normalize();
    _sy.crossVectors(dir, _sx);
    cam.left = cam.bottom = Infinity;
    cam.right = cam.top = -Infinity;
    for (const r of shadowRegions) {
      if (!r.on) continue;
      for (const q of r.pts) {
        const p = _sp.subVectors(q, center);
        const x = p.dot(_sx), y = p.dot(_sy);
        cam.left = Math.min(cam.left, x);
        cam.right = Math.max(cam.right, x);
        cam.bottom = Math.min(cam.bottom, y);
        cam.top = Math.max(cam.top, y);
      }
    }
    cam.updateProjectionMatrix();
  }

  // All that follows from the clock and the weather. `real` = real seconds since the last call.
  function refresh(now, real) {
    blendK = Math.min(1, (now - blendStart) / BLEND_S);
    const to = WEATHERS[goal];
    for (const f of FIELDS) W[f] = lerp(from[f], to[f], blendK);
    wetAll.value = wetAll.value < to.wet ? Math.min(to.wet, wetAll.value + real / WET_S) : Math.max(to.wet, wetAll.value - real / DRY_S);
    rain.value = W.rain;

    const abs = absHour(now), hour = ((abs % 24) + 24) % 24;
    const el = celestial(hour, SUN_DECL, sunDir), elMoon = celestial(hour + MOON_LAG_H, MOON_DECL, moonDir);
    const dayF = smoothstep(el, rad(-7), rad(5)), lowF = smoothstep(el, rad(-1), rad(9));

    const dir = el > rad(-4) ? sunDir : moonDir;
    if (dir === sunDir) {
      sun.color.lerpColors(SUN_LOW, SUN_HIGH, smoothstep(el, 0, rad(12)));
      sun.intensity = W.sun * lowF;
    } else {
      sun.color.copy(MOON);
      sun.intensity = 0.09 * (1 - W.cover) * smoothstep(elMoon, 0, rad(10)) * smoothstep(-el, rad(4), rad(8));
    }
    sun.position.copy(center).addScaledVector(dir, SUN_DIST);
    fitShadow(dir);
    if (sun.intensity > 0 && dir.angleTo(shadowDir) > rad(0.4)) {
      shadowDir.copy(dir);
      sun.shadow.needsUpdate = true;
    }

    const over = smoothstep(W.cover, 0.2, 0.8);
    zenith.lerpColors(SKY.nightClear[0], SKY.nightOver[0], over).lerp(_c.lerpColors(SKY.dayClear[0], SKY.dayOver[0], over), dayF);
    horizon.lerpColors(SKY.nightClear[1], SKY.nightOver[1], over).lerp(_c.lerpColors(SKY.dayClear[1], SKY.dayOver[1], over), dayF);
    ground.lerpColors(GROUND_NIGHT, GROUND_DAY, dayF);
    hemi.color.lerpColors(SKY.nightClear[1], SKY.nightOver[1], over).lerp(_c.lerpColors(SKY.dayClear[1], HEMI_OVER, over), dayF);
    hemi.groundColor.lerpColors(GROUND_NIGHT, HEMI_GROUND, dayF);
    hemi.intensity = W.hemi * lerp(0.07, 1, dayF);
    ambient.intensity = 0.22 * lerp(0.25, 1, dayF);
    renderer.toneMappingExposure = lerp(1.5, 1.15, dayF);
    scene.fog.density = W.fog;
    skyU.uCover.value = W.cover;
    skyU.uNight.value = 1 - dayF;
    skyU.uDusk.value = Math.exp(-((el / rad(5)) ** 2));
    light.value.setScalar(lerp(0.1, 1, dayF));

    if ((Math.abs(dayF - env.day) > 0.04 || Math.abs(blendK - env.k) > 0.08 || (blendK === 1 && env.k !== 1)) && now - env.t >= 1) {
      const next = pmrem.fromScene(envScene, 0.02, 0.1, 1000);
      scene.environment = next.texture;
      env.target?.dispose();
      Object.assign(env, { target: next, day: dayF, k: blendK, t: now });
    }

    // rain: more and faster drops with `rain`; snow: slow white flakes
    drops.visible = W.rain > 0;
    drops.geometry.setDrawRange(0, 2 * Math.round(DROPS * (0.3 + 0.7 * W.rain)));
    dropU.uVel.value.set(lerp(0.9, 0.6, W.snow), lerp(-6.5 - 4 * W.rain, -2.2, W.snow), lerp(0.5, 0.3, W.snow));
    dropU.uFall.value.addScaledVector(dropU.uVel.value, Math.min(real, 0.1));
    dropU.uLen.value = lerp(0.035 + 0.05 * W.rain, 0.006, W.snow);
    dropU.uAlpha.value = lerp(0.22 * (0.5 + 0.9 * W.rain), 0.8, W.snow);
    dropU.uSnow.value = W.snow;

    st.abs = abs;
    st.hour = hour;
    const minute = Math.floor(hour * 60);
    if (minute !== clockMinute) {
      clockMinute = minute;
      st.clock = `${String(Math.floor(minute / 60)).padStart(2, '0')}:${String(minute % 60).padStart(2, '0')}`;
    }
    st.weather = to.id;
    st.ru = to.ru;
    st.day = dayF;
    st.sunEl = THREE.MathUtils.radToDeg(el);
    st.rain = W.rain;
    st.wet = wetAll.value;
  }
  refresh(base.t, 0);

  const scope = createScope();
  const opts = { ao: true, shadows: true, bump: true, bloom: false, rays: false, dof: true, aa: false };

  // The world and the arms are drawn with MSAA into one buffer (`view`): it is resolved 2 times in a frame (after
  // the world with its depth, after the arms). The other passes are full-screen quads: the buffers of the composer
  // have no MSAA and no depth. (Before: 5 MSAA resolves in a frame.)
  // Without the option `aa` the buffer has no MSAA and nothing is resolved: `depth` is then the depth buffer of
  // the world itself, and the arms are drawn with a depth buffer of their own (`armsDepth`). Else the arms pass
  // would clear the depth that its quads read, and a shader must not read the depth buffer that it draws to.
  const depth = new THREE.DepthTexture(1, 1);
  const armsDepth = new THREE.DepthTexture(1, 1);
  const view = new THREE.WebGLRenderTarget(1, 1, { type: THREE.HalfFloatType, samples: opts.aa ? 4 : 0, depthTexture: depth });
  const composer = new EffectComposer(renderer, new THREE.WebGLRenderTarget(1, 1, { type: THREE.HalfFloatType, depthBuffer: false }));
  const worldPass = new RenderPass(scene, camera);
  const renderScene = worldPass.render.bind(worldPass);
  worldPass.render = (r, writeBuffer, readBuffer, ...rest) => {
    view.resolveDepthBuffer = true;       // the depth of the world: for the AO and the light shafts
    renderScene(r, writeBuffer, view, ...rest);
  };
  composer.addPass(worldPass);
  // depth only: the normals come from the depth, so the holes and the collapse (shader changes) stay correct.
  // The pass only makes the AO texture, at half size (`resize`); `aoQuad` puts it on the picture.
  const gtao = new GTAOPass(scene, camera, 1, 1, { depthTexture: depth },
    { radius: 0.5, distanceExponent: 1, thickness: 1, scale: 1, samples: 12, distanceFallOff: 1, screenSpaceRadius: false },
    { lumaPhi: 10, depthPhi: 2, normalPhi: 3, radius: 6, rings: 2, samples: 8 });
  gtao.output = GTAOPass.OUTPUT.Off;
  gtao.needsSwap = false;
  composer.addPass(gtao);
  // Full-screen quads of the arms pass (layer `fpLayer`), drawn before the arms in the same render call: the light
  // shafts (added), then the AO (multiplied). They read the depth of the world (`depth`).
  const QUAD_VERTEX = 'varying vec2 vUv; void main() { vUv = uv; gl_Position = vec4(position.xy, 0.0, 1.0); }';
  const quadGeo = new THREE.PlaneGeometry(2, 2);
  const screenQuad = (material, order) => {
    const q = new THREE.Mesh(quadGeo, material);
    q.frustumCulled = false;
    q.renderOrder = order;
    q.layers.set(fpLayer);
    q.visible = false;
    scene.add(q);
    return q;
  };
  const rays = screenQuad(new THREE.ShaderMaterial({
    uniforms: { ...THREE.UniformsUtils.clone(RaysShader.uniforms), tDepth: { value: depth } },
    vertexShader: QUAD_VERTEX, fragmentShader: RaysShader.fragmentShader, depthTest: false, depthWrite: false,
    blending: THREE.CustomBlending, blendSrc: THREE.OneFactor, blendDst: THREE.OneFactor, blendSrcAlpha: THREE.ZeroFactor, blendDstAlpha: THREE.OneFactor,
  }), -1001);
  const aoQuad = screenQuad(new THREE.ShaderMaterial({
    uniforms: { tDiffuse: { value: gtao.pdRenderTarget.texture }, intensity: { value: 0.85 } },
    vertexShader: QUAD_VERTEX, fragmentShader: GTAOBlendShader.fragmentShader, depthTest: false, depthWrite: false,
    blending: THREE.CustomBlending, blendSrc: THREE.DstColorFactor, blendDst: THREE.ZeroFactor, blendSrcAlpha: THREE.DstAlphaFactor, blendDstAlpha: THREE.ZeroFactor,
  }), -1000);
  const fpPass = new RenderPass(scene, fpCamera);
  fpPass.clear = false;
  // the world is already in the buffer: the arms are drawn without the background
  const renderWorld = fpPass.render.bind(fpPass);
  fpPass.render = (r, writeBuffer, readBuffer, ...rest) => {
    const bg = scene.background;
    scene.background = null;
    view.resolveDepthBuffer = false;      // the depth of the arms goes nowhere
    if (view.samples === 0) view.depthTexture = armsDepth;
    // `clearDepth` of the pass clears the target of the pass before it: here the depth must be that of the arms
    r.setRenderTarget(view);
    r.clearDepth();
    renderWorld(r, writeBuffer, view, ...rest);
    view.depthTexture = depth;
    scene.background = bg;
  };
  composer.addPass(fpPass);
  // the picture goes from `view` to the buffers of the composer
  const toChain = new ShaderPass(CopyShader);
  const renderCopy = toChain.render.bind(toChain);
  toChain.render = (r, writeBuffer, readBuffer, ...rest) => renderCopy(r, writeBuffer, view, ...rest);
  composer.addPass(toChain);
  const aimBlur = new ShaderPass(AimBlurShader);
  aimBlur.enabled = false;
  composer.addPass(aimBlur);
  // the glow round the lamps and the lit windows (the frame is HDR: only values above 1 bloom)
  const bloom = new UnrealBloomPass(new THREE.Vector2(innerWidth, innerHeight), 0.3, 0.5, 1.0);
  composer.addPass(bloom);
  const grade = new ShaderPass(GradeShader);
  composer.addPass(grade);
  composer.addPass(new OutputPass());

  const resize = () => {
    composer.setPixelRatio(renderer.getPixelRatio());
    composer.setSize(innerWidth, innerHeight);
    const res = renderer.getDrawingBufferSize(grade.uniforms.uRes.value);
    view.setSize(res.x, res.y);
    armsDepth.image.width = res.x;
    armsDepth.image.height = res.y;
    armsDepth.dispose();      // three takes a depth buffer of the size of its target only
    gtao.setSize(Math.ceil(res.x / 2), Math.ceil(res.y / 2));
    aimBlur.uniforms.uRes.value.copy(res);
    aimBlur.uniforms.uAspect.value = rays.material.uniforms.uAspect.value = res.x / res.y;
    scope.resize(res.y);
  };
  resize();

  const bumped = [];       // materials of BUMP in the loaded building
  const applyBump = () => {
    for (const m of bumped) {
      m.bumpMap = opts.bump ? m.map : null;
      m.bumpScale = BUMP[m.name];
      m.needsUpdate = true;
    }
  };
  const redrawShadows = () => {
    renderer.shadowMap.needsUpdate = true;
    sun.shadow.needsUpdate = true;
  };
  const _sun = new THREE.Vector3(), _fwd = new THREE.Vector3();

  return {
    scope,
    /**
     * The dry places of houses 18 and 14 and of the water tower (`places`) and of house 20: see `addDry`. House 20
     * and the boxes `more` ([x0, z0, x1, z1, top] of the game frame: the water tower) become regions of the sun shadow
     * (`fitShadow`).
     */
    setDry(places, frame20, more = []) {
      addDry(places, frame20);
      shadowRegions.length = fixed;
      for (const [x0, z0, x1, z1, top] of more) shadowRegions.push(shadowBox(x0, z0, x1, z1, top));
      const X0 = -12, Z0 = -14, X1 = 76, Z1 = 22;      // house 20 with its yard, in its own frame
      shadowRegions.push(shadowRegion((a, b) => frame20.world(a ? X1 : X0, b ? Z1 : Z0), (p) => {
        const dx = p.x - frame20.x, dz = p.z - frame20.z;
        const x = dx * frame20.cos - dz * frame20.sin, z = dx * frame20.sin + dz * frame20.cos;
        return Math.hypot(Math.max(X0 - x, 0, x - X1), Math.max(Z0 - z, 0, z - Z1));
      }, frame20.y));
    },
    /** Weather layers on the exterior materials of the loaded building. */
    patch(root) {
      const done = new Set();
      root.traverse((o) => {
        if (!o.isMesh) return;
        for (const m of Array.isArray(o.material) ? o.material : [o.material]) {
          if (done.has(m)) continue;
          done.add(m);
          const cfg = WEATHER[m.name];
          if (cfg) patchSurface(m, cfg, time, rain, wetAll);
          else m.envMapIntensity = /glass/.test(m.name) ? 1.0 : INTERIOR_ENV;
          if (BUMP[m.name] && m.map && !m.normalMap) bumped.push(m);
        }
      });
      applyBump();
    },
    update(dt) {
      time.value += dt;
      grade.uniforms.uTime.value = time.value;
      sky.position.copy(camera.position);
      dropU.uCam.value.copy(camera.position);
      const now = performance.now() / 1000;
      refresh(now, now - lastNow);
      lastNow = now;
      // light shafts only by day, with the view toward the sun
      camera.getWorldDirection(_fwd);
      const facing = smoothstep(_fwd.dot(sunDir), 0, 0.5) * st.day * Math.min(1, sun.intensity);
      rays.visible = opts.rays && facing > 0;
      if (rays.visible) {
        _sun.copy(camera.position).addScaledVector(sunDir, 400).project(camera);
        rays.material.uniforms.uSun.value.set(_sun.x * 0.5 + 0.5, _sun.y * 0.5 + 0.5);
        rays.material.uniforms.uStrength.value = 0.6 * facing;
      }
    },
    /** `a` = aim down the sights (0..1); `scoped` = the SVD scope is at the eye (a smaller sharp middle). */
    setAim(a, scoped) {
      aimBlur.uniforms.uAmount.value = a;
      aimBlur.uniforms.uInner.value = scoped ? 0.2 : 0.1;
      aimBlur.uniforms.uOuter.value = scoped ? 0.3 : 0.4;
      aimBlur.enabled = opts.dof && a > 0.01;
    },
    /** Graphics options: { ao, shadows, bump, bloom, rays, dof, aa } (booleans). */
    setGraphics(o) {
      const bump = opts.bump;
      Object.assign(opts, o);
      const samples = opts.aa ? 4 : 0;
      if (view.samples !== samples) {
        view.samples = samples;
        view.dispose();      // the buffers are made again at the next frame
      }
      scope.setSamples(samples);
      gtao.enabled = aoQuad.visible = opts.ao;
      bloom.enabled = opts.bloom;
      if (!opts.rays) rays.visible = false;
      if (!opts.dof) aimBlur.enabled = false;
      if (opts.bump !== bump) applyBump();
      redrawShadows();      // the casters changed
    },
    /**
     * The clock and the weather of the server: `hour` = game hours since the first midnight (not wrapped at 24),
     * `rate` = game hours in one real second, `weather` = index of WEATHERS. A field that is not given keeps its
     * value. A new weather comes in 20 s; the first call, and a call with `instant`, sets it at once.
     */
    setEnv({ hour, rate, weather } = {}, instant = false) {
      const now = performance.now() / 1000;
      base.hour = hour ?? absHour(now);
      base.t = now;
      if (rate !== undefined) base.rate = rate;
      if (WEATHERS[weather] && weather !== goal) {
        Object.assign(from, W);
        goal = weather;
        blendStart = now;
        env.k = 0;
      }
      if (instant || first) {
        blendStart = -Infinity;
        wetAll.value = WEATHERS[goal].wet;
        env.t = -Infinity;
      }
      first = false;
      refresh(now, 0);
      lastNow = now;
    },
    /** `abs` = game hours since the first midnight, `hour` = hour of the day, `day` = 1 by day and 0 by night. The object is reused. */
    state: () => st,
    sun,
    light,
    /** Dynamic shadows: the bodies that move have a shadow of the sun or the moon now (lights.js asks for it). */
    get movingShadows() { return opts.shadows && sun.intensity > 0; },
    render() {
      scope.render(renderer, scene, camera);
      composer.render();
    },
    resize,
  };
}
