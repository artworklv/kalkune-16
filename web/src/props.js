import * as THREE from 'three';
import { MeshoptSimplifier } from 'three/addons/libs/meshopt_simplifier.module.js';

// The Poly Haven models at the entrances (shrubs, nettles, manhole parts: the top nodes `prop_*` of k16.glb).
//
// They are 63% of the static triangles of a house: a nettle of 0.5 m has 6 000 to 8 000 triangles. Here all models
// with one material of one house become one BatchedMesh (as the door leaves in main.js), and each model has 3 levels
// of detail: the mesh of the file and 2 meshes with fewer triangles (meshoptimizer, made at the loading). The
// distance to the camera selects the level of each model. Houses 16 and 20 share the meshes of the file: each mesh is
// made simpler once.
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
const BACK = 0.87;                  // a finer level returns at 87% of the distance: no flicker at a limit
const TICK = 0.25;                  // seconds between two checks
const PRUNE_ABOVE = 0.6;            // the last level kept more than this part of the triangles: again without its loose parts
const ZERO = new THREE.Matrix4().makeScale(0, 0, 0);

// The vertex data of `g` with the index `indices`.
function withIndex(g, indices) {
  const level = new THREE.BufferGeometry();
  for (const name in g.attributes) level.setAttribute(name, g.attributes[name]);
  level.setIndex(new THREE.BufferAttribute(indices, 1));
  level.boundingBox = g.boundingBox;
  level.boundingSphere = g.boundingSphere;
  return level;
}

// The 3 levels of a geometry: [the geometry, 2 geometries with fewer triangles]. Without WebAssembly: 3 times the geometry.
function levelsOf(g, table) {
  if (!g.boundingBox) g.computeBoundingBox();
  if (!g.boundingSphere) g.computeBoundingSphere();
  if (!MeshoptSimplifier.supported) return [g, g, g];
  const pos = g.attributes.position, index = g.index.array;
  let positions = pos.array;
  if (pos.isInterleavedBufferAttribute || pos.itemSize !== 3 || pos.normalized || !(positions instanceof Float32Array)) {
    positions = new Float32Array(pos.count * 3);
    for (let i = 0; i < pos.count; i++) {
      positions[3 * i] = pos.getX(i);
      positions[3 * i + 1] = pos.getY(i);
      positions[3 * i + 2] = pos.getZ(i);
    }
  }
  const out = [g];
  table.forEach(([, part, error], n) => {
    const target = Math.max(3, Math.floor(index.length * part / 3) * 3);
    let [indices] = MeshoptSimplifier.simplify(index, positions, 3, target, error);
    if (n === table.length - 1 && indices.length > PRUNE_ABOVE * index.length) [indices] = MeshoptSimplifier.simplify(index, positions, 3, target, error, ['Prune']);
    out.push(indices.length >= 3 && indices.length < out[n].index.count ? withIndex(g, indices) : out[n]);
  });
  return out;
}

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
  await MeshoptSimplifier.ready;
  const levels = new Map();        // geometry.uuid -> its 3 levels
  const groups = new Map();        // material (each house has its own) -> { house, parent, nodes, geometries }
  for (const node of nodes) {
    const g = node.geometry, table = LODS[node.material.name] ?? DEFAULT;
    if (!levels.has(g.uuid)) levels.set(g.uuid, levelsOf(g, table));
    let group = groups.get(node.material);
    if (!group) groups.set(node.material, group = { house: houses.findIndex((h) => h.owns(node.name)), parent: node.parent, far: table.map((l) => l[0]), nodes: [], geometries: new Set() });
    group.nodes.push(node);
    group.geometries.add(g);
  }
  const batches = [], items = [];
  const inv = new THREE.Matrix4();
  for (const [material, { house, parent, far, nodes: list, geometries }] of groups) {
    let vertices = 0, indices = 0;
    for (const g of geometries) {
      for (const level of new Set(levels.get(g.uuid))) {
        vertices += level.attributes.position.count;
        indices += level.index.count;
      }
    }
    const batch = new THREE.BatchedMesh(list.length, vertices, indices, material);
    batch.name = `props__${houses[house].key}_${material.name}`;
    const ids = new Map();         // level geometry -> its id in this batch
    for (const g of geometries) for (const level of levels.get(g.uuid)) if (!ids.has(level)) ids.set(level, batch.addGeometry(level));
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
        let level = 0;
        if (lod) {
          const d = eye.distanceTo(it.at) * k;
          level = it.level;
          while (level < 2 && d > it.far[level]) level++;
          while (level > 0 && d < it.far[level - 1] * BACK) level--;
        }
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
