import * as THREE from 'three';
import { withIndex, propLevelsAsync, pick } from './lod.js';

// The Poly Haven models at the entrances (shrubs, nettles, manhole parts: the top nodes `prop_*` of k16.glb).
//
// They are 63% of the static triangles of a house: a nettle of 0.5 m has 6 000 to 8 000 triangles. Here all models
// with one material of one house become one BatchedMesh (as the door leaves in main.js), and each model has 3 levels
// of detail: the mesh of the file without the triangles that change nothing, and 2 meshes with fewer triangles
// (lod.js, made at the loading). The distance to the camera selects the level of each model. Houses 16 and 20 share
// the meshes of the file: each mesh is made simpler once.
//
// A level is the same vertex data with a shorter index: the picture of a model changes only in its silhouette.
// The node of a model stays (not in the scene): destruction.js sets `visible` of the node when a crater takes the
// model. Here a model that is not visible gets a matrix with the scale 0; the visibility flags of the batch belong
// to occlusion.js (`batch.userData.cells` = the occluder of each instance).

// For each material name: [distance from which the level is used (m), part of the triangles, largest error as a part
// of the size of the model] of the levels 1 and 2.
const LODS = {
  shrub_04: [[10, 0.3, 0.01], [25, 0.08, 0.04]],
  nettle_plant: [[10, 0.3, 0.01], [25, 0.08, 0.04]],
  water_manhole_cover: [[6, 0.15, 0.01], [20, 0.03, 0.05]],
};
const DEFAULT = LODS.shrub_04;      // a model that is not in the table
// The largest error of level 0 (the model at the camera), as a part of the size of the model.
const BASE = { shrub_04: 0.001, nettle_plant: 0.001, water_manhole_cover: 0.0005 };
const TICK = 0.25;                  // seconds between two checks
const PRUNE_ABOVE = 0.6;            // the last level kept more than this part of the triangles: again without its loose parts
const ZERO = new THREE.Matrix4().makeScale(0, 0, 0);

/**
 * @param {object} o
 * @param {THREE.Mesh[]} o.nodes             the top nodes `prop_*` of k16.glb (each one mesh, a child of the group of its house)
 * @param {object[]} o.houses                houses.js
 * @param {THREE.Camera} o.camera            the main camera
 * @param {THREE.WebGLRenderer} o.renderer   a model that a crater takes or gives back: the shadow maps are drawn again
 * @param {(h: number) => number} o.cellBase the occluder of the models at entrance 0 of house `h` (occlusion.js)
 * @param {() => number} o.zoom              the zoom of the view (4 in the PSO-1 scope): the levels follow distance / zoom
 * @returns {Promise<{ batches: THREE.BatchedMesh[], update(dt: number): void, state(): object, lod: boolean }>}
 */
export async function setupProps({ nodes, houses, camera, renderer, cellBase, zoom }) {
  const jobs = new Map();          // geometry.uuid -> { g, table, base }: the levels to make (lodWorker.js)
  const groups = new Map();        // material (each house has its own) -> { house, parent, nodes, geometries }
  for (const node of nodes) {
    const g = node.geometry, table = LODS[node.material.name] ?? DEFAULT;
    if (!jobs.has(g.uuid)) jobs.set(g.uuid, { g, table, base: BASE[node.material.name] ?? 0.001 });
    let group = groups.get(node.material);
    if (!group) groups.set(node.material, group = { house: houses.findIndex((h) => h.owns(node.name)), parent: node.parent, far: table.map((l) => l[0]), nodes: [], geometries: new Set() });
    group.nodes.push(node);
    group.geometries.add(g);
  }
  // The 3 levels of each geometry: level 0 with the error `base`, 2 levels with fewer triangles from the mesh of the
  // file. Without WebAssembly: 3 times the geometry.
  const levels = new Map();        // geometry.uuid -> its 3 levels
  await Promise.all([...jobs.values()].map(async ({ g, table, base }) => {
    const { first, levels: ind } = await propLevelsAsync(g, table, base, PRUNE_ABOVE);
    const index = g.index.array, out = [first === -1 ? g : withIndex(g, first)];
    table.forEach((_, n) => {
      const indices = ind[n] === -1 ? index : ind[n];
      out.push(indices.length < out[n].index.count ? withIndex(g, indices) : out[n]);
    });
    levels.set(g.uuid, out);
  }));
  // A coarse level: the index of the level, no vertices of its own. BatchedMesh.addGeometry with 0 reserved vertices
  // gives it the vertex start of the next geometry (level 0 of the same model, added right after it), and
  // setGeometryAt writes each index as vertexStart + index: the levels share the vertices of level 0. Never call
  // `optimize()` or `deleteGeometry` on these batches: both move vertex ranges.
  const proxyOf = (level) => {
    const p = new THREE.BufferGeometry();
    for (const name in level.attributes) {
      const a = level.attributes[name];
      p.setAttribute(name, new THREE.BufferAttribute(new a.array.constructor(0), a.itemSize, a.normalized));
    }
    p.setIndex(level.index);
    p.boundingBox = level.boundingBox;
    p.boundingSphere = level.boundingSphere;
    return p;
  };
  const batches = [], items = [];
  const inv = new THREE.Matrix4();
  for (const [material, { house, parent, far, nodes: list, geometries }] of groups) {
    let vertices = 0, indices = 0;
    for (const g of geometries) {
      const lv = levels.get(g.uuid);
      vertices += lv[0].attributes.position.count;
      for (const level of new Set(lv)) indices += level.index.count;
    }
    const batch = new THREE.BatchedMesh(list.length, vertices, indices, material);
    batch.name = `props__${houses[house].key}_${material.name}`;
    const ids = new Map();         // level geometry -> its id in this batch
    for (const g of geometries) {
      const lv = levels.get(g.uuid);
      for (const level of new Set(lv)) {      // the coarse levels first: they start where level 0 starts
        if (level === lv[0] || ids.has(level)) continue;
        const proxy = proxyOf(level);
        ids.set(level, batch.addGeometry(proxy, 0, level.index.count));
        proxy.dispose();
      }
      ids.set(lv[0], batch.addGeometry(lv[0]));
    }
    const cells = new Int16Array(list.length);
    parent.updateWorldMatrix(true, false);
    inv.copy(parent.matrixWorld).invert();
    for (const node of list) {
      const lv = levels.get(node.geometry.uuid), geo = lv.map((level) => ids.get(level));
      const id = batch.addInstance(geo[0]);
      node.updateWorldMatrix(false, false);
      const rest = new THREE.Matrix4().multiplyMatrices(inv, node.matrixWorld);
      batch.setMatrixAt(id, rest);
      cells[id] = cellBase(house) + +/_(\d+)_\d+$/.exec(node.name)[1];
      items.push({ node, batch, id, house, geo, tris: lv.map((level) => level.index.count / 3), level: 0, shown: true, rest, at: node.getWorldPosition(new THREE.Vector3()), far });
    }
    batch.userData.cells = cells;
    batch.castShadow = list[0].castShadow;
    batch.receiveShadow = list[0].receiveShadow;
    batch.userData.k16static = true;       // shadows.js
    batch.sortObjects = false;
    parent.add(batch);
    batches.push(batch);
    for (const node of list) node.removeFromParent();
  }
  // the batches have the vertex data now
  for (const lv of levels.values()) for (const level of new Set(lv)) level.dispose();

  let lod = true, wait = 0;
  const count = (list) => {
    const n = [0, 0, 0];
    let triangles = 0;
    for (const it of list) {
      n[it.level]++;
      if (it.shown) triangles += it.tris[it.level];
    }
    return { instances: list.length, levels: n, triangles };
  };
  return {
    batches,
    /** Each frame: the models that a crater took are gone; each `TICK` seconds the level of each model for its distance. */
    update(dt) {
      wait -= dt;
      const tick = wait <= 0;
      if (tick) wait = TICK;
      const eye = camera.position, k = tick && lod ? 1 / zoom() : 0;
      for (const it of items) {
        if (it.node.visible !== it.shown) {
          it.shown = it.node.visible;
          it.batch.setMatrixAt(it.id, it.shown ? it.rest : ZERO);
          renderer.shadowMap.needsUpdate = true;
        }
        if (!tick) continue;
        const level = lod ? pick(it.level, eye.distanceTo(it.at) * k, it.far) : 0;
        if (level === it.level) continue;
        it.level = level;
        it.batch.setGeometryIdAt(it.id, it.geo[level]);
      }
    },
    /** `instances`, `levels` (the number of models at each level), `triangles` (of the models that are there), and the same for each house. */
    state: () => ({ ...count(items), lod, houses: houses.map((_, i) => count(items.filter((it) => it.house === i))) }),
    /** `false` = all models with the mesh of the file (to compare). */
    get lod() { return lod; },
    set lod(on) {
      lod = !!on;
      wait = 0;
    },
  };
}
