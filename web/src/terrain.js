import * as THREE from 'three';
import { NOISE_GLSL, valueNoise } from './noise.js';
import { asset } from './assets.js';

// Craters and the soil under the yard.
//
// The yard has the heights of the laser scan (k16_meta.json `ground`, blender/build_site.py): the base ground. Round
// house 16 it is level at GROUND. A blast near the ground (server events `boom`/`blast` with `crater` > 0) lowers a
// height map: a bowl with a raised rim and thrown soil round it. A blast under the surface (a basement wall) blows out a pit
// down to it. Every client applies the same list in the same order, so all clients agree; a blast at the bottom of a
// crater makes it deeper. One mesh shows the changed tiles of the map. The building shaders (destruction.js) drop the
// low site faces above a changed part (grass, asphalt, curbs, porches, benches) and darken the ground with the thrown
// soil. Soil plates stand against the outer faces of the basement walls: a hole in such a wall shows the earth behind
// it. The soil shader layers humus, loam, sand and moraine loam by the depth below the old ground.
// Collision (world in destruction.js): the low site faces over a changed part do not count; the height map and the
// soil behind the basement walls do. Rapier (physics.js) gets the same through `staticParts`.

/** The ground round house 16 (its street level): the base ground is level here (build_site.py PLATFORM16). */
export const GROUND = -0.96;
const X0 = -32, Z0 = -36, CELL = 0.25, NX = 512, NZ = 320;     // 128 x 80 m round the house (build_site.py CRATER_MAP)
const TILE = 16;                                                 // texels per tile side: 4 m
const TX = NX / TILE, TZ = NZ / TILE;
/** The outer faces of the house walls: no ground inside. */
export const HOUSE = { x0: -0.15, x1: 64.15, z0: -0.15, z1: 9.95 };
const IN_WALL = 0.2;          // the map changes this far into the walls (hidden), so that a pit meets the wall face
const FOOTING = -2.65;        // the basement walls end here: a pit next to the house stops at this depth
const DEEPEST = 6;            // metres below the base ground
/** The site faces lower than this above the base ground go where the ground changed. */
export const LOW_UP = 0.45;
const CHANGED = 0.003;        // metres
const RIM_MAX = 0.6;          // highest rim above the ground (collision and ray bounds)

/** Soil layers from the top down: Poly Haven texture, bottom depth (metres below the old ground), flat colour. */
export const SOIL_LAYERS = [
  ['farm_soil', 0.3, 0x3a2a1e],
  ['excavated_soil_wall', 1.2, 0x6b4a2c],
  ['dense_sand', 2.5, 0xa08a66],
  ['red_mud_stones', Infinity, 0x6e3a24],
];

const f = (v) => v.toFixed(4);
/** GLSL for every shader that reads the map: changed ground, thrown soil. Needs NOISE_GLSL (k16dVal) before it. */
export const TERRAIN_GLSL = /* glsl */ `
uniform sampler2D k16tMap;   // r: surface - base ground (m), g: changed (0/1), b: thrown soil (0..1), a: base ground (game y)
vec4 k16tAt(vec2 xz) { return texture(k16tMap, (xz - vec2(${f(X0)}, ${f(Z0)})) * vec2(${f(1 / (NX * CELL))}, ${f(1 / (NZ * CELL))})); }
bool k16tOutside(vec3 p) { return p.x < ${f(HOUSE.x0 - 0.03)} || p.x > ${f(HOUSE.x1 + 0.03)} || p.z < ${f(HOUSE.z0 - 0.03)} || p.z > ${f(HOUSE.z1 + 0.03)}; }
// clods of thrown soil: coverage 0..1 for the amount 'a'
float k16tClods(vec3 p, float a) {
  if (a <= 0.0) return 0.0;
  float n = 0.6 * k16dVal(vec3(p.xz * 3.1, 7.0)) + 0.4 * k16dVal(vec3(p.xz * 9.7, 3.0));
  return smoothstep(0.42, 0.55, a * 1.15 + (n - 0.5) * 0.7);
}
vec3 k16tDirt(vec3 p) { return vec3(0.062, 0.044, 0.031) * (0.75 + 0.5 * k16dVal(vec3(p.xz * 5.3, 1.0))); }
`;

const smooth = (a, b, x) => {
  const t = Math.min(1, Math.max(0, (x - a) / (b - a)));
  return t * t * (3 - 2 * t);
};
const inHouse = (x, z) => x > HOUSE.x0 && x < HOUSE.x1 && z > HOUSE.z0 && z < HOUSE.z1;
// inside the house and not in the thickness of its outer walls
const inCore = (x, z) => x > HOUSE.x0 + IN_WALL && x < HOUSE.x1 - IN_WALL && z > HOUSE.z0 + IN_WALL && z < HOUSE.z1 - IN_WALL;
// distance outside the house rectangle (0 inside)
const houseDist = (x, z) => Math.hypot(Math.max(HOUSE.x0 - x, 0, x - HOUSE.x1), Math.max(HOUSE.z0 - z, 0, z - HOUSE.z1));
// a point in the thickness of an outer wall moves out to the ground just outside the wall (the map in the wall
// band is coarse): out = [x, z]
function outside(x, z, out) {
  out[0] = x; out[1] = z;
  if (!inHouse(x, z)) return out;
  const a = x - HOUSE.x0, b = HOUSE.x1 - x, c = z - HOUSE.z0, e = HOUSE.z1 - z;
  const m = Math.min(a, b, c, e);
  if (m === a) out[0] = HOUSE.x0 - 0.13;
  else if (m === b) out[0] = HOUSE.x1 + 0.13;
  else if (m === c) out[1] = HOUSE.z0 - 0.13;
  else out[1] = HOUSE.z1 + 0.13;
  return out;
}
const _o = [0, 0];

/**
 * @param {object} o
 * @param {THREE.Scene} o.scene
 * @param {object} o.light       lights.js: `patch(material)` adds the light of the lamps
 * @param {number[][]} [o.blocked]   [x0, z0, x1, z1] boxes where the ground never changes (house 18, `k18.boxes`)
 * @param {{x0: number, z0: number, cell: number, nx: number, nz: number, h: number[]}} o.ground   the base ground
 *   (k16_meta.json `ground`): game heights in mm on a grid, one row of nx values for each z
 */
export function createTerrain({ scene, light, blocked = [], ground }) {
  // the base ground: bilinear between the grid nodes, clamped at the edges (the server samples it in the same way)
  const gh = Float64Array.from(ground.h, (v) => v / 1000);
  /** Height of the base ground (the yard without craters) at (x, z). */
  function baseY(x, z) {
    const fx = Math.min(ground.nx - 1.000001, Math.max(0, (x - ground.x0) / ground.cell));
    const fz = Math.min(ground.nz - 1.000001, Math.max(0, (z - ground.z0) / ground.cell));
    const i = Math.floor(fx), k = Math.floor(fz), tx = fx - i, tz = fz - k, a = k * ground.nx + i;
    return (gh[a] * (1 - tx) + gh[a + 1] * tx) * (1 - tz) + (gh[a + ground.nx] * (1 - tx) + gh[a + ground.nx + 1] * tx) * tz;
  }
  // a crater stops 0.5 m before another building (its low faces are not cut, it has no soil plates)
  const keep = blocked.map(([x0, z0, x1, z1]) => [x0 - 0.5, z0 - 0.5, x1 + 0.5, z1 + 0.5]);
  const fixed = (x, z) => inCore(x, z) || keep.some(([x0, z0, x1, z1]) => x > x0 && x < x1 && z > z0 && z < z1);
  // inside another building (its basement is no soil)
  const inBlocked = (x, z) => blocked.some(([x0, z0, x1, z1]) => x > x0 && x < x1 && z > z0 && z < z1);
  const baseH = new Float32Array(NX * NZ);     // the base ground at the texel centres
  let top = -Infinity, bottom = Infinity;
  for (let k = 0; k < NZ; k++) {
    for (let i = 0; i < NX; i++) {
      const y = baseY(X0 + (i + 0.5) * CELL, Z0 + (k + 0.5) * CELL);
      baseH[k * NX + i] = y;
      top = Math.max(top, y);
      bottom = Math.min(bottom, y);
    }
  }
  const dh = new Float32Array(NX * NZ);        // surface height minus the base ground
  const dirt = new Float32Array(NX * NZ);      // thrown soil
  const dug = new Uint8Array(NX * NZ);         // changed, or next to a changed texel
  const tileDug = new Uint8Array(TX * TZ);
  const data = new Uint16Array(NX * NZ * 4);
  const baseData = () => { for (let a = 0; a < NX * NZ; a++) data[a * 4 + 3] = THREE.DataUtils.toHalfFloat(baseH[a]); };
  baseData();
  const texture = new THREE.DataTexture(data, NX, NZ, THREE.RGBAFormat, THREE.HalfFloatType);
  texture.minFilter = texture.magFilter = THREE.LinearFilter;
  texture.wrapS = texture.wrapT = THREE.ClampToEdgeWrapping;
  texture.generateMipmaps = false;
  texture.needsUpdate = true;
  const craters = [];
  let gen = 0;                                  // changes with the map (cached triangle tests)

  // ---------------------------------------------------------------- map queries (the same filter as the GPU)
  function sample(arr, x, z) {
    let fx = (x - X0) / CELL - 0.5, fz = (z - Z0) / CELL - 0.5;
    fx = Math.min(NX - 1.001, Math.max(0, fx));
    fz = Math.min(NZ - 1.001, Math.max(0, fz));
    const i = Math.floor(fx), k = Math.floor(fz), tx = fx - i, tz = fz - k;
    const a = k * NX + i;
    return (arr[a] * (1 - tx) + arr[a + 1] * tx) * (1 - tz) + (arr[a + NX] * (1 - tx) + arr[a + NX + 1] * tx) * tz;
  }
  const inMap = (x, z) => x > X0 + CELL && x < X0 + (NX - 1) * CELL && z > Z0 + CELL && z < Z0 + (NZ - 1) * CELL;
  /** Height of the ground at (x, z). */
  const surfaceY = (x, z) => baseY(x, z) + (craters.length && inMap(x, z) ? sample(dh, x, z) : 0);
  /** The ground at (x, z) changed: the low site faces there are gone. */
  const dugAt = (x, z) => craters.length > 0 && inMap(x, z) && sample(dug, x, z) > 0.5;
  function tileAt(x, z) {
    const i = Math.floor((x - X0) / (CELL * TILE)), k = Math.floor((z - Z0) / (CELL * TILE));
    return i >= 0 && k >= 0 && i < TX && k < TZ ? tileDug[k * TX + i] : 0;
  }
  /** Some changed tile touches the xz box. */
  function near(x0, z0, x1, z1) {
    if (!craters.length) return false;
    const i0 = Math.max(0, Math.floor((x0 - X0) / (CELL * TILE))), i1 = Math.min(TX - 1, Math.floor((x1 - X0) / (CELL * TILE)));
    const k0 = Math.max(0, Math.floor((z0 - Z0) / (CELL * TILE))), k1 = Math.min(TZ - 1, Math.floor((z1 - Z0) / (CELL * TILE)));
    for (let k = k0; k <= k1; k++) for (let i = i0; i <= i1; i++) if (tileDug[k * TX + i]) return true;
    return false;
  }
  function normalAt(x, z, out) {
    const e = CELL * 0.5;
    return out.set(surfaceY(x - e, z) - surfaceY(x + e, z), 2 * e, surfaceY(x, z - e) - surfaceY(x, z + e)).normalize();
  }

  // ---------------------------------------------------------------- craters
  // Lowers the map by the bowl of one blast; returns false when the blast is too high above the ground.
  function carve(x, y, z, r) {
    if (!inMap(x, z)) return false;
    // in the house: only at an outer wall below the ground (the server has the same rule, `blast_ground`)
    if (inHouse(x, z)) {
      const depthIn = Math.min(x - HOUSE.x0, HOUSE.x1 - x, z - HOUSE.z0, HOUSE.z1 - z);
      if (depthIn > 0.6 || y >= baseY(x, z)) return false;
    }
    const s0 = inHouse(x, z) ? baseY(x, z) : surfaceY(x, z);
    const above = y - s0;
    const A0 = 0.8 * r, B0 = 0.4 * r;
    if (above > 0.8 * B0) return false;
    let A, D;
    if (above >= 0) {
      const k = 1 - above / (0.8 * B0);
      A = A0 * (0.6 + 0.4 * k);
      D = B0 * k;
    } else {
      // under the surface: the soil above the blast goes too
      A = A0 + -above;
      D = B0 + -above * 1.6;
    }
    const reach = A * 2.3;
    const i0 = Math.max(1, Math.floor((x - reach - X0) / CELL)), i1 = Math.min(NX - 2, Math.ceil((x + reach - X0) / CELL));
    const k0 = Math.max(1, Math.floor((z - reach - Z0) / CELL)), k1 = Math.min(NZ - 2, Math.ceil((z + reach - Z0) / CELL));
    for (let k = k0; k <= k1; k++) {
      const pz = Z0 + (k + 0.5) * CELL;
      for (let i = i0; i <= i1; i++) {
        const px = X0 + (i + 0.5) * CELL;
        if (fixed(px, pz)) continue;
        const dist = Math.hypot(px - x, pz - z), u = dist / A;
        if (u >= 2.3) continue;
        const a = k * NX + i;
        const n = valueNoise(px * 1.4, 5, pz * 1.4), n2 = valueNoise(px * 3.3, 9, pz * 3.3);
        let h = dh[a];
        const hd = houseDist(px, pz);
        if (u < 1) h -= D * (1 - u * u) * (0.82 + 0.36 * n);
        // no rim at the house: a raised ground at a street door would keep the player in
        if (u > 0.6 && u < 1.6 && hd > 1) h += Math.min(0.22, 0.12 * D) * Math.exp(-(((u - 1.02) / 0.2) ** 2)) * (0.6 + 0.8 * n2);
        const floor = hd < 1.2 ? FOOTING - baseH[a] : -DEEPEST;
        dh[a] = Math.max(floor, h);
        // thrown soil: all over the rim (the edge of the changed ground is covered), patchy further out
        dirt[a] = Math.max(dirt[a], smooth(1.6 * A + Math.min(1.1 * A, 2.2), 1.6 * A, dist) * (u < 1.7 ? 1 : 0.55 + 0.45 * n2));
      }
    }
    return { i0, i1, k0, k1 };
  }

  // the changed flags, tiles and texture texels of the box (and one texel round it)
  function refreshBox({ i0, i1, k0, k1 }) {
    i0 = Math.max(1, i0 - 1); i1 = Math.min(NX - 2, i1 + 1);
    k0 = Math.max(1, k0 - 1); k1 = Math.min(NZ - 2, k1 + 1);
    for (let k = k0; k <= k1; k++) {
      for (let i = i0; i <= i1; i++) {
        const px = X0 + (i + 0.5) * CELL, pz = Z0 + (k + 0.5) * CELL;
        let d = 0;
        if (!fixed(px, pz)) {
          for (let dk = -1; dk <= 1 && !d; dk++) {
            for (let di = -1; di <= 1; di++) {
              if (Math.abs(dh[(k + dk) * NX + i + di]) > CHANGED) { d = 1; break; }
            }
          }
        }
        const a = k * NX + i;
        dug[a] = d;
        if (d) tileDug[Math.floor(k / TILE) * TX + Math.floor(i / TILE)] = 1;
        data[a * 4] = THREE.DataUtils.toHalfFloat(dh[a]);
        data[a * 4 + 1] = THREE.DataUtils.toHalfFloat(d);
        data[a * 4 + 2] = THREE.DataUtils.toHalfFloat(dirt[a]);
      }
    }
    texture.needsUpdate = true;
  }

  // ---------------------------------------------------------------- soil material
  const SIZE = 1024;
  const soilUniforms = {
    k16tMap: { value: texture },
    k16sCol: { value: null },
    k16sNrm: { value: null },
    k16sReady: { value: 0 },
  };
  const layerGlsl = SOIL_LAYERS.map(([, bottom, hex], i) => {
    const c = new THREE.Color(hex);
    return `const vec3 K16S_FLAT${i} = vec3(${f(c.r)}, ${f(c.g)}, ${f(c.b)});` + (Number.isFinite(bottom) ? `\nconst float K16S_BOTTOM${i} = ${f(bottom)};` : '');
  }).join('\n');
  function soilMaterial(plate) {
    const m = new THREE.MeshStandardMaterial({ color: 0xffffff, roughness: 0.82, metalness: 0, side: THREE.FrontSide });
    m.onBeforeCompile = (shader) => {
      Object.assign(shader.uniforms, soilUniforms);
      shader.vertexShader = 'varying vec3 vK16sPos;\nvarying vec3 vK16sNrm;\n' + shader.vertexShader.replace(
        '#include <project_vertex>',
        '#include <project_vertex>\nvK16sPos = (modelMatrix * vec4(transformed, 1.0)).xyz;\nvK16sNrm = normalize(mat3(modelMatrix) * objectNormal);',
      );
      shader.fragmentShader = /* glsl */ `
varying vec3 vK16sPos;
varying vec3 vK16sNrm;
uniform highp sampler2DArray k16sCol;
uniform highp sampler2DArray k16sNrm;
uniform float k16sReady;
${NOISE_GLSL}
${TERRAIN_GLSL}
${layerGlsl}
const float K16S_SCALE = 0.62;     // texture repeats per metre
vec3 k16sFlat(int l) { return l == 0 ? K16S_FLAT0 : l == 1 ? K16S_FLAT1 : l == 2 ? K16S_FLAT2 : K16S_FLAT3; }
// the textures in the colours of wet Latvian soil: the sand damp and browner
vec3 k16sTint(int l) { return k16sReady < 0.5 ? vec3(1.0) : l == 2 ? vec3(0.72, 0.62, 0.48) : vec3(1.0); }
vec3 k16sTriCol(int l, vec3 p, vec3 w) {
  if (k16sReady < 0.5) return k16sFlat(l);
  float L = float(l);
  return texture(k16sCol, vec3(p.zy * K16S_SCALE, L)).rgb * w.x + texture(k16sCol, vec3(p.xz * K16S_SCALE, L)).rgb * w.y
    + texture(k16sCol, vec3(p.xy * K16S_SCALE, L)).rgb * w.z;
}
// triplanar normal (UDN blend), world space
vec3 k16sTriNrm(int l, vec3 p, vec3 n, vec3 w) {
  if (k16sReady < 0.5) return n;
  float L = float(l);
  vec2 tx = (texture(k16sNrm, vec3(p.zy * K16S_SCALE, L)).xy * 2.0 - 1.0) * 0.9;
  vec2 ty = (texture(k16sNrm, vec3(p.xz * K16S_SCALE, L)).xy * 2.0 - 1.0) * 0.9;
  vec2 tz = (texture(k16sNrm, vec3(p.xy * K16S_SCALE, L)).xy * 2.0 - 1.0) * 0.9;
  vec3 nx = vec3(n.x, tx.y + n.y, tx.x + n.z);
  vec3 ny = vec3(ty.x + n.x, n.y, ty.y + n.z);
  vec3 nz = vec3(tz.x + n.x, tz.y + n.y, n.z);
  return normalize(nx * w.x + ny * w.y + nz * w.z);
}
` + shader.fragmentShader
        .replace('#include <clipping_planes_fragment>', /* glsl */ `#include <clipping_planes_fragment>
  vec3 sp = vK16sPos;
  vec3 sn = normalize(vK16sNrm);
  vec4 st = k16tAt(sp.xz);
  ${plate
    // a plate stands where the soil is: under the surface just outside the wall
    ? '{ vec4 pt = k16tAt(sp.xz - sn.xz * 0.15); if (sp.y > pt.a + pt.r) discard; }'
    // the mesh shows only the changed ground; the building shaders draw the rest
    : 'if (st.g < 0.5) discard;'}`)
        .replace('#include <map_fragment>', /* glsl */ `#include <map_fragment>
  // depth below the old ground, with wavy layer boundaries
  float sd = st.a - sp.y + (k16dVal(sp * 1.7) - 0.5) * 0.12 + (k16dVal(vec3(sp.x * 0.33, 2.0, sp.z * 0.33)) - 0.5) * 0.3;
  int sa = sd < K16S_BOTTOM0 ? 0 : sd < K16S_BOTTOM1 ? 1 : sd < K16S_BOTTOM2 ? 2 : 3;
  float sTop = sa == 0 ? -9.0 : sa == 1 ? K16S_BOTTOM0 : sa == 2 ? K16S_BOTTOM1 : K16S_BOTTOM2;
  float sBot = sa == 0 ? K16S_BOTTOM0 : sa == 1 ? K16S_BOTTOM1 : sa == 2 ? K16S_BOTTOM2 : 99.0;
  // the neighbour layer within 7 cm of a boundary
  int sb = sa;
  float sw = 0.0;
  if (sd - sTop < 0.07 && sa > 0) { sb = sa - 1; sw = 0.5 - (sd - sTop) / 0.14; }
  else if (sBot - sd < 0.07 && sa < 3) { sb = sa + 1; sw = 0.5 - (sBot - sd) / 0.14; }
  vec3 sW = pow(abs(sn), vec3(4.0));
  sW /= sW.x + sW.y + sW.z;
  vec3 sCol = k16sTriCol(sa, sp, sW) * k16sTint(sa);
  if (sw > 0.0) sCol = mix(sCol, k16sTriCol(sb, sp, sW) * k16sTint(sb), sw);
  // under the drive: 7 cm of asphalt on 30 cm of crushed stone (build_k16.py DRIVE)
  if (sp.z > -11.75 && sp.z < -5.75 && sp.x > -12.0 && sp.x < 76.0) {
    float rd = st.a - sp.y;
    float pebble = k16dVal(sp * 23.0);
    if (rd < 0.07) sCol = vec3(0.05, 0.05, 0.053) * (0.75 + 0.5 * pebble);
    else if (rd < 0.37) sCol = mix(vec3(0.075, 0.068, 0.06), vec3(0.15, 0.142, 0.13), smoothstep(0.4, 0.8, pebble)) * (0.8 + 0.3 * k16dVal(sp * 61.0));
  }
  // wet October soil
  sCol *= 0.66;
  ${plate ? '' : /* glsl */ `
  // the old surface round the crater: thrown soil as on the ground round it (the same colour at the edge), the rim
  // and the top of the crater wall darker humus
  if (sp.y > st.a - 0.08) {
    vec3 skin = mix(k16tDirt(sp), k16sTriCol(0, sp, sW) * 0.55, smoothstep(0.0, 0.08, abs(st.r)));
    sCol = mix(sCol, skin, smoothstep(st.a - 0.08, st.a - 0.02, sp.y));
  }`}
  diffuseColor.rgb = sCol;`)
        .replace('#include <roughnessmap_fragment>', '#include <roughnessmap_fragment>\n  roughnessFactor = 0.78;')
        .replace('#include <normal_fragment_maps>', /* glsl */ `#include <normal_fragment_maps>
  vec3 sNw = k16sTriNrm(sa, sp, sn, sW);
  normal = normalize((viewMatrix * vec4(sNw, 0.0)).xyz);`);
    };
    m.customProgramCacheKey = () => (plate ? 'k16-soil-plate' : 'k16-soil');
    light.patch(m);
    return m;
  }
  const surfaceMat = soilMaterial(false);
  const plateMat = soilMaterial(true);

  // the layer textures load in the background; flat colours until then
  let loading = null;
  function loadTextures() {
    loading ??= (async () => {
      const loader = new THREE.ImageLoader();
      const canvas = document.createElement('canvas');
      canvas.width = canvas.height = SIZE;
      const ctx = canvas.getContext('2d', { willReadFrequently: true });
      const arrays = [];
      for (const kind of ['diff', 'nor_gl']) {
        const buf = new Uint8Array(SIZE * SIZE * 4 * SOIL_LAYERS.length);
        for (const [i, [name]] of SOIL_LAYERS.entries()) {
          const img = await loader.loadAsync(asset(`soil/${name}_${kind}_1k.jpg`));
          ctx.drawImage(img, 0, 0, SIZE, SIZE);
          buf.set(ctx.getImageData(0, 0, SIZE, SIZE).data, i * SIZE * SIZE * 4);
        }
        const t = new THREE.DataArrayTexture(buf, SIZE, SIZE, SOIL_LAYERS.length);
        t.format = THREE.RGBAFormat;
        t.wrapS = t.wrapT = THREE.RepeatWrapping;
        t.minFilter = THREE.LinearMipmapLinearFilter;
        t.magFilter = THREE.LinearFilter;
        t.generateMipmaps = true;
        t.anisotropy = 4;
        if (kind === 'diff') t.colorSpace = THREE.SRGBColorSpace;
        t.needsUpdate = true;
        arrays.push(t);
      }
      soilUniforms.k16sCol.value = arrays[0];
      soilUniforms.k16sNrm.value = arrays[1];
      soilUniforms.k16sReady.value = 1;
    })().catch((e) => console.warn('soil textures', e));
    return loading;
  }

  // ---------------------------------------------------------------- meshes
  const surface = new THREE.Mesh(new THREE.BufferGeometry(), surfaceMat);
  surface.receiveShadow = true;
  surface.frustumCulled = false;
  surface.visible = false;
  scene.add(surface);

  // one cell of the map mesh is drawn when a corner changed and its centre is outside the house (the cells in the
  // wall thickness would show as steps behind a wall hole; the soil plates stand there)
  function cellShown(i, k) {
    const a = k * NX + i;
    if (!(dug[a] | dug[a + 1] | dug[a + NX] | dug[a + NX + 1])) return false;
    return !inHouse(X0 + (i + 1) * CELL, Z0 + (k + 1) * CELL);
  }
  const at = (a) => baseH[a] + dh[a];
  function buildSurface() {
    const pos = [], nrm = [], idx = [];
    const _n = new THREE.Vector3();
    for (let tk = 0; tk < TZ; tk++) {
      for (let ti = 0; ti < TX; ti++) {
        if (!tileDug[tk * TX + ti]) continue;
        const base = pos.length / 3;
        const iEnd = Math.min(NX - 1, ti * TILE + TILE), kEnd = Math.min(NZ - 1, tk * TILE + TILE);
        const w = iEnd - ti * TILE + 1;
        for (let k = tk * TILE; k <= kEnd; k++) {
          for (let i = ti * TILE; i <= iEnd; i++) {
            const x = X0 + (i + 0.5) * CELL, z = Z0 + (k + 0.5) * CELL;
            pos.push(x, at(k * NX + i), z);
            const l = at(k * NX + Math.max(0, i - 1)), r = at(k * NX + Math.min(NX - 1, i + 1));
            const d = at(Math.max(0, k - 1) * NX + i), u = at(Math.min(NZ - 1, k + 1) * NX + i);
            _n.set(l - r, 2 * CELL, d - u).normalize();
            nrm.push(_n.x, _n.y, _n.z);
          }
        }
        for (let k = tk * TILE; k < kEnd; k++) {
          for (let i = ti * TILE; i < iEnd; i++) {
            if (!cellShown(i, k)) continue;
            const a = base + (k - tk * TILE) * w + (i - ti * TILE);
            idx.push(a, a + w, a + 1, a + 1, a + w, a + w + 1);
          }
        }
      }
    }
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
    g.setAttribute('normal', new THREE.Float32BufferAttribute(nrm, 3));
    g.setIndex(idx);
    surface.geometry.dispose();
    surface.geometry = g;
    surface.visible = idx.length > 0;
  }

  // soil plates against the outer faces of the basement walls (they face into the house)
  const plates = (() => {
    const e = 0.01, y0 = FOOTING, y1 = GROUND + RIM_MAX;
    const { x0, x1, z0, z1 } = HOUSE;
    const quads = [
      [[x0, z0 - e], [x1, z0 - e], [0, 0, 1]],
      [[x1, z1 + e], [x0, z1 + e], [0, 0, -1]],
      [[x0 - e, z1], [x0 - e, z0], [1, 0, 0]],
      [[x1 + e, z0], [x1 + e, z1], [-1, 0, 0]],
    ];
    const pos = [], nrm = [];
    for (const [[ax, az], [bx, bz], n] of quads) {
      // the front face of a quad looks along n: a, b seen from inside the house, left to right
      const v = [[ax, y0, az], [bx, y0, bz], [bx, y1, bz], [ax, y1, az]];
      for (const j of [0, 1, 2, 0, 2, 3]) { pos.push(...v[j]); nrm.push(...n); }
    }
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
    g.setAttribute('normal', new THREE.Float32BufferAttribute(nrm, 3));
    const m = new THREE.Mesh(g, plateMat);
    m.receiveShadow = true;
    m.frustumCulled = false;
    scene.add(m);
    return m;
  })();

  // ---------------------------------------------------------------- collision
  const _n = new THREE.Vector3();
  /**
   * Soil round a sphere (centre `c`, radius `r`): returns the depth of the sphere in the soil (0 = free) and sets
   * `normal` to the direction out of it. Air is above the surface and inside the house above the footing.
   */
  function soilDepth(c, r, normal) {
    if (c.y - r > baseY(c.x, c.z) + RIM_MAX || inBlocked(c.x, c.z)) return 0;
    const hd = houseDist(c.x, c.z);
    const nearHouse = hd < r + 0.05 && c.y - r < GROUND;
    if (!nearHouse && !near(c.x - r, c.z - r, c.x + r, c.z + r)) return 0;
    // air above the surface (the plane through the surface point under the centre; for a point in the house, the
    // surface just outside its nearest outer wall: a hole in the wall leads there)
    outside(c.x, c.z, _o);
    normalAt(_o[0], _o[1], _n);
    let air = (c.y - surfaceY(_o[0], _o[1])) * _n.y;
    normal.copy(_n);
    // air inside the house, above the footing
    let house;
    if (inHouse(c.x, c.z)) house = Math.min(c.x - HOUSE.x0, HOUSE.x1 - c.x, c.z - HOUSE.z0, HOUSE.z1 - c.z);
    else house = -hd;
    const hy = c.y - FOOTING;
    const h = Math.min(house, hy);
    if (h > air) {
      air = h;
      if (hy < house) normal.set(0, 1, 0);
      else {
        // into the house from the nearest outer face
        const dx0 = c.x - HOUSE.x0, dx1 = HOUSE.x1 - c.x, dz0 = c.z - HOUSE.z0, dz1 = HOUSE.z1 - c.z;
        const m = Math.min(dx0, dx1, dz0, dz1);
        normal.set(m === dx0 ? 1 : m === dx1 ? -1 : 0, 0, m === dz0 ? 1 : m === dz1 ? -1 : 0);
      }
    }
    return Math.max(0, r - air);
  }

  const _p = new THREE.Vector3();
  const soilAt = (p) => !inCore(p.x, p.z) && !inBlocked(p.x, p.z) && p.y < surfaceY(...outside(p.x, p.z, _o));
  /** Distance along the ray to the soil (the changed ground or the soil behind a basement wall), not over `max`. */
  function raycast(ray, max, normal) {
    const o = ray.origin, d = ray.direction;
    let best = Infinity;
    // the soil plates: where the ray leaves the house rectangle below the surface
    if (inHouse(o.x, o.z)) {
      let t = Infinity, nx = 0, nz = 0;
      const face = (s, x, z) => { if (s < t) { t = s; nx = x; nz = z; } };
      if (d.x > 1e-6) face((HOUSE.x1 - o.x) / d.x, -1, 0);
      if (d.x < -1e-6) face((HOUSE.x0 - o.x) / d.x, 1, 0);
      if (d.z > 1e-6) face((HOUSE.z1 - o.z) / d.z, 0, -1);
      if (d.z < -1e-6) face((HOUSE.z0 - o.z) / d.z, 0, 1);
      if (t < max) {
        ray.at(t, _p);
        if (_p.y > FOOTING && _p.y < surfaceY(_p.x - nx * 0.15, _p.z - nz * 0.15)) {
          best = t;
          normal?.set(nx, 0, nz);
        }
      }
    }
    if (!craters.length) return best;
    // the changed ground: march through the changed tiles, below the highest rim
    let t0 = 0, t1 = Math.min(max, best);
    const ceil = top + RIM_MAX;
    if (o.y > ceil) {
      if (d.y >= 0) return best;
      t0 = (ceil - o.y) / d.y;
    }
    if (d.y > 0) t1 = Math.min(t1, (ceil - o.y) / d.y);
    let prev = t0, t = t0, steps = 0;
    while (t <= t1 && steps++ < 600) {
      ray.at(t, _p);
      if (!inMap(_p.x, _p.z)) break;
      if (!tileAt(_p.x, _p.z)) {
        // jump to the next tile
        const s = CELL * TILE;
        const fx = (_p.x - X0) / s, fz = (_p.z - Z0) / s;
        const ex = d.x > 0 ? (Math.floor(fx) + 1 - fx) * s / d.x : d.x < 0 ? (fx - Math.floor(fx)) * s / -d.x : Infinity;
        const ez = d.z > 0 ? (Math.floor(fz) + 1 - fz) * s / d.z : d.z < 0 ? (fz - Math.floor(fz)) * s / -d.z : Infinity;
        prev = t;
        t += Math.min(ex, ez, 4) + 1e-3;
        continue;
      }
      if (soilAt(_p)) {
        // between prev (air) and t (soil)
        let a = prev, b = t;
        for (let j = 0; j < 10; j++) {
          const m = (a + b) / 2;
          if (soilAt(ray.at(m, _p))) b = m;
          else a = m;
        }
        if (b < best) {
          best = b;
          if (normal) {
            ray.at(b, _p);
            normalAt(_p.x, _p.z, normal);
            if (normal.dot(d) > 0) normal.negate();
          }
        }
        break;
      }
      prev = t;
      t += 0.06;
    }
    return best;
  }

  // Rapier: the changed ground and the soil plates inside the cell `box`, as [a, b, c] triples
  function staticParts(box, out) {
    if (box.min.y > top + RIM_MAX || box.max.y < bottom - DEEPEST) return;
    const V = (x, z) => new THREE.Vector3(x, surfaceY(x, z), z);
    if (near(box.min.x, box.min.z, box.max.x, box.max.z)) {
      const i0 = Math.max(0, Math.floor((box.min.x - X0) / CELL - 0.5)), i1 = Math.min(NX - 2, Math.ceil((box.max.x - X0) / CELL - 0.5));
      const k0 = Math.max(0, Math.floor((box.min.z - Z0) / CELL - 0.5)), k1 = Math.min(NZ - 2, Math.ceil((box.max.z - Z0) / CELL - 0.5));
      for (let k = k0; k < k1; k++) {
        for (let i = i0; i < i1; i++) {
          if (!cellShown(i, k)) continue;
          const xa = X0 + (i + 0.5) * CELL, za = Z0 + (k + 0.5) * CELL, xb = xa + CELL, zb = za + CELL;
          const a = V(xa, za), b = V(xb, za), c = V(xa, zb), e = V(xb, zb);
          out.push([a, c, b], [b, c, e]);
        }
      }
    }
    // plates, in 0.5 m columns up to the surface outside the wall
    const col = (ax, az, bx, bz, ox, oz) => {
      const top = Math.min(surfaceY(ax + ox, az + oz), surfaceY(bx + ox, bz + oz));
      if (top <= FOOTING) return;
      const a = new THREE.Vector3(ax, FOOTING, az), b = new THREE.Vector3(bx, FOOTING, bz);
      const c = new THREE.Vector3(bx, top, bz), e = new THREE.Vector3(ax, top, az);
      out.push([a, b, c], [a, c, e]);
    };
    const { x0, x1, z0, z1 } = HOUSE;
    for (const [fixed, lo, hi, alongX, out_] of [[z0, x0, x1, true, -0.15], [z1, x0, x1, true, 0.15], [x0, z0, z1, false, -0.15], [x1, z0, z1, false, 0.15]]) {
      const inBox = alongX ? fixed >= box.min.z && fixed <= box.max.z : fixed >= box.min.x && fixed <= box.max.x;
      if (!inBox) continue;
      const a0 = Math.max(lo, alongX ? box.min.x : box.min.z), a1 = Math.min(hi, alongX ? box.max.x : box.max.z);
      for (let s = a0; s < a1; s += 0.5) {
        const e = Math.min(a1, s + 0.5);
        if (alongX) col(s, fixed, e, fixed, 0, out_);
        else col(fixed, s, fixed, e, out_, 0);
      }
    }
  }

  return {
    texture,
    baseY,
    /** The highest base ground on the map. */
    top,
    surfaceY,
    dugAt,
    near,
    normalAt,
    soilDepth,
    raycast,
    staticParts,
    loadTextures,
    get count() { return craters.length; },
    get gen() { return gen; },
    /** Applies one blast to the ground; returns true when the ground changed. */
    crater(x, y, z, r, rebuild = true) {
      const box = carve(x, y, z, r);
      if (!box) return false;
      craters.push([x, y, z, r]);
      gen++;
      refreshBox(box);
      if (rebuild) buildSurface();
      loadTextures();
      return true;
    },
    /** The craters of `welcome` (in server order). */
    set(list) {
      this.clear();
      for (const [x, y, z, r] of list) this.crater(x, y, z, r, false);
      buildSurface();
    },
    clear() {
      if (!craters.length) return;
      craters.length = 0;
      gen++;
      dh.fill(0);
      dirt.fill(0);
      dug.fill(0);
      tileDug.fill(0);
      data.fill(0);
      baseData();
      texture.needsUpdate = true;
      buildSurface();
    },
    plates,
    surface,
  };
}
