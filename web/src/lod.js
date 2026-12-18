import * as THREE from 'three';
import { MeshoptSimplifier } from 'three/addons/libs/meshopt_simplifier.module.js';

// Levels of detail for the models of the files (players, weapons, items, plants).
//
// A level is the vertex data of the file with a shorter index (meshoptimizer, made at the loading): the files do not
// change. `capLevels` makes 3 levels with a largest error for each; `createLods` selects the level of each object
// that moves (a player, a dropped weapon, an item, a rocket, a charge) by its distance to the camera. The plants
// are in batches: props.js selects their levels with `pick`.

/** `?rawmesh` in the URL: the meshes of the files everywhere (to compare). */
export const RAW = new URLSearchParams(location.search).has('rawmesh');
export const ready = MeshoptSimplifier.ready;
export const BACK = 0.87;           // a finer level returns at 87% of the distance: no flicker at a limit
export const STEPS = [8, 25];       // metres: from here level 1, level 2
const TICK = 0.25;                  // seconds between two checks
// The largest error of the levels 0, 1, 2 as a part of the size of the mesh; 0 = the mesh as it is.
export const CAPS = { body: [0, 0.004, 0.012], hair: [0, 0.008, 0.024], hard: [0.0002, 0.002, 0.01] };

/** The vertex data of `g` with the index `indices`. */
export function withIndex(g, indices) {
  const level = new THREE.BufferGeometry();
  for (const name in g.attributes) level.setAttribute(name, g.attributes[name]);
  level.setIndex(new THREE.BufferAttribute(indices, 1));
  level.boundingBox = g.boundingBox;
  level.boundingSphere = g.boundingSphere;
  return level;
}

/** The positions of `g` as the `Float32Array` that the simplifier reads (a copy only when the attribute has another form). */
export function positionsOf(g) {
  const pos = g.attributes.position;
  if (!(pos.isInterleavedBufferAttribute || pos.itemSize !== 3 || pos.normalized || !(pos.array instanceof Float32Array))) return pos.array;
  const positions = new Float32Array(pos.count * 3);
  for (let i = 0; i < pos.count; i++) {
    positions[3 * i] = pos.getX(i);
    positions[3 * i + 1] = pos.getY(i);
    positions[3 * i + 2] = pos.getZ(i);
  }
  return positions;
}

/**
 * An index with fewer triangles: down to `target` indices, with the largest error `error` (a part of the size of the
 * mesh). `lock` (1 for each vertex that stays) is optional. It returns `index` itself when nothing became shorter
 * (also with `?rawmesh` and without WebAssembly).
 */
export function simplify(index, positions, target, error, flags, lock) {
  if (RAW || !MeshoptSimplifier.supported || index.length < 3) return index;
  const out = lock ? MeshoptSimplifier.simplifyWithAttributes(index, positions, 3, NO_ATTRIBUTES, 0, [], lock, target, error, flags)[0]
    : MeshoptSimplifier.simplify(index, positions, 3, target, error, flags)[0];
  return out.length >= 3 && out.length < index.length ? out : index;
}

const NO_ATTRIBUTES = new Float32Array(0);
const COVER = 0.03;                 // metres: a surface this far under another surface is under it
const SINK = 0.002;                 // metres: the ray starts this far below the surface (2 surfaces can touch)
const OWN = 0.001;                  // metres: a layer of the same mesh is a cover from this far above the vertex
const cellOf = (v) => Math.floor(v / COVER) + 512;
const keyOf = (x, y, z) => x + (y << 10) + (z << 20);

// The triangles of a cover in cells of COVER metres: `cells` has for each cell the places of its triangles in `index`.
function gridOf({ g, index }) {
  const p = positionsOf(g), cells = new Map();
  for (let t = 0; t < index.length; t += 3) {
    const a = 3 * index[t], b = 3 * index[t + 1], c = 3 * index[t + 2];
    const x1 = cellOf(Math.max(p[a], p[b], p[c])), y1 = cellOf(Math.max(p[a + 1], p[b + 1], p[c + 1])), z1 = cellOf(Math.max(p[a + 2], p[b + 2], p[c + 2]));
    for (let x = cellOf(Math.min(p[a], p[b], p[c])); x <= x1; x++) {
      for (let y = cellOf(Math.min(p[a + 1], p[b + 1], p[c + 1])); y <= y1; y++) {
        for (let z = cellOf(Math.min(p[a + 2], p[b + 2], p[c + 2])); z <= z1; z++) {
          const key = keyOf(x, y, z), list = cells.get(key);
          if (list) list.push(t);
          else cells.set(key, [t]);
        }
      }
    }
  }
  return { g, p, index, cells };
}

// The ray from (ox, oy, oz) along the unit vector (dx, dy, dz) meets the back of the triangle at `t` of the grid, from
// `from` to `len` metres. Only the back: a surface that looks at the ray (the side of the body at the arm) is no cover.
function meets({ p, index }, t, ox, oy, oz, dx, dy, dz, from, len) {
  const a = 3 * index[t], b = 3 * index[t + 1], c = 3 * index[t + 2];
  const e1x = p[b] - p[a], e1y = p[b + 1] - p[a + 1], e1z = p[b + 2] - p[a + 2];
  const e2x = p[c] - p[a], e2y = p[c + 1] - p[a + 1], e2z = p[c + 2] - p[a + 2];
  const px = dy * e2z - dz * e2y, py = dz * e2x - dx * e2z, pz = dx * e2y - dy * e2x;
  const det = e1x * px + e1y * py + e1z * pz;
  if (det > -1e-12) return false;
  const tx = ox - p[a], ty = oy - p[a + 1], tz = oz - p[a + 2];
  const u = (tx * px + ty * py + tz * pz) / det;
  if (u < 0 || u > 1) return false;
  const qx = ty * e1z - tz * e1y, qy = tz * e1x - tx * e1z, qz = tx * e1y - ty * e1x;
  const v = (dx * qx + dy * qy + dz * qz) / det;
  if (v < 0 || u + v > 1) return false;
  const d = (e2x * qx + e2y * qy + e2z * qz) / det;
  return d >= from && d <= len;
}

/**
 * The triangles of `index` (of the geometry `g`) that are not under one of the `covers` ({ g, index }: parts of the
 * same model, in the same frame; `g` itself can be one: a mesh with 2 layers). A triangle is under a cover when the
 * ray of COVER metres from each of its 3 vertices, along the normal, meets the back of the cover. For the far levels
 * of a body under clothes: 2 surfaces that are some millimetres apart cut through each other when each one is made
 * simpler by itself.
 * It returns `{ index, lock }`: `lock` has 1 for each vertex of a triangle that stays and is partly under a cover
 * (the strip at the edge of the cover: `simplify` must not move it), or is `null`.
 */
export function uncovered(g, index, covers) {
  const pos = g.attributes.position, nor = g.attributes.normal, grids = covers.map(gridOf);
  const len = COVER + SINK;
  const state = new Uint8Array(pos.count);      // 1 = under a cover, 2 = free
  const under = (i) => {
    if (state[i]) return state[i] === 1;
    const dx = nor.getX(i), dy = nor.getY(i), dz = nor.getZ(i);
    const ox = pos.getX(i) - dx * SINK, oy = pos.getY(i) - dy * SINK, oz = pos.getZ(i) - dz * SINK;
    const ex = ox + dx * len, ey = oy + dy * len, ez = oz + dz * len;
    const x1 = cellOf(Math.max(ox, ex)), y1 = cellOf(Math.max(oy, ey)), z1 = cellOf(Math.max(oz, ez));
    for (const grid of grids) {
      const from = grid.g === g ? SINK + OWN : 0;       // not the surface of the vertex itself
      for (let x = cellOf(Math.min(ox, ex)); x <= x1; x++) {
        for (let y = cellOf(Math.min(oy, ey)); y <= y1; y++) {
          for (let z = cellOf(Math.min(oz, ez)); z <= z1; z++) {
            const list = grid.cells.get(keyOf(x, y, z));
            if (list?.some((t) => meets(grid, t, ox, oy, oz, dx, dy, dz, from, len))) {
              state[i] = 1;
              return true;
            }
          }
        }
      }
    }
    state[i] = 2;
    return false;
  };
  const out = new index.constructor(index.length), lock = new Uint8Array(pos.count);
  let n = 0, locked = false;
  for (let i = 0; i < index.length; i += 3) {
    const a = index[i], b = index[i + 1], c = index[i + 2];
    const some = +under(a) + +under(b) + +under(c);
    if (some === 3) continue;
    out[n++] = a; out[n++] = b; out[n++] = c;
    if (some) locked = lock[a] = lock[b] = lock[c] = 1;
  }
  return { index: n === index.length ? index : out.slice(0, n), lock: locked ? lock : null };
}

/**
 * The 3 levels of `g` for the error caps `caps` (a row of `CAPS`); each level is made from the level before it.
 * `index` = the triangles to start from (default: all of `g`); `far` = the triangles that the levels 1 and 2 start
 * from (default: level 0); `lock` = 1 for each vertex that stays. Each level has `userData.lod` = the 3 levels; `g`
 * has it too, but not with `index`: then `g` is the base of several level sets.
 */
export function capLevels(g, caps, { index, far, lock, flags } = {}) {
  const own = !index;
  if (own && g.userData.lod) return g.userData.lod;
  if (!g.boundingBox) g.computeBoundingBox();
  if (!g.boundingSphere) g.computeBoundingSphere();
  const positions = positionsOf(g);
  let cur = index ?? g.index.array, made = null, level = null;
  const levels = caps.map((e, n) => {
    if (n === 1 && far) cur = far;
    if (e > 0) cur = simplify(cur, positions, 0, e, flags, lock);
    if (cur !== made) level = withIndex(g, made = cur);
    return level;
  });
  for (const l of levels) l.userData.lod = levels;
  if (own) g.userData.lod = levels;
  return levels;
}

/** Level `n` for each mesh below `root` that has levels. */
export function setLevel(root, n) {
  root.traverse((o) => {
    const lod = o.isMesh && o.geometry.userData.lod;
    if (lod) o.geometry = lod[n];
  });
}

/** The level for the distance `d`: `far[i]` = the distance from which level i + 1 is used; `level` = the level now. */
export function pick(level, d, far) {
  while (level < far.length && d > far[level]) level++;
  while (level > 0 && d < far[level - 1] * BACK) level--;
  return level;
}

/**
 * The levels of the objects that move.
 * @param {object} o
 * @param {THREE.Camera} o.camera   the main camera
 * @param {() => number} o.zoom     the zoom of the view (4 in the PSO-1 scope): the levels follow distance / zoom
 */
export function createLods({ camera, zoom }) {
  const records = new Map();      // root -> { root, at, meshes, level }
  const _at = new THREE.Vector3();
  let enabled = true, wait = 0;
  const levelOf = (rec) => (enabled ? pick(rec.level, camera.position.distanceTo(_at.setFromMatrixPosition(rec.at.matrixWorld)) / zoom(), STEPS) : 0);
  const write = (rec) => {
    for (const o of rec.meshes) o.geometry = o.geometry.userData.lod[rec.level];
  };
  return {
    /**
     * `root` (a child of the scene) gets levels by the distance of `at` to the camera. Call it again when the
     * meshes below `root` changed (a new weapon in the hand). A root that leaves the scene is forgotten.
     */
    add(root, at = root) {
      let rec = records.get(root);
      if (!rec) {
        at.updateWorldMatrix(true, false);
        records.set(root, rec = { root, at, meshes: [], level: 0 });
      }
      rec.meshes.length = 0;
      root.traverse((o) => { if (o.isMesh && o.geometry.userData.lod) rec.meshes.push(o); });
      rec.level = levelOf(rec);
      write(rec);
    },
    update(dt) {
      wait -= dt;
      if (wait > 0) return;
      wait = TICK;
      for (const rec of records.values()) {
        if (!rec.root.parent) {
          records.delete(rec.root);
          continue;
        }
        const level = levelOf(rec);
        if (level === rec.level) continue;
        rec.level = level;
        write(rec);
      }
    },
    /** `objects`, `levels` (the number of objects at each level), `triangles` (of their visible meshes). */
    state() {
      const levels = [0, 0, 0];
      let triangles = 0;
      for (const rec of records.values()) {
        levels[rec.level]++;
        for (const o of rec.meshes) if (o.visible) triangles += o.geometry.index.count / 3;
      }
      return { enabled, objects: records.size, levels, triangles };
    },
    /** `false` = level 0 for all objects. */
    get enabled() { return enabled; },
    set enabled(on) {
      enabled = !!on;
      wait = 0;
    },
  };
}
