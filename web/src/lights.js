import * as THREE from 'three';

// Lamps, wall switches and the electrical panels of the stair halls.
//
// The build script puts them into k16_meta.json (`lamps`, `switches`, `panels`); the index of a lamp and of a switch
// is the same on all clients and on the server. The models are in lights.glb (blender/build_lights.py).
//
// Light: each building material gets the light of the lamps of its own room from 2 textures (`patch`). A grid of
// 5 cm cells for each level tells which 2 lamps shine on a point, so the light does not go through walls and no
// shader has a light count. This light has no shadows. The 3 lamps nearest to the camera are also real point lights
// with cube shadow maps; their part of the texture light fades out while the real light fades in.
//
// Short lights (`flash`): the flash of a shot, the motor of a rocket, a blast, an electric arc. Up to 6 of them shine in the same
// shader, without shadows. The same grid keeps a short light in the rooms that it is in.
//
// Schedule: at night the lamps of the flats go on and off by a hash of the flat, the switch and the day, the same
// on all clients. A switch that a player used wins until the next edge of the schedule.
//
// Panels: each stair panel has 2 leaves that open and close, and 4 meters. A meter feeds the lamps of one flat of
// its floor (the landing bulb for the 4th). A meter that a player switched off or that a shot broke gives no power.
// The index of a meter is 4 x panel + n.

const LEVELS = ['B1', 'F1', 'F2', 'F3', 'F4', 'F5', 'AT'];
const FH = 2.8, CEIL = 2.58;                          // floor to floor, floor to ceiling (build_k16.py)
const GRID_W = 1288, GRID_H = 204, CELL = 0.05, GRID_MIN = -0.2;     // 64.4 x 10.2 m for each level
const ATTIC = 13.9;                                   // above this height no lamp shines
const POOL = 3;                                       // real lights with shadows
const REAL_REACH = 14, KEEP = 1.5, FADE_S = 0.3;
const CAST_NEAR = 4;                                  // a body nearer than this to a lamp casts a shadow also from another room (a doorway)
const FAR = 60, MID = 22;                             // fixtures: nothing farther than FAR, only the lit glass farther than MID
const BOUNCE = 0.35;                                  // part of the light that the room reflects
// The body of house 16 (x0, y0, z0, x1, y1, z1), 0.3 m inside the facades: it hides the yard lamps and the flashes in
// the open air from the yard behind it. The facades, their reveals and the balconies stay outside it.
const HOUSE = [0.3, -2.4, 0.3, 63.7, 13.7, 9.5];
const OUT_MAX = 6;
const FX_MAX = 6;                                     // short lights in the shaders: the strongest at the camera
const FX_CAP = 24;                                    // a surface at a flash does not burn out: its light rises to this
const PANEL_OPEN = -100 * Math.PI / 180;              // the leaves turn about the hinge (model y) when open
const PANEL_SPEED = 4;                                // rad/s
const LEAF_Z = 0.113, LEAF_W = 0.44, LEAF_H = 0.43;   // front of the closed leaves; size of a leaf pair
// The meters in the axes of the panel model (x right as seen from the front, y up, z out of the wall): the centre of
// the dial and the flat side that it feeds (null = the landing bulb). From the landing the east flat (3 rooms) is on
// the left, the west flat (2 rooms) on the right.
const METERS = [[-0.255, -0.020, 'R'], [-0.110, -0.020, 'L'], [-0.255, -0.250, 'M'], [-0.110, -0.250, null]];
const METER_Z = 0.093, METER_R = 0.065;               // dial face; radius of the head
const ARC_OUT = 0.15;                                 // the light of an electric arc is this far in front of it

/**
 * `at` = the light source in the axes of the fixture (x, y up, z out of the wall); `hit` = radius and `half` = half
 * length along x of the shape that a bullet breaks; `start` = a fluorescent tube (it blinks when it goes on);
 * `warm` = seconds to the full light; `bulb` = a bare bulb (a broken one has no glass); `real: false` = never a real
 * light with shadows (the cube map of a lamp with a long range holds the whole facade).
 */
export const LAMP_KINDS = {
  chandelier: { color: 0xffb469, power: 6.0, range: 9, glow: 2.2, at: [0, -0.25, 0], hit: 0.30, half: 0 },
  abazhur: { color: 0xff9a4d, power: 3.4, range: 7, glow: 1.6, at: [0, -0.47, 0], hit: 0.24, half: 0 },
  plafond: { color: 0xffc98a, power: 3.2, range: 7, glow: 2.0, at: [0, -0.10, 0], hit: 0.15, half: 0 },
  bulb_ceiling: { color: 0xffb469, power: 2.6, range: 7, glow: 5, at: [0, -0.38, 0], hit: 0.07, half: 0, bulb: true },
  bulb_wall: { color: 0xffb469, power: 2.6, range: 7, glow: 5, at: [0, 0.075, 0.10], hit: 0.07, half: 0, bulb: true },
  fluor_wood: { color: 0xffc266, power: 5.0, range: 8, glow: 1.8, at: [0, -0.13, 0], hit: 0.13, half: 0.55, start: true },
  fluor_flat: { color: 0xf2f3d6, power: 5.5, range: 8, glow: 2.0, at: [0, -0.09, 0], hit: 0.13, half: 0.55, start: true },
  bulkhead: { color: 0xffc98a, power: 2.4, range: 8, glow: 2.5, at: [0, -0.06, 0], hit: 0.11, half: 0 },
  street: { color: 0xffb057, power: 30, range: 26, glow: 4, at: [0, 7.15, 1.45], hit: 0.30, half: 0, warm: 8, real: false },
};

/**
 * Short lights. `power` and `range` as a lamp; `life` = seconds to dark (the light falls with the square of the rest
 * of its life); `tail` = a second, slower part (the fire after the flash); `flicker` = the part of the power that
 * changes at random; `hold` = the light stays until `end()`.
 */
export const FLASHES = {
  pm: { color: 0xffc98a, power: 5, range: 7, life: 0.06 },
  ak74m: { color: 0xffc27a, power: 8, range: 9, life: 0.06 },
  svd: { color: 0xffc27a, power: 11, range: 10, life: 0.07 },
  rpg7: { color: 0xffb060, power: 70, range: 16, life: 0.16 },                    // the launch: flame at both ends of the tube
  rocket: { color: 0xffa050, power: 60, range: 14, flicker: 0.3, hold: true },    // the motor of the PG-7V in flight
  // a shaped charge: a short white flash and little fire
  heat: { color: 0xfff2dc, power: 320, range: 24, life: 0.09, tail: { color: 0xff8a3a, power: 45, life: 0.5 } },
  c4: { color: 0xffe2b0, power: 900, range: 40, life: 0.14, tail: { color: 0xff7a2a, power: 160, life: 0.9 } },
  arc: { color: 0xc4d6ff, power: 8, range: 4, life: 0.07 },                     // an electric arc (`flare`): one crackle
  rico: { color: 0xffd08a, power: 1.5, range: 2.5, life: 0.04 },                // sparks of a bullet ricochet
  glance: { color: 0xffc070, power: 30, range: 8, life: 0.12 },                 // a rocket glancing off
};
const flashLife = (d) => Math.max(d.life ?? 0, d.tail?.life ?? 0);
const flashRgb = new Map();      // colour number -> THREE.Color in the working colour space
const rgbOf = (hex) => flashRgb.get(hex) ?? flashRgb.set(hex, new THREE.Color(hex)).get(hex);

// Integer hash of 3 numbers -> [0, 1): the same on all clients.
function hash(a, b = 0, c = 0) {
  let h = Math.imul(a | 0, 0x9e3779b1) ^ Math.imul((b | 0) + 0x7f4a7c15, 0x85ebca6b) ^ Math.imul((c | 0) + 0x165667b1, 0xc2b2ae35);
  h ^= h >>> 16; h = Math.imul(h, 0x7feb352d);
  h ^= h >>> 15; h = Math.imul(h, 0x846ca68b);
  h ^= h >>> 16;
  return (h >>> 0) / 4294967296;
}

const roomType = (name) => (/^Комната/.test(name) ? 'room' : name === 'Кухня' ? 'kitchen' : /Прихожая|Коридор/.test(name) ? 'hall' : 'bath');

// Level row of the grid for a point, as the GLSL below.
function gridRow(x, y, z) {
  const xw = ((x % 16) + 16) % 16;
  if (xw > 6.4 && xw < 9.6 && z < 4.9) return Math.min(6, Math.max(0, Math.floor((y + 0.6) / FH) + 1));     // stair hall: between 2 bulbs
  return y < -0.11 ? 0 : Math.min(6, Math.floor((y + 0.11) / FH) + 1);
}

const PARS_GLSL = /* glsl */ `
uniform highp sampler2D k16LGrid;
uniform highp sampler2D k16LData;
uniform vec4 k16LOutPos[${OUT_MAX}];
uniform vec3 k16LOutCol[${OUT_MAX}];
uniform vec4 k16LFxPos[${FX_MAX}];      // place, range
uniform vec4 k16LFxCol[${FX_MAX}];      // light; w: 1 = it is in the open air, 2 = in a part of the house without lamps
uniform vec4 k16LFxZone[${FX_MAX}];     // the lamps (id of the grid) of the rooms that it is in
uniform int k16LFxN;
uniform float k16LHouse;                // 1 = house 16 stands
const vec3 k16HouseMin = vec3(${HOUSE.slice(0, 3).map((v) => v.toFixed(2)).join(', ')});
const vec3 k16HouseMax = vec3(${HOUSE.slice(3).map((v) => v.toFixed(2)).join(', ')});
// The segment from the light a to the surface b (world) goes into the standing house 16. A light in the house hides nothing.
bool k16Behind(vec3 a, vec3 b) {
  if (k16LHouse < 0.5) return false;
  vec3 d = b - a;
  d = mix(d, vec3(1e-4), lessThan(abs(d), vec3(1e-4)));
  vec3 t0 = (k16HouseMin - a) / d, t1 = (k16HouseMax - a) / d;
  vec3 tn = min(t0, t1), tf = max(t0, t1);
  float n = max(max(tn.x, tn.y), tn.z), f = min(min(tf.x, tf.y), tf.z);
  return n < f && n > 0.0 && n < 1.0;
}
// The light of lamp id - 1 at the view-space point p; false for id 0 (no lamp).
bool k16LampLight(float id, vec3 p, out IncidentLight light, out vec3 bounce) {
  if (id < 0.5) return false;
  int row = int(id) - 1;
  vec4 a = texelFetch(k16LData, ivec2(0, row), 0);
  vec3 l = (viewMatrix * vec4(a.xyz, 1.0)).xyz - p;
  float d = length(l);
  light.direction = l / max(d, 1e-4);
  light.color = texelFetch(k16LData, ivec2(1, row), 0).rgb * getDistanceAttenuation(d, a.w, 2.0);
  light.visible = true;
  bounce = texelFetch(k16LData, ivec2(2, row), 0).rgb;
  return true;
}
`;

const MAIN_GLSL = /* glsl */ `
{
  vec3 k16wp = ((vec4(geometryPosition, 1.0) - viewMatrix[3]) * viewMatrix).xyz;
  vec2 k16g = (k16wp.xz - ${GRID_MIN.toFixed(1)}) * ${(1 / CELL).toFixed(1)};
  bool k16In = k16g.x >= 0.0 && k16g.x < ${GRID_W.toFixed(1)} && k16g.y >= 0.0 && k16g.y < ${GRID_H.toFixed(1)};
  bool k16Any = false;
  float k16A = 0.0, k16B = 0.0;
  vec3 k16Irr = vec3(0.0), k16Bounce;
  if (k16In && k16wp.y < ${ATTIC.toFixed(1)}) {
    float k16xw = mod(k16wp.x, 16.0);
    bool k16Stair = k16xw > 6.4 && k16xw < 9.6 && k16wp.z < 4.9;
    float k16Row = k16Stair ? clamp(floor((k16wp.y + 0.6) / ${FH.toFixed(1)}) + 1.0, 0.0, 6.0)
      : (k16wp.y < -0.11 ? 0.0 : min(6.0, floor((k16wp.y + 0.11) / ${FH.toFixed(1)}) + 1.0));
    vec4 k16c = floor(texelFetch(k16LGrid, ivec2(int(k16g.x), int(k16g.y) + int(k16Row) * ${GRID_H}), 0) * 255.0 + 0.5);
    k16A = k16c.r + k16c.g * 256.0;
    k16B = k16c.b + k16c.a * 256.0;
    k16Any = k16A + k16B > 0.5;
    if (k16LampLight(k16A, geometryPosition, directLight, k16Bounce)) {
      RE_Direct(directLight, geometryPosition, geometryNormal, geometryViewDir, geometryClearcoatNormal, material, reflectedLight);
      k16Irr += k16Bounce;
    }
    if (k16LampLight(k16B, geometryPosition, directLight, k16Bounce)) {
      RE_Direct(directLight, geometryPosition, geometryNormal, geometryViewDir, geometryClearcoatNormal, material, reflectedLight);
      k16Irr += k16Bounce;
    }
  }
  // the lamps of the yard: all that is outside the rooms (the yard, the facades with their reveals, the balconies)
  bool k16Out = !k16In || k16wp.z < 0.16 || k16wp.z > 9.64 || k16wp.x < 0.16 || k16wp.x > 63.84;
  if (!k16Any && k16Out) {
    for (int i = 0; i < ${OUT_MAX}; i++) {
      vec3 l = (viewMatrix * vec4(k16LOutPos[i].xyz, 1.0)).xyz - geometryPosition;
      float d = length(l);
      if (d < k16LOutPos[i].w && !k16Behind(k16LOutPos[i].xyz, k16wp)) {
        directLight.direction = l / max(d, 1e-4);
        directLight.color = k16LOutCol[i] * getDistanceAttenuation(d, k16LOutPos[i].w, 2.0);
        directLight.visible = true;
        RE_Direct(directLight, geometryPosition, geometryNormal, geometryViewDir, geometryClearcoatNormal, material, reflectedLight);
      }
    }
  }
  // A surface near a lamp does not burn out: above half of K16L_CAP the light rises more and more slowly to it.
  float k16Top = max(max(reflectedLight.directDiffuse.r, reflectedLight.directDiffuse.g), reflectedLight.directDiffuse.b);
  float k16Knee = 0.5 * K16L_CAP;
  if (k16Top > k16Knee) reflectedLight.directDiffuse *= (k16Knee + k16Knee * (1.0 - exp((k16Knee - k16Top) / k16Knee))) / k16Top;
  #ifdef K16L_FIXTURE
  reflectedLight.directSpecular = min(reflectedLight.directSpecular, vec3(K16L_CAP));
  #endif
  // The short lights of shots, rockets and blasts. A light shines only in its own rooms: not through a wall.
  for (int i = 0; i < ${FX_MAX}; i++) {
    if (i >= k16LFxN) break;
    vec3 k16l = k16LFxPos[i].xyz - k16wp;
    float k16d2 = dot(k16l, k16l), k16r2 = k16LFxPos[i].w * k16LFxPos[i].w;
    if (k16d2 >= k16r2) continue;
    vec4 k16z = k16LFxZone[i];
    float k16o = k16LFxCol[i].w;
    bool k16See = k16Any
      ? (k16A > 0.5 && any(equal(k16z, vec4(k16A)))) || (k16B > 0.5 && any(equal(k16z, vec4(k16B))))
      : (k16Out ? mod(k16o, 2.0) > 0.5 && !k16Behind(k16LFxPos[i].xyz, k16wp) : k16o > 1.5);
    if (!k16See) continue;
    float k16w = 1.0 - k16d2 * k16d2 / (k16r2 * k16r2);
    vec3 k16e = k16LFxCol[i].rgb * (k16w * k16w / max(k16d2, 0.04));
    k16e /= 1.0 + max(k16e.r, max(k16e.g, k16e.b)) / ${FX_CAP.toFixed(1)};
    directLight.direction = normalize((viewMatrix * vec4(k16l, 0.0)).xyz);
    directLight.color = k16e;
    directLight.visible = true;
    RE_Direct(directLight, geometryPosition, geometryNormal, geometryViewDir, geometryClearcoatNormal, material, reflectedLight);
  }
  #if defined( RE_IndirectDiffuse )
  irradiance += k16Irr;
  #endif
}
`;

/**
 * @param {object} o
 * @param {THREE.WebGLRenderer} o.renderer
 * @param {THREE.Scene} o.scene
 * @param {THREE.Camera} o.camera
 * @param {object} o.meta          k16_meta.json (`lamps`, `switches`, `panels`)
 * @param {number} o.fpLayer       layer of the first-person arms: the real lights shine on it
 * @param {object} o.autumn        autumn.js: `state()` (the clock), `sun`, `light`
 */
export function setupLights({ renderer, scene, camera, meta, fpLayer, autumn }) {
  let world = null, destruction = null, audio = null, fx = null;      // `attach`
  let T = autumn.state().abs;        // game hours
  let dark = false;                  // the house falls: no power
  let mode = 0;                      // 0 = the house stands, 1 = it falls (the fixtures follow their cells), 2 = ruins
  let holeCount = 0;

  // ---------------------------------------------------------------- lamps, switches, panels
  const restOf = (p, r) => new THREE.Matrix4().makeRotationY(r).setPosition(p[0], p[1], p[2]);
  const cellOf = (p, lvl) => Math.min(3, Math.max(0, Math.floor(p[0] / 16))) * LEVELS.length + LEVELS.indexOf(lvl);

  const lamps = meta.lamps.map((m, i) => {
    const def = LAMP_KINDS[m.k];
    const c = Math.cos(m.r), s = Math.sin(m.r), [ox, oy, oz] = def.at;
    const [x0, x1, z0, z1] = m.rooms[0] ?? [0, 0, 0, 0];
    const w = x1 - x0, l = z1 - z0;
    return {
      i, k: m.k, def, p: m.p, r: m.r, lvl: m.lvl, li: LEVELS.indexOf(m.lvl), rooms: m.rooms, sw: m.sw,
      stair: !!m.stair, column: m.column ?? -1, out: !!m.out, dead: !!m.dead, apt: m.apt, name: m.name,
      rest: restOf(m.p, m.r), cell: m.out ? -1 : cellOf(m.p, m.lvl),
      pos: new THREE.Vector3(m.p[0] + ox * c + oz * s, m.p[1] + oy, m.p[2] - ox * s + oz * c),      // the light source
      axis: new THREE.Vector3(c, 0, -s), color: new THREE.Color(def.color),
      bounce: m.out ? 0 : BOUNCE * 4 * Math.PI / (2 * (w * l + CEIL * w + CEIL * l)),
      blinker: !!def.start && hash(i, 7) < 0.06,      // a worn tube: it blinks all the time
      on: false, broken: false, gone: false, tier: 0,
      lit: false, level: 0, w: 0, slot: false, flick: 0, hold: 0, warm: -1, score: 0, outIndex: -1, parts: [],
    };
  });
  const switches = meta.switches.map((m, i) => ({
    i, p: m.p, r: m.r, lamps: m.lamps, rest: restOf(m.p, m.r), cell: cellOf(m.p, lamps[m.lamps[0]].lvl), li: lamps[m.lamps[0]].li,
    pos: new THREE.Vector3().fromArray(m.p), normal: new THREE.Vector3(Math.sin(m.r), 0, Math.cos(m.r)),
    gone: false, tier: 0, parts: [],
  }));
  const panels = meta.panels.map((m, i) => {
    const li = Math.min(5, Math.floor(m.p[1] / FH) + 1), rest = restOf(m.p, m.r);
    return {
      i, p: m.p, r: m.r, rest, inv: rest.clone().invert(), cell: cellOf(m.p, LEVELS[li]), li, stair: true, gone: false, tier: 0, parts: [],
      pos: new THREE.Vector3().fromArray(m.p), normal: new THREE.Vector3(Math.sin(m.r), 0, Math.cos(m.r)), open: false, angle: 0,
    };
  });
  const meters = panels.flatMap((pn) => METERS.map(([x, y, side], n) => ({
    i: pn.i * 4 + n, panel: pn, n, apt: side && `${'ABCD'[Math.floor(pn.p[0] / 16)]}-${LEVELS[pn.li]}-${side}`,
    pos: new THREE.Vector3(x, y, METER_Z).applyMatrix4(pn.rest), off: false, broken: false, lamps: [],
  })));
  // the meter of each lamp: a lamp of a flat, or the landing bulb of a floor; the others have none
  const meterOfApt = new Map(meters.filter((m) => m.apt).map((m) => [m.apt, m]));
  for (const l of lamps) {
    const sec = Math.floor(l.p[0] / 16);
    l.meter = l.apt ? meterOfApt.get(l.apt) ?? null
      : l.stair && l.column >= 1 ? meters.find((m) => !m.apt && m.panel.li === l.column && Math.floor(m.panel.p[0] / 16) === sec) ?? null : null;
    l.meter?.lamps.push(l);
  }

  // A unit of the schedule: one switch with its lamps, or a lamp without a switch. units[j] = switch j.
  const aptIds = new Map();
  const units = meta.switches.map((s, j) => {
    const first = lamps[s.lamps[0]];
    if (first.apt && !aptIds.has(first.apt)) aptIds.set(first.apt, aptIds.size);
    return { id: j, sw: j, lamps: s.lamps, type: first.apt ? 'flat' : 'none', room: roomType(first.name), apt: aptIds.get(first.apt) ?? -1, on: false, override: null };
  });
  for (const l of lamps) {
    if (l.sw >= 0) continue;
    units.push({ id: 1000 + l.i, sw: -1, lamps: [l.i], type: l.out || (l.stair && l.column >= 1) ? 'common' : 'none', room: '', apt: -1, on: false, override: null });
  }

  // ---------------------------------------------------------------- textures: which lamps shine where
  const grid = new Uint8Array(GRID_W * GRID_H * LEVELS.length * 4);
  const setCell = (o, slot, i) => {
    grid[o + slot * 2] = (i + 1) & 255;
    grid[o + slot * 2 + 1] = (i + 1) >> 8;
  };
  const cells = (lo, hi, n) => [Math.max(0, Math.ceil((lo - GRID_MIN) / CELL - 0.5)), Math.min(n - 1, Math.floor((hi - GRID_MIN) / CELL - 0.5))];
  for (const l of lamps) {
    if (l.stair || l.out) continue;
    for (const [x0, x1, z0, z1] of l.rooms) {
      const [i0, i1] = cells(x0, x1, GRID_W), [k0, k1] = cells(z0, z1, GRID_H);
      for (let k = k0; k <= k1; k++) {
        for (let i = i0; i <= i1; i++) {
          const o = 4 * (i + GRID_W * (k + l.li * GRID_H));
          const a = grid[o] + grid[o + 1] * 256;
          if (!a) setCell(o, 0, l.i);
          else if (a !== l.i + 1) setCell(o, 1, l.i);
        }
      }
    }
  }
  // the stair halls are open from the basement to the 5th floor: a point gets the bulb below it and the bulb above it
  for (let sec = 0; sec < 4; sec++) {
    const bulbs = lamps.filter((l) => l.stair && Math.floor(l.p[0] / 16) === sec);
    const [i0, i1] = cells(16 * sec + 6.4, 16 * sec + 9.6, GRID_W), [k0, k1] = cells(0, 4.9, GRID_H);
    for (let row = 0; row < LEVELS.length; row++) {
      const below = bulbs.find((l) => l.column === row - 1), above = bulbs.find((l) => l.column === row);
      for (let k = k0; k <= k1; k++) {
        for (let i = i0; i <= i1; i++) {
          const o = 4 * (i + GRID_W * (k + row * GRID_H));
          grid[o] = grid[o + 1] = grid[o + 2] = grid[o + 3] = 0;
          if (below) setCell(o, 0, below.i);
          if (above) setCell(o, 1, above.i);
        }
      }
    }
  }
  const gridTex = new THREE.DataTexture(grid, GRID_W, GRID_H * LEVELS.length, THREE.RGBAFormat, THREE.UnsignedByteType);
  gridTex.minFilter = gridTex.magFilter = THREE.NearestFilter;
  gridTex.needsUpdate = true;

  // one row for each lamp: (position, range), direct light, reflected light
  const data = new Float32Array(lamps.length * 12);
  const dataTex = new THREE.DataTexture(data, 3, lamps.length, THREE.RGBAFormat, THREE.FloatType);
  dataTex.minFilter = dataTex.magFilter = THREE.NearestFilter;
  let dataDirty = true;
  const outPos = Array.from({ length: OUT_MAX }, () => new THREE.Vector4(0, -100, 0, 0));
  const outCol = Array.from({ length: OUT_MAX }, () => new THREE.Vector3());
  let outCount = 0;
  for (const l of lamps) {
    data.set([l.pos.x, l.pos.y, l.pos.z, l.def.range], l.i * 12);
    if (l.out && outCount < OUT_MAX) {
      l.outIndex = outCount++;
      outPos[l.outIndex].set(l.pos.x, l.pos.y, l.pos.z, l.def.range);
    }
  }
  function writeRow(l) {
    const o = l.i * 12, direct = l.def.power * l.level * (1 - l.w), back = l.def.power * l.level * l.bounce;
    data[o + 4] = l.color.r * direct; data[o + 5] = l.color.g * direct; data[o + 6] = l.color.b * direct;
    data[o + 8] = l.color.r * back; data[o + 9] = l.color.g * back; data[o + 10] = l.color.b * back;
    dataDirty = true;
    if (l.outIndex >= 0) outCol[l.outIndex].set(l.color.r, l.color.g, l.color.b).multiplyScalar(direct);
  }
  const fxPos = Array.from({ length: FX_MAX }, () => new THREE.Vector4(0, -100, 0, 0));
  const fxCol = Array.from({ length: FX_MAX }, () => new THREE.Vector4());
  const fxZone = Array.from({ length: FX_MAX }, () => new THREE.Vector4());
  const fxCount = { value: 0 };
  const house = { value: 1 };
  const uniforms = {
    k16LGrid: { value: gridTex }, k16LData: { value: dataTex }, k16LOutPos: { value: outPos }, k16LOutCol: { value: outCol },
    k16LFxPos: { value: fxPos }, k16LFxCol: { value: fxCol }, k16LFxZone: { value: fxZone }, k16LFxN: fxCount, k16LHouse: house,
  };

  // ---------------------------------------------------------------- materials
  const patched = new WeakSet();
  const lit = (m) => m.isMeshStandardMaterial || m.isMeshLambertMaterial || m.isMeshPhongMaterial;
  /**
   * Adds the light of the lamps to a material (Standard, Physical, Lambert, Phong); keeps earlier patches.
   * A clone of a material has no patch: call this for each clone. `fixture` = a part of a lamp.
   */
  function patch(material, fixture = false) {
    if (!lit(material) || patched.has(material)) return;
    patched.add(material);
    const prev = material.onBeforeCompile;
    const key = `${material.customProgramCacheKey()}|k16l`;
    material.defines = { ...material.defines, K16L_CAP: fixture ? '1.0' : '1.2' };
    if (fixture) material.defines.K16L_FIXTURE = '';
    material.onBeforeCompile = (shader, r) => {
      prev.call(material, shader, r);
      Object.assign(shader.uniforms, uniforms);
      shader.fragmentShader = shader.fragmentShader
        .replace('#include <lights_pars_begin>', '#include <lights_pars_begin>\n' + PARS_GLSL)
        .replace('#include <lights_fragment_begin>', '#include <lights_fragment_begin>\n' + MAIN_GLSL);
    };
    material.customProgramCacheKey = () => key;
    material.needsUpdate = true;
  }
  const eachMaterial = (root, fn) => root.traverse((o) => {
    if (!o.material) return;
    for (const m of Array.isArray(o.material) ? o.material : [o.material]) fn(m);
  });
  const patchTree = (root) => eachMaterial(root, (m) => patch(m));
  /** Names of the lit materials below `root` that have no patch (they stay dark at night). */
  function unpatched(root = scene) {
    const names = new Set();
    eachMaterial(root, (m) => { if (lit(m) && !patched.has(m)) names.add(m.name || m.type); });
    return [...names];
  }

  // ---------------------------------------------------------------- fixtures (lights.glb)
  // One BatchedMesh for each mesh of a model. An entry = one instance: { batch, id, part, m (rest matrix) }.
  const KEY_TILT = THREE.MathUtils.degToRad(7);
  const _m = new THREE.Matrix4(), _tilt = new THREE.Matrix4();
  const batches = [];

  function addModel(glb, kind, owners) {
    if (!owners.length) return;
    const root = glb.getObjectByName(`l_${kind}`);
    if (!root) throw new Error(`lights.glb: no model l_${kind}`);
    const inv = new THREE.Matrix4().copy(root.matrixWorld).invert();
    root.traverse((o) => {
      if (!o.isMesh) return;
      const part = /_(body|glow|glass|key|door|mglass\d)(_\d+)?$/.exec(o.name)?.[1] ?? /_(body|glow|glass|key|door|mglass\d)$/.exec(o.parent.name)?.[1];
      if (!part) throw new Error(`lights.glb: ${o.name} is not a body, glow, glass, key, door or meter glass`);
      const rel = new THREE.Matrix4().multiplyMatrices(inv, o.matrixWorld);
      const variants = [];
      if (part === 'glow') {
        const def = LAMP_KINDS[kind];
        const on = o.material, off = o.material.clone();
        on.emissiveIntensity = def.glow;
        off.emissive.set(0x000000);
        off.emissiveMap = null;
        off.name = `${on.name}_off`;
        variants.push(['glowOn', on], ['glowOff', off]);
      } else variants.push([part, o.material]);
      for (const [name, material] of variants) {
        if (material.transparent) material.depthWrite = false;
        patch(material, true);
        const batch = new THREE.BatchedMesh(owners.length, o.geometry.attributes.position.count, o.geometry.index.count, material);
        const geo = batch.addGeometry(o.geometry);
        batch.castShadow = false;
        batch.receiveShadow = true;
        if (material.transparent) batch.renderOrder = 2;
        for (const owner of owners) {
          const e = { batch, id: batch.addInstance(geo), part: name, rel, m: new THREE.Matrix4().multiplyMatrices(owner.rest, rel) };
          batch.setMatrixAt(e.id, e.m);
          owner.parts.push(e);
        }
        batches.push(batch);
        scene.add(batch);
      }
    });
  }

  // `tier` of a fixture: 0 = all parts, 1 = only the glass that shines (far away), 2 = nothing (too far, behind floors)
  function partVisible(o, part) {
    if (o.gone || o.tier === 2 || (mode && (mode === 2 || o.k === 'bulkhead')) && o.k !== 'street') return false;
    if (o.tier === 1) return part === 'glowOn' && o.level > 0.3;
    if (part.startsWith('mglass')) return !meters[o.i * 4 + Number(part[6])].broken;
    if (!o.def) return true;         // a switch, a panel
    const bare = o.def.bulb && (o.broken || o.dead);      // the bulb is gone: only the socket stays
    if (part === 'glowOn') return o.level > 0.3;
    if (part === 'glowOff') return !(o.level > 0.3) && !bare;
    return part !== 'glass' || !bare;
  }
  function show(o) {
    for (const e of o.parts) e.batch.setVisibleAt(e.id, partVisible(o, e.part));
  }
  // the key of a switch: the top is in when the light is on
  function setKey(s, on) {
    for (const e of s.parts) {
      if (e.part !== 'key') continue;
      e.m.multiplyMatrices(s.rest, e.rel).multiply(_tilt.makeRotationX(on ? -KEY_TILT : KEY_TILT));
      if (mode === 0) e.batch.setMatrixAt(e.id, e.m);
    }
  }
  // the leaves of a panel: turned by `angle` about the hinge
  function setLeaves(pn) {
    for (const e of pn.parts) {
      if (e.part !== 'door') continue;
      e.m.multiplyMatrices(pn.rest, e.rel).multiply(_tilt.makeRotationY(pn.angle));
      if (mode === 0) e.batch.setMatrixAt(e.id, e.m);
    }
  }
  function swingPanels(dt) {
    for (const pn of panels) {
      const target = pn.open ? PANEL_OPEN : 0;
      if (pn.angle === target) continue;
      const s = Math.sign(target - pn.angle) * dt * PANEL_SPEED;
      pn.angle = Math.abs(target - pn.angle) <= Math.abs(s) ? target : pn.angle + s;
      setLeaves(pn);
    }
  }
  const owners = () => [lamps, switches, panels];

  /** Makes the fixtures, the switches and the panels from the loaded lights.glb. */
  function addFixtures(glb) {
    glb.updateMatrixWorld(true);
    for (const kind of Object.keys(LAMP_KINDS)) addModel(glb, kind, lamps.filter((l) => l.k === kind));
    addModel(glb, 'switch', switches);
    addModel(glb, 'panel', panels);
    for (const u of units) if (u.sw >= 0) setKey(switches[u.sw], u.on);
    for (const list of owners()) for (const o of list) show(o);
  }

  // ---------------------------------------------------------------- state of a lamp
  const anim = new Set();            // lamps whose light changes in each frame (a tube that starts, a street lamp that warms)
  function relight(l, silent = false) {
    const on = l.on && !l.broken && !l.dead && !l.gone && !dark && !(l.meter && (l.meter.off || l.meter.broken));
    if (on !== l.lit) {
      l.lit = on;
      l.flick = on && !silent && l.def.start ? 0.8 + 0.7 * Math.random() : 0;
      l.warm = on && !silent && l.def.warm ? 0 : -1;
      l.level = on && !l.flick && l.warm < 0 ? 1 : 0;
      if (on && (l.flick || l.warm >= 0 || l.blinker)) anim.add(l);
      else anim.delete(l);
      writeRow(l);
    }
    show(l);
  }
  function animate(dt) {
    for (const l of anim) {
      let level = 1;
      if (l.warm >= 0) {
        l.warm += dt;
        const k = Math.min(1, l.warm / l.def.warm);
        level = 0.1 + 0.9 * k * k;
        if (k === 1) l.warm = -1;
      } else {
        // a tube that starts blinks in short flashes; a worn tube drops out now and then
        l.hold -= dt;
        if (l.flick > 0) l.flick = Math.max(0, l.flick - dt);
        if (l.hold > 0) level = l.level;
        else if (l.flick > 0) {
          level = l.level > 0.5 ? 0 : 1;
          l.hold = level ? 0.03 + 0.05 * Math.random() : 0.05 + 0.2 * Math.random();
        } else if (l.blinker) {
          level = l.level > 0.5 && Math.random() < 0.3 ? 0.15 : 1;
          l.hold = level < 1 ? 0.04 + 0.1 * Math.random() : 0.1 + 1.5 * Math.random();
        }
      }
      if (level === 1 && l.warm < 0 && !l.flick && !l.blinker) anim.delete(l);
      if (level === l.level) continue;
      const shown = l.level > 0.3;
      l.level = level;
      writeRow(l);
      if (shown !== level > 0.3) show(l);
    }
  }

  // ---------------------------------------------------------------- schedule
  const _iv = [];
  // The intervals (game hours, start and end in turn) of a unit in the night that starts at noon of day `d`.
  function night(u, d, out) {
    const noon = 24 * d + 12;
    const add = (a, b) => out.push(noon + a, noon + b);
    if (u.type === 'common') { add(4.67, 19.33); return; }       // 16:40 .. 07:20
    if (u.type !== 'flat') return;                                // the basement: the switch only
    if (hash(u.apt, 1) < 0.10 || hash(u.apt, d, 2) >= 0.78) return;      // nobody lives here; nobody is at home
    const h1 = hash(u.id, d, 3), h2 = hash(u.id, d, 4), h3 = hash(u.id, d, 5), h4 = hash(u.id, d, 6);
    const evening = hash(u.id, d, 7), morning = hash(u.id, d, 8);
    if (u.room === 'room') {
      if (evening < 0.85) add(4.6 + 1.6 * h1, 9.5 + 3.5 * h2);
      if (morning < 0.35) add(18.0 + h3, 19.5 + 0.3 * h4);
    } else if (u.room === 'kitchen') {
      if (evening < 0.8) add(5.0 + 1.5 * h1, 7.5 + 2.5 * h2);
      if (morning < 0.5) add(17.8 + h3, 19.4 + 0.5 * h4);
    } else if (u.room === 'hall') {
      if (evening < 0.25) add(4.6 + 1.6 * h1, 10 + h2);
    } else if (evening < 0.3) add(8 + 3 * h1, 8.3 + 3 * h1);
  }
  // The switch of a player wins until the next edge of the schedule.
  function wanted(u) {
    const d = Math.floor((T - 12) / 24);
    _iv.length = 0;
    night(u, d - 1, _iv);
    night(u, d, _iv);
    let on = false, edge = -Infinity;
    for (let k = 0; k < _iv.length; k += 2) {
      const a = _iv[k], b = _iv[k + 1];
      if (T >= a && T < b) on = true;
      if (a <= T && a > edge) edge = a;
      if (b <= T && b > edge) edge = b;
    }
    return u.override && u.override.at >= edge ? u.override.on : on;
  }
  function setUnit(u, on, silent) {
    if (u.on === on) return;
    u.on = on;
    if (u.sw >= 0) setKey(switches[u.sw], on);
    for (const i of u.lamps) {
      lamps[i].on = on;
      relight(lamps[i], silent);
    }
  }
  function schedule(silent = false) {
    T = autumn.state().abs;
    for (const u of units) setUnit(u, wanted(u), silent);
  }
  schedule(true);

  // ---------------------------------------------------------------- real lights with shadows
  const slots = Array.from({ length: POOL }, () => {
    const light = new THREE.PointLight(0xffffff, 0, 8, 2);
    light.position.set(0, -100, 0);
    light.castShadow = true;
    light.layers.enable(fpLayer);
    light.shadow.mapSize.set(512, 512);
    light.shadow.camera.near = 0.05;        // a lamp under a ceiling: the ceiling is 6 cm away
    // The bias is in the depth of the cube faces: with this near plane, 0.003 would be 0.4 m at 2.5 m from the lamp
    // (light under the ceiling of the room below). The shadow pass draws back faces: a small bias is enough.
    light.shadow.bias = -0.00005;
    light.shadow.normalBias = 0.03;
    light.shadow.radius = 2;
    light.shadow.autoUpdate = false;
    light.shadow.needsUpdate = true;        // the first frame makes the map
    light.shadow.camera.layers.enable(3);   // layer 3: the shadow body of the own player (actors.js)
    scene.add(light);
    return { light, lamp: -1, want: -1, w: 0, moved: false, cast: NaN };
  });
  renderer.shadowMap.needsUpdate = true;
  autumn.sun.shadow.camera.layers.enable(3);      // the own player has a shadow from the sun too
  const _cand = [];
  let nextCaster = 0;

  const rowOf = (y) => (y < -0.11 ? 0 : Math.min(6, Math.floor((y + 0.11) / FH) + 1));
  // The 3 lamps that get a real light: the lamps of the room of the camera first, then the nearest. A floor slab
  // stops the light: only the lamps of the floor of the camera count, and in a stair hall (it is open from floor to
  // floor) also the lamps of the floor above and of the floor below.
  function assign() {
    const cam = camera.position, here = lampAt(cam.x, cam.y, cam.z), camRow = rowOf(cam.y);
    const camXw = ((cam.x % 16) + 16) % 16, camStair = camXw > 6.4 && camXw < 9.6 && cam.z > 0 && cam.z < 4.9;
    let n = 0;
    for (const l of lamps) {
      if (!l.lit || l.def.real === false) continue;
      const d = l.pos.distanceTo(cam);
      if (d > REAL_REACH || (!l.out && Math.abs(l.li - camRow) > (l.stair || camStair ? 1 : 0))) continue;
      l.score = d - (here.includes(l.i) ? 100 : 0) - (l.slot ? KEEP : 0);
      _cand[n++] = l;
    }
    _cand.length = n;
    _cand.sort((a, b) => a.score - b.score);
    if (n > POOL) _cand.length = POOL;
    for (const s of slots) {
      if (s.want >= 0 && !_cand.includes(lamps[s.want])) {
        lamps[s.want].slot = false;
        s.want = -1;
      }
    }
    for (const l of _cand) {
      if (l.slot) continue;
      const free = slots.find((s) => s.want < 0);
      if (!free) break;
      free.want = l.i;
      l.slot = true;
    }
  }
  function moveSlots(dt) {
    for (const s of slots) {
      if (s.lamp !== s.want) {
        s.w = Math.max(0, s.w - dt / FADE_S);
        if (s.w === 0) {
          if (s.lamp >= 0) {
            lamps[s.lamp].w = 0;
            writeRow(lamps[s.lamp]);
          }
          s.lamp = s.want;
          if (s.lamp >= 0) {
            const l = lamps[s.lamp];
            s.light.position.copy(l.pos);
            s.light.color.copy(l.color);
            s.light.distance = l.def.range;
            s.moved = true;
          }
        }
      } else if (s.lamp >= 0 && s.w < 1) s.w = Math.min(1, s.w + dt / FADE_S);
      const l = s.lamp >= 0 ? lamps[s.lamp] : null;
      if (l && l.w !== s.w) {
        l.w = s.w;
        writeRow(l);
      }
      s.light.intensity = l ? l.def.power * l.level * s.w : 0;
    }
  }
  // The bodies that cast a shadow from lamp `l`, as one number: it changes when one of them moves by 2 cm, comes or
  // goes. A body counts when it stands in the light of this lamp, or near it (a doorway). `pose` = the own turn.
  function castKey(l, casters, pose) {
    let key = 0;
    for (const p of casters) {
      const d2 = p.distanceToSquared(l.pos);
      if (d2 > l.def.range * l.def.range || (d2 > CAST_NEAR * CAST_NEAR && !lampAt(p.x, p.y + 1, p.z).includes(l.i))) continue;
      key += 1e6 + Math.round(p.x * 50) + 3 * Math.round(p.y * 50) + 7 * Math.round(p.z * 50) + Math.round(pose * 30);
    }
    return key;
  }
  // Which shadow maps are drawn in this frame. `casters` = the places of the players and of the bodies that move.
  function shadows(casters, pose) {
    const all = renderer.shadowMap.needsUpdate;      // a door moved, a wall broke, the model was loaded
    if (all) autumn.sun.shadow.needsUpdate = true;
    let pick = -1, pickKey = 0;
    for (let k = 0; k < POOL; k++) {
      const j = (nextCaster + k) % POOL, s = slots[j];
      if (s.lamp < 0) continue;
      if (all || s.moved) {
        s.light.shadow.needsUpdate = true;
        s.moved = false;
        s.cast = castKey(lamps[s.lamp], casters, pose);
      } else if (pick < 0 && s.light.intensity > 0) {
        const key = castKey(lamps[s.lamp], casters, pose);
        if (key !== s.cast) {
          pick = j;
          pickKey = key;
        }
      }
    }
    if (pick >= 0) {      // one map for the moving bodies in each frame, in turn
      slots[pick].light.shadow.needsUpdate = true;
      slots[pick].cast = pickKey;
      nextCaster = (pick + 1) % POOL;
    }
    renderer.shadowMap.needsUpdate = autumn.sun.shadow.needsUpdate || slots.some((s) => s.light.shadow.needsUpdate);
  }

  // ---------------------------------------------------------------- queries
  const _at = [];
  /** Indices of the lamps that shine on a point (0, 1 or 2). The array is reused. */
  function lampAt(x, y, z) {
    _at.length = 0;
    const i = Math.floor((x - GRID_MIN) / CELL), k = Math.floor((z - GRID_MIN) / CELL);
    if (i < 0 || i >= GRID_W || k < 0 || k >= GRID_H || y >= ATTIC) return _at;
    const o = 4 * (i + GRID_W * (k + gridRow(x, y, z) * GRID_H));
    const a = grid[o] + grid[o + 1] * 256, b = grid[o + 2] + grid[o + 3] * 256;
    if (a) _at.push(a - 1);
    if (b) _at.push(b - 1);
    return _at;
  }

  // ---------------------------------------------------------------- short lights: shots, rockets, blasts
  const fxLights = [];
  let fxGlow = 0;      // the short lights at the camera: they light the smoke
  // The rooms that a short light is in, as the shader reads them: the lamps of the room of `pos` and of each point
  // of `also`; `open` 1 = a point is in the open air, 2 = in a part of the house without lamps (a cellar, the attic).
  function setZone(f) {
    const z = f.zone.set(0, 0, 0, 0);
    let n = 0, open = 0;
    for (let k = -1; k < (f.also?.length ?? 0); k++) {
      const p = k < 0 ? f.pos : f.also[k];
      const ids = lampAt(p.x, p.y, p.z);
      if (!ids.length) open |= p.z < 0.16 || p.z > 9.64 || p.x < 0.16 || p.x > 63.84 ? 1 : 2;
      for (const i of ids) {
        let has = false;
        for (let j = 0; j < n; j++) has ||= z.getComponent(j) === i + 1;
        if (!has && n < 4) z.setComponent(n++, i + 1);
      }
    }
    f.open = open;
  }
  /**
   * A short light of kind `kind` (FLASHES) at `pos`. It shines in the room of `pos` and in the rooms of the points
   * `also` (the eye of the shooter; the room behind a wall that a blast breaks), not through the other walls.
   * Returns the light: a held light follows its `pos` and goes out with `end()`; `gain` scales its power.
   */
  function flash(kind, pos, also = null) {
    const def = FLASHES[kind];
    if (!def) return null;
    const f = {
      def, pos: pos.clone(), also: also && also.map((p) => p.clone()), zone: new THREE.Vector4(), open: 0,
      t: 0, fresh: true, dead: false, level: 0, score: 0, r: 0, g: 0, b: 0, gain: 1,
      end() { this.dead = true; },
    };
    setZone(f);
    fxLights.push(f);
    return f;
  }
  function shortLights(dt) {
    const cam = camera.position, day = autumn.state().day;
    fxGlow = 0;
    for (let i = fxLights.length - 1; i >= 0; i--) {
      const f = fxLights[i], d = f.def;
      if (f.fresh) f.fresh = false;      // the first frame shows the full light
      else f.t += dt;
      if (f.dead || (!d.hold && f.t >= flashLife(d))) {
        fxLights[i] = fxLights[fxLights.length - 1];
        fxLights.pop();
        continue;
      }
      if (d.hold) setZone(f);
      const dim = 1 - (f.open & 1 ? 0.75 : 0.35) * day;      // by day a flash shows less, least of all in the open air
      let a = d.hold ? 1 : Math.max(0, 1 - f.t / d.life) ** 2;
      if (d.flicker) a *= 1 - d.flicker * Math.random();
      a *= d.power * dim * f.gain;
      const c = rgbOf(d.color);
      f.r = c.r * a; f.g = c.g * a; f.b = c.b * a;
      f.level = a;
      if (d.tail) {
        const b = d.tail.power * dim * Math.max(0, 1 - f.t / d.tail.life) ** 2, t = rgbOf(d.tail.color);
        f.r += t.r * b; f.g += t.g * b; f.b += t.b * b;
        f.level += b;
      }
      const d2 = f.pos.distanceToSquared(cam);
      f.score = f.level / (4 + d2);
      if (d2 < d.range * d.range) fxGlow += f.level / (1 + d2);
    }
    if (fxLights.length > FX_MAX) fxLights.sort((p, q) => q.score - p.score);
    const n = fxCount.value = Math.min(FX_MAX, fxLights.length);
    for (let i = 0; i < n; i++) {
      const f = fxLights[i];
      fxPos[i].set(f.pos.x, f.pos.y, f.pos.z, f.def.range);
      fxCol[i].set(f.r, f.g, f.b, f.open);
      fxZone[i].copy(f.zone);
    }
  }

  const _v = new THREE.Vector3(), _w = new THREE.Vector3(), DOWN = new THREE.Vector3(0, -1, 0);
  /** The whole lamps on a ray (origin `o`, unit direction `d`, length `max`): up to 4 of { i, dist, point }, nearest first. */
  function rayLamps(o, d, max) {
    const hits = [];
    for (const l of lamps) {
      if (l.broken || l.dead || l.gone) continue;
      _w.subVectors(o, l.pos);
      const b = d.dot(l.axis), dw = d.dot(_w), aw = l.axis.dot(_w), r = l.def.hit, h = l.def.half;
      if (-dw < -r - h || -dw > max + r + h) continue;
      // nearest points of the ray and of the axis of the lamp
      let s = 0, t = -dw;
      if (h > 0) {
        const den = 1 - b * b;
        t = den > 1e-6 ? (b * aw - dw) / den : -dw;
        s = THREE.MathUtils.clamp(aw + t * b, -h, h);
        t = s * b - dw;
      }
      t = Math.max(0, t);
      const gap = _v.copy(_w).addScaledVector(d, t).addScaledVector(l.axis, -s).lengthSq();
      if (gap > r * r) continue;
      const dist = Math.max(0, t - Math.sqrt(r * r - gap));
      if (dist <= max) hits.push({ i: l.i, dist, point: new THREE.Vector3().copy(o).addScaledVector(d, dist) });
    }
    hits.sort((a, b) => a.dist - b.dist);
    if (hits.length > 4) hits.length = 4;
    return hits;
  }

  /** A bullet or a blast breaks lamp `i`. A lamp that shone gives an electric arc. `quiet` = no effects. */
  function breakLamp(i, dir, quiet = false) {
    const l = lamps[i];
    if (!l || l.broken) return;
    const shone = l.lit;
    l.broken = true;
    relight(l);
    if (quiet || !fx || mode) return;
    fx.particles({ n: 10, p: l.pos, v: _v.copy(dir ?? DOWN).multiplyScalar(1.5), spread: 2, tile: 4, color: 0xf2f2f0, size: 0.012, life: 0.9, gravity: 1, drag: 0.6, spin: 14, hold: true });
    if (shone) {
      fx.electric(l.pos, l.def.at[2] ? _w.set(Math.sin(l.r), 0, Math.cos(l.r)) : DOWN, { power: 0.7, life: 0.6, size: 0.8 });
      audio.play('spark', l.pos, 0.6);
    }
    audio.play('glass_break', l.pos, 0.5);
    audio.play('hit_glass', l.pos);
  }
  /** The server mended these lamps. */
  function mend(list) {
    for (const i of list) {
      const l = lamps[i];
      if (!l) continue;
      l.broken = false;
      relight(l);
    }
  }
  function repower(m) {
    for (const l of m.lamps) relight(l);
  }
  /** A bullet or a blast breaks meter `i`: no power for its flat, arcs and sparks. `quiet` = no effects. */
  function breakMeter(i, dir, quiet = false) {
    const m = meters[i];
    if (!m || m.broken) return;
    m.broken = true;
    show(m.panel);
    repower(m);
    if (quiet || !fx || mode || dark) return;
    const n = m.panel.normal;
    fx.particles({ n: 8, p: m.pos, v: _v.copy(dir ?? n).multiplyScalar(-1).add(n).multiplyScalar(1.2), spread: 1.2, tile: 4, color: 0xf2f2f0, size: 0.01, life: 0.9, gravity: 1, drag: 0.6, spin: 14, hold: true });
    fx.electric(m.pos, n, { power: 1.2, life: 1.6, size: 1 });
    audio.play('spark', m.pos);
    audio.play('hit_glass', m.pos, 0.6);
  }
  /** The server mended these meters. */
  function mendMeters(list) {
    for (const i of list) {
      const m = meters[i];
      if (!m || !m.broken) continue;
      m.broken = false;
      show(m.panel);
      repower(m);
    }
  }
  /** Meter `i` is switched off (`off`) or on: by the own player (`own`) or by another player. */
  function setMeter(i, off, own = false) {
    const m = meters[i];
    if (!m || m.off === off) return;
    m.off = off;
    repower(m);
    if (own || m.pos.distanceToSquared(camera.position) < 100) audio?.play('switch', m.pos);
  }
  /** The leaves of panel `i` open or close. */
  function setPanel(i, open) {
    const pn = panels[i];
    if (!pn || pn.open === open) return;
    pn.open = open;
    audio?.play(open ? 'door_open' : 'door_close', pn.pos, 0.35);
  }
  /** The whole meters on a ray (origin `o`, unit direction `d`, length `max`): up to 2 of { i, dist, point }, nearest first. */
  function rayMeters(o, d, max) {
    const hits = [];
    for (const m of meters) {
      if (m.broken || m.panel.gone) continue;
      _w.subVectors(m.pos, o);
      const t = _w.dot(d);
      if (t < -METER_R || t > max + METER_R) continue;
      const gap = _w.lengthSq() - t * t;
      if (gap > METER_R * METER_R) continue;
      const dist = Math.max(0, t - Math.sqrt(METER_R * METER_R - gap));
      if (dist <= max) hits.push({ i: m.i, dist, point: new THREE.Vector3().copy(o).addScaledVector(d, dist) });
    }
    hits.sort((a, b) => a.dist - b.dist);
    if (hits.length > 2) hits.length = 2;
    return hits;
  }
  const _bray = new THREE.Ray(), _bp = new THREE.Vector3();
  // nothing solid between the blast and `q` (`d` = distance, `slack` = the part before `q` that may be solid)
  function inSight(p, q, d, slack) {
    _bray.origin.copy(p);
    _bray.direction.subVectors(q, p).divideScalar(d || 1);
    return d < slack || world.rayDistance(_bray, d) >= d - slack;
  }
  // the blast reaches the room of lamp `l`: `hole` m around `p`, also through a wall or a slab
  function inRoom(l, p, hole) {
    if (l.out) return false;
    const floor = l.li === 0 ? -2.4 : (l.li - 1) * FH;
    if (p.y < floor - hole || p.y > floor + FH + hole) return false;
    return l.rooms.some(([x0, x1, z0, z1]) => p.x > x0 - hole && p.x < x1 + hole && p.z > z0 - hole && p.z < z1 + hole);
  }
  /**
   * The lamps and the meters that a blast at `p` (array or Vector3) breaks: the ones within `reach` m in sight of
   * the blast, and the lamps of the rooms that its hole (`hole` m) reaches. At most `maxLamps` and `maxMeters`.
   */
  function blastHits(p, reach, hole, maxLamps = 16, maxMeters = 8) {
    const c = Array.isArray(p) ? _bp.fromArray(p) : _bp.copy(p);
    const out = { lamps: [], meters: [] };
    if (mode) return out;
    for (const l of lamps) {
      if (l.broken || l.gone || out.lamps.length >= maxLamps) continue;
      const d = l.pos.distanceTo(c);
      if (d <= reach && (inRoom(l, c, hole) || inSight(c, l.pos, d, 0.25))) out.lamps.push(l.i);
    }
    for (const m of meters) {
      if (m.broken || m.panel.gone || out.meters.length >= maxMeters) continue;
      const d = m.pos.distanceTo(c);
      if (d <= reach && inSight(c, m.pos, d, 0.15)) out.meters.push(m.i);      // the meter is 2 cm behind the front of the panel body
    }
    return out;
  }
  /** A switch was used: `at` = the game hour of the server. */
  function setOverride(i, on, at) {
    const u = units[i];
    if (!u || u.sw < 0) return;
    u.override = { on, at };
    setUnit(u, wanted(u), false);
  }
  /**
   * The state of the server at `welcome`: the used switches [i, on, at], the broken lamps, the open panels, the
   * meters that are switched off and the broken meters.
   */
  function setServer({ sw, lamps: broken, panels: open, off, meters: dead }) {
    for (const u of units) u.override = null;
    for (const [i, on, at] of sw) if (units[i]?.sw >= 0) units[i].override = { on, at };
    const set = new Set(broken);
    for (const l of lamps) l.broken = set.has(l.i);
    const opened = new Set(open), offSet = new Set(off), deadSet = new Set(dead);
    for (const pn of panels) {
      pn.open = opened.has(pn.i);
      pn.angle = pn.open ? PANEL_OPEN : 0;
      setLeaves(pn);
    }
    for (const m of meters) {
      m.off = offSet.has(m.i);
      m.broken = deadSet.has(m.i);
    }
    for (const pn of panels) show(pn);
    schedule(true);
    for (const l of lamps) relight(l, true);
  }
  const _aim = { i: -1, dist: 0, on: false };
  /** The switch on the ray, not farther than `reach`: { i, dist, on } (reused) or null. */
  function aimSwitch(ray, reach = 1.6) {
    if (mode) return null;
    let best = null;
    for (const s of switches) {
      if (s.gone) continue;
      _v.subVectors(s.pos, ray.origin);
      const t = _v.dot(ray.direction);
      if (t < 0 || t > reach + 0.1) continue;
      const gap = _v.lengthSq() - t * t;
      if (gap > 0.0081 || s.normal.dot(ray.direction) > -0.2) continue;       // a sphere of 9 cm, seen from the front
      const dist = t - Math.sqrt(0.0081 - gap);
      if (dist > reach || (best && dist >= best.dist) || world.sdf(s.p[0], s.p[1], s.p[2]) <= 0.05) continue;
      _aim.i = s.i;
      _aim.dist = dist;
      _aim.on = units[s.i].on;
      best = _aim;
    }
    return best;
  }
  const _paim = { panel: -1, meter: -1, dist: 0, open: false, off: false, broken: false, apt: null };
  const _lo = new THREE.Vector3(), _ld = new THREE.Vector3();
  /**
   * The panel on the ray, not farther than `reach`: { panel, meter (-1 = the panel itself), dist, open, off,
   * broken, apt } (reused) or null. A meter can be reached only when its panel is open.
   */
  function aimPanel(ray, reach = 1.6) {
    if (mode) return null;
    let best = Infinity, panel = -1, meter = -1;
    for (const pn of panels) {
      if (pn.gone || pn.pos.distanceToSquared(ray.origin) > (reach + 0.6) ** 2) continue;
      _lo.copy(ray.origin).applyMatrix4(pn.inv);
      _ld.copy(ray.direction).transformDirection(pn.inv);
      const at = (z) => (z - _lo.z) / _ld.z;
      if (_ld.z < -0.1) {                // from the front
        let t = at(METER_Z), hit = -1;
        if (pn.open) {
          const x = _lo.x + _ld.x * t, y = _lo.y + _ld.y * t;
          for (let n = 0; n < 4; n++) if ((x - METERS[n][0]) ** 2 + (y - METERS[n][1]) ** 2 < METER_R * METER_R) hit = n;
        }
        if (hit < 0) {
          t = at(LEAF_Z);
          const x = _lo.x + _ld.x * t, y = _lo.y + _ld.y * t;
          if (Math.abs(x) > 0.37 || Math.abs(y) > 0.46) t = Infinity;
        }
        if (t >= 0 && t < best) { best = t; panel = pn.i; meter = hit < 0 ? -1 : pn.i * 4 + hit; }
      }
      if (pn.angle) {                    // the open leaves: both faces
        const c = Math.cos(-pn.angle), s = Math.sin(-pn.angle);
        const px = _lo.x + 0.37, pz = _lo.z - (LEAF_Z - 0.0015);
        const qx = c * px + s * pz, qz = -s * px + c * pz, dx = c * _ld.x + s * _ld.z, dz = -s * _ld.x + c * _ld.z;
        if (Math.abs(dz) > 1e-4) {
          const t = -qz / dz, x = qx + dx * t, y = _lo.y + _ld.y * t;
          if (t >= 0 && t < best && x > 0 && x < LEAF_W && Math.abs(y) < LEAF_H) { best = t; panel = pn.i; meter = -1; }
        }
      }
    }
    if (panel < 0 || best > reach) return null;
    const pn = panels[panel], m = meters[meter];
    _paim.panel = panel;
    _paim.meter = meter;
    _paim.dist = best;
    _paim.open = pn.open;
    _paim.off = !!m?.off;
    _paim.broken = !!m?.broken;
    _paim.apt = m ? m.apt : null;
    return _paim;
  }
  const _push = { normal: new THREE.Vector3(), depth: 0 }, _q = new THREE.Vector3(), _inv = new THREE.Matrix4();
  /**
   * The open leaves of the panels push a capsule (`start`, `end`, `radius`) out: { normal, depth } (reused) of the
   * deepest contact, or null.
   */
  function collide(cap) {
    let found = false;
    _push.depth = 0;
    for (const pn of panels) {
      if (!pn.angle || pn.gone || mode) continue;
      if (Math.abs(pn.p[0] - cap.start.x) > 1.2 || Math.abs(pn.p[2] - cap.start.z) > 1.2 || cap.start.y > pn.p[1] + 1 || cap.end.y < pn.p[1] - 1) continue;
      const e = pn.parts.find((x) => x.part === 'door');
      if (!e) continue;
      _inv.copy(e.m).invert();
      for (const t of [0, 0.5, 1]) {
        _q.lerpVectors(cap.start, cap.end, t).applyMatrix4(_inv);
        const x = THREE.MathUtils.clamp(_q.x, 0, LEAF_W), z = THREE.MathUtils.clamp(_q.z, -0.0015, 0.0015);
        if (Math.abs(_q.y) > LEAF_H + 0.01) continue;
        const dx = _q.x - x, dz = _q.z - z, dist = Math.hypot(dx, dz);
        if (dist === 0 || dist >= cap.radius || cap.radius - dist <= _push.depth) continue;
        _push.depth = cap.radius - dist;
        _push.normal.set(dx / dist, 0, dz / dist).transformDirection(e.m);
        _push.normal.y = 0;
        _push.normal.normalize();
        found = true;
      }
    }
    return found ? _push : null;
  }
  /** The own player opens or closes panel `i`. Returns the new state. */
  function usePanel(i) {
    setPanel(i, !panels[i].open);
    return panels[i].open;
  }
  /** The own player switches meter `i` off or on. Returns `off`. */
  function useMeter(i) {
    setMeter(i, !meters[i].off, true);
    return meters[i].off;
  }

  /**
   * One crackle of an electric arc at `p` on a surface with the normal `n`: a short light (`arc`) of strength `k`
   * (1 = full), a little in front of the arc, so that the surface at it does not burn out.
   */
  function flare(p, n, k) {
    const f = flash('arc', _q.copy(p).addScaledVector(n, ARC_OUT));
    if (f) f.gain = k;
  }

  /** The own player uses switch `i`. Returns the new state. */
  function toggle(i) {
    const u = units[i];
    if (!u || u.sw < 0) return false;
    setOverride(i, !u.on, T);
    audio?.play('switch', switches[i].pos);
    return u.on;
  }

  // ---------------------------------------------------------------- holes, collapse
  function findGone() {
    for (const list of owners()) {
      for (const o of list) {
        const gone = o.cell >= 0 && world.sdf(o.p[0], o.p[1], o.p[2]) < 0.15;
        if (gone === o.gone) continue;
        o.gone = gone;
        if (o.def) relight(o);
        else show(o);
      }
    }
  }
  function setMode(next) {
    mode = next;
    house.value = next === 0 ? 1 : 0;      // a falling house and its ruins hide no light
    for (const b of batches) b.frustumCulled = next === 0;      // the bounds of a batch are those of the standing house
    for (const list of owners()) for (const o of list) show(o);
  }
  // the fixtures move with the cell of their room
  function follow() {
    for (const list of owners()) {
      for (const o of list) {
        if (o.cell < 0) continue;
        const cell = destruction.cellMatrix(o.cell);
        for (const e of o.parts) e.batch.setMatrixAt(e.id, _m.multiplyMatrices(cell, e.m));
      }
    }
  }
  /** The house falls: no power. */
  function collapse() {
    if (dark) return;
    dark = true;
    for (const l of lamps) relight(l, true);
  }
  /** A new house: all lamps and meters whole, all panels closed, no used switch. */
  function rebuild() {
    dark = false;
    for (const pn of panels) {
      pn.open = false;
      pn.angle = 0;
      setLeaves(pn);
    }
    for (const m of meters) m.off = m.broken = false;
    for (const list of owners()) for (const o of list) {
      o.gone = false;
      for (const e of o.parts) e.batch.setMatrixAt(e.id, e.m);
    }
    for (const u of units) u.override = null;
    for (const l of lamps) l.broken = false;
    holeCount = 0;
    setMode(0);
    schedule(true);
    for (const l of lamps) relight(l, true);
  }

  // ---------------------------------------------------------------- each frame
  let slow = 0, fast = 0;
  const NONE = [];
  /**
   * `casters` = the places (Vector3) of the players and bodies that move: the shadow maps near them are drawn again.
   * `pose` = a number that changes when the own player turns without a step (yaw + pitch).
   */
  function update(dt, casters = NONE, pose = 0) {
    T = autumn.state().abs;
    slow -= dt;
    if (slow <= 0) {
      slow = 0.5;
      if (!dark) for (const u of units) setUnit(u, wanted(u), false);
      // what is drawn: from inside the house only the fixtures of the near floors (the stair hall: 2 floors up and down)
      const cam = camera.position, camRow = rowOf(cam.y);
      const inside = cam.x > 0 && cam.x < 64 && cam.z > 0 && cam.z < 9.8 && cam.y < 15.2;
      for (const list of owners()) {
        for (const o of list) {
          const d2 = (o.p[0] - cam.x) ** 2 + (o.p[1] - cam.y) ** 2 + (o.p[2] - cam.z) ** 2;
          const tier = d2 > FAR * FAR || (inside && o.cell >= 0 && Math.abs(o.li - camRow) > (o.stair ? 2 : 1)) ? 2 : d2 > MID * MID ? 1 : 0;
          if (tier === o.tier) continue;
          o.tier = tier;
          show(o);
        }
      }
    }
    if (destruction) {
      if (destruction.holes.length !== holeCount) {
        holeCount = destruction.holes.length;
        findGone();
      }
      const next = destruction.ruined ? 2 : destruction.collapsing ? 1 : 0;
      if (next !== mode) setMode(next);
      if (mode === 1) follow();
    }
    animate(dt);
    if (mode === 0) swingPanels(dt);
    fast -= dt;
    if (fast <= 0) {
      fast = 0.25;
      assign();
    }
    moveSlots(dt);
    if (dataDirty) {
      dataTex.needsUpdate = true;
      dataDirty = false;
    }
    shortLights(dt);
    // smoke and dust are lit by the lamps of the room of the camera and by a flash near it
    let near = 0;
    for (const i of lampAt(camera.position.x, camera.position.y, camera.position.z)) near += lamps[i].level;
    const amb = autumn.light.value;
    amb.setScalar(Math.min(1, amb.r + 0.6 * Math.min(1, near) + Math.min(0.5, 0.05 * fxGlow)));
    shadows(casters, pose);
  }

  return {
    lamps, switches, panels, meters, units,
    patch, patchTree, unpatched, addFixtures,
    /** `world` and `destruction` of destruction.js, audio.js, fx.js. */
    attach(o) { ({ world, destruction, audio, fx } = o); },
    update, lampAt, rayLamps, breakLamp, mend, setServer, setOverride, aimSwitch, toggle, collapse, rebuild, flash,
    rayMeters, breakMeter, mendMeters, setMeter, setPanel, aimPanel, usePanel, useMeter, blastHits, flare, collide,
    state: () => ({
      lamps: lamps.length, lit: lamps.reduce((n, l) => n + l.lit, 0), broken: lamps.reduce((n, l) => n + l.broken, 0),
      gone: lamps.reduce((n, l) => n + l.gone, 0), switches: switches.length, real: slots.filter((s) => s.lamp >= 0).map((s) => s.lamp),
      flashes: fxLights.length,
      open: panels.filter((p) => p.open).map((p) => p.i), off: meters.filter((m) => m.off).map((m) => m.i),
      deadMeters: meters.filter((m) => m.broken).map((m) => m.i),
    }),
  };
}
