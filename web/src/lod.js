import * as THREE from 'three';

// Levels of detail for the models of the files (players, weapons, items, plants).
//
// A level is the vertex data of the file with a shorter index (meshoptimizer, made at the loading): the files do not
// change. `capLevels` makes 3 levels with a largest error for each; `createLods` selects the level of each object
// that moves (a player, a dropped weapon, an item, a rocket, a charge) by its distance to the camera. The plants
// are in batches: props.js selects their levels with `pick`.

/** `?rawmesh` in the URL: the meshes of the files everywhere (to compare). */
export const RAW = new URLSearchParams(location.search).has('rawmesh');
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

let worker = null, nextId = 0;
const waiting = new Map();
/** One request to lodWorker.js; the inputs are copied (structured clone), the geometries keep their arrays. */
function lodCall(msg) {
  worker ??= (() => {
    const w = new Worker(new URL('./lodWorker.js', import.meta.url), { type: 'module' });
    w.onmessage = ({ data }) => {
      const p = waiting.get(data.id);
      waiting.delete(data.id);
      if (data.error) p.reject(new Error(data.error));
      else p.resolve(data);
    };
    w.onerror = (e) => {
      for (const p of waiting.values()) p.reject(e);
      waiting.clear();
    };
    return w;
  })();
  return new Promise((resolve, reject) => {
    const id = ++nextId;
    waiting.set(id, { resolve, reject });
    worker.postMessage({ id, ...msg });
  });
}

/** The values that attr.getX/Y/Z give, as an array (the array itself for plain Float32 data). */
export function valuesOf(attr) {
  if (!attr.isInterleavedBufferAttribute && attr.itemSize === 3 && !attr.normalized && attr.array instanceof Float32Array) return attr.array;
  const out = new Float64Array(attr.count * 3);
  for (let i = 0; i < attr.count; i++) {
    out[3 * i] = attr.getX(i);
    out[3 * i + 1] = attr.getY(i);
    out[3 * i + 2] = attr.getZ(i);
  }
  return out;
}

/** Levels from the codes of capIndices (lodCore.js): a new index, -1 = `index`, k = the same as level k. */
export function decodeLevels(g, index, codes) {
  const levels = [];
  for (const c of codes) levels.push(typeof c === 'number' && c >= 0 ? levels[c] : withIndex(g, c === -1 ? index : c));
  for (const l of levels) l.userData.lod = levels;
  return levels;
}

const pendingOwn = new WeakMap();
/**
 * The 3 levels of `g` for the error caps `caps` (a row of `CAPS`); each level is made from the level before it (in
 * lodWorker.js). `index` = the triangles to start from (default: all of `g`); `far` = the triangles that the levels
 * 1 and 2 start from (default: level 0); `lock` = 1 for each vertex that stays. Each level has `userData.lod` = the 3
 * levels; `g` has it too, but not with `index`: then `g` is the base of several level sets. Returns a Promise.
 */
export function capLevels(g, caps, { index, far, lock, flags } = {}) {
  const own = !index;
  if (own && g.userData.lod) return Promise.resolve(g.userData.lod);
  if (own && pendingOwn.has(g)) return pendingOwn.get(g);
  if (!g.boundingBox) g.computeBoundingBox();
  if (!g.boundingSphere) g.computeBoundingSphere();
  const base = index ?? g.index.array;
  // ?rawmesh: one level of the input, repeated (as the simplifier that returns its input)
  const job = RAW ? Promise.resolve({ levels: caps.map((_, n) => (n ? 0 : -1)) })
    : lodCall({ op: 'cap', positions: positionsOf(g), index: base, caps, far: far ?? null, lock: lock ?? null, flags });
  const p = job.then(({ levels }) => {
    const lv = decodeLevels(g, base, levels);
    if (own) g.userData.lod = lv;
    return lv;
  });
  if (own) pendingOwn.set(g, p);
  return p;
}

/** props.js: level 0 with the error `base` and the levels of `table` ([distance, part, error]); codes as capIndices. */
export function propLevelsAsync(g, table, base, pruneAbove) {
  if (!g.boundingBox) g.computeBoundingBox();
  if (!g.boundingSphere) g.computeBoundingSphere();
  if (RAW) return Promise.resolve({ first: -1, levels: table.map(() => -1) });
  return lodCall({ op: 'props', positions: positionsOf(g), index: g.index.array, table: table.map(([, part, error]) => [part, error]), base, pruneAbove });
}

/** actors.js: the levels of the parts of a look ({ key, p, rp, rn, index, cover, layer, hair, caps }): { parts: [{ key, levels }] }. */
export const lookLevelsAsync = (parts) => lodCall({ op: 'look', parts });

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
