import * as THREE from 'three';
import { asset } from './assets.js';

// The billboard trees of the site (k16_meta.json `trees`, blender/build_site.py `place_trees`; the atlas
// public/trees/ of blender/build_trees.py).
//
// A tree is 3 crossed quads in the yard (60° apart) and 2 on the horizon (90° apart), with the picture of its kind
// on both sides (the second quad has the picture mirrored). Each quad is there twice, once for each side: the
// normals are those of a sphere round the crown (the light falls on a round crown, also on the back side), and a
// double-sided material would turn them round on the back side. All trees are one BatchedMesh with one alpha-tested
// material: one draw call, about 10 triangles a tree. No levels of detail, no wind, no occlusion culling.
//
// The trees cast the shadow of the sun and of the lamps (static casters: shadows.js). A tree in a crater is gone
// (terrain.dugAt at its foot), and comes back when the ground is rebuilt. Bullets go through the trees (no collision
// triangles: a crater would leave an invisible collider); the player collides with the trunks only (`collide`).
//
// Alpha test and mipmaps: the far mip levels of a crown are its leaves averaged with the gaps; the alpha falls under
// the test and a far tree would lose its leaves. The fragment shader raises the alpha with the mip level
// (`COVER` per level), so a far crown keeps about the cover of the near one.

const TICK = 0.5;              // seconds between 2 checks of the craters
const CELL = 8;                // m: the cells of the trunk grid of `collide`
const TRUNK_H = 3;             // m: the height of the trunk cylinder of `collide`
const COVER = 0.25;            // more alpha for each mip level
const SPARE_GAP = 1.5;         // m between the spare trees of the warm-up
const FACE = 0.8;              // the part of the face normal in the normal of a card
const _m = new THREE.Matrix4(), _q = new THREE.Quaternion(), _p = new THREE.Vector3(), _s = new THREE.Vector3();
const UP = new THREE.Vector3(0, 1, 0);

/**
 * The geometry of one kind: `quads` crossed quads of w × h metres (foot at the origin), each quad twice (front and
 * back face), uv of the rectangle `uv` of the atlas (mirrored on every second quad). The normal is the normal of a
 * sphere round the crown plus FACE × the normal of the face: the normal of a sphere alone lies in the plane of a quad
 * through the axis (the view at a right angle to it, a glancing light for the shader).
 */
function treeGeometry({ uv: [u0, v0, u1, v1], w, h }, quads) {
  const pos = [], nor = [], tex = [], index = [];
  const n = new THREE.Vector3(), face = new THREE.Vector3();
  for (let q = 0; q < quads; q++) {
    const a = (q * Math.PI) / quads, c = Math.cos(a), s = Math.sin(a), flip = q % 2 === 1;
    const corners = [[-w / 2, 0], [w / 2, 0], [w / 2, h], [-w / 2, h]];
    for (const back of [false, true]) {
      const b = pos.length / 3;
      face.set(s, 0, c).multiplyScalar(back ? -FACE : FACE);
      for (const [x, y] of corners) {
        const px = x * c, pz = -x * s;
        pos.push(px, y, pz);
        n.set(px / (w / 2), 0.6 + (y / h - 0.55), pz / (w / 2)).normalize().add(face).normalize();
        nor.push(n.x, n.y, n.z);
        const u = (x / w + 0.5) * (u1 - u0);
        tex.push(flip ? u1 - u : u0 + u, y === 0 ? v0 : v1);
      }
      if (back) index.push(b, b + 2, b + 1, b, b + 3, b + 2);
      else index.push(b, b + 1, b + 2, b, b + 2, b + 3);
    }
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
  g.setAttribute('normal', new THREE.Float32BufferAttribute(nor, 3));
  g.setAttribute('uv', new THREE.Float32BufferAttribute(tex, 2));
  g.setIndex(index);
  g.computeBoundingBox();
  g.computeBoundingSphere();
  return g;
}

/**
 * @param {object} o
 * @param {THREE.Scene} o.scene
 * @param {object} o.meta                    k16_meta.json: `trees` {kinds, list: [[kind, x, y, z, yaw, scale]]}, `ground`
 * @param {THREE.WebGLRenderer} o.renderer   the static shadows are drawn again when a tree goes or comes back
 * @param {object} o.terrain                 terrain.js: `dugAt`, `gen`, `baseY`
 * @param {object} o.lights                  lights.js: `patchTree` (the light of the lamps)
 * @param {object} o.autumn                  autumn.js: `patch`
 * @returns {Promise<{ batch: THREE.BatchedMesh, update(dt: number): void, collide(cap: object): ({ normal: THREE.Vector3, depth: number } | null),
 *   warm(at: THREE.Vector3): void, warmEnd(): void, state(): object, aa: boolean }>}
 */
export async function setupTrees({ scene, meta, renderer, terrain, lights, autumn }) {
  const [atlas, map] = await Promise.all([
    fetch(asset('trees/trees.json')).then((r) => r.json()),
    new THREE.TextureLoader().loadAsync(asset('trees/trees.png')),
  ]);
  map.colorSpace = THREE.SRGBColorSpace;
  map.anisotropy = Math.min(4, renderer.capabilities.getMaxAnisotropy());
  const kinds = meta.trees.kinds.map((name) => ({ name, ...atlas.kinds[name] }));
  const list = meta.trees.list;

  const material = new THREE.MeshStandardMaterial({ name: 'k16_trees', map, alphaTest: 0.5, roughness: 0.9, metalness: 0 });
  material.shadowSide = THREE.DoubleSide;
  const [AW, AH] = atlas.size;
  material.onBeforeCompile = (shader) => {
    shader.fragmentShader = shader.fragmentShader.replace('#include <alphatest_fragment>', /* glsl */ `
      {
        vec2 k16td = fwidth(vMapUv * vec2(${AW}.0, ${AH}.0));
        diffuseColor.a *= 1.0 + max(0.0, log2(max(max(k16td.x, k16td.y), 1e-6))) * ${COVER.toFixed(2)};
      }
      #include <alphatest_fragment>`);
  };
  material.customProgramCacheKey = () => 'k16-trees';

  // the geometries: [kind][0] = yard (3 quads), [kind][1] = horizon (2 quads)
  const ground = meta.ground;
  const inYard = (x, z) => x >= ground.x0 && x <= ground.x0 + (ground.nx - 1) * ground.cell
    && z >= ground.z0 && z <= ground.z0 + (ground.nz - 1) * ground.cell;
  const geos = kinds.map((k) => [treeGeometry(k, 3), treeGeometry(k, 2)]);
  let vertices = 0, indices = 0;
  for (const pair of geos) for (const g of pair) { vertices += g.attributes.position.count; indices += g.index.count; }
  const batch = new THREE.BatchedMesh(list.length + kinds.length, vertices, indices, material);
  batch.name = 'trees';
  const ids = geos.map((pair) => pair.map((g) => batch.addGeometry(g)));
  for (const pair of geos) for (const g of pair) g.dispose();

  const trees = [], grid = new Map();
  const key = (i, k) => (i + 32768) * 65536 + (k + 32768);
  const tris = (g) => g.index.count / 3;
  for (const [kind, x, y, z, yaw, s] of list) {
    const yard = inYard(x, z);
    const id = batch.addInstance(ids[kind][yard ? 0 : 1]);
    batch.setMatrixAt(id, _m.compose(_p.set(x, y, z), _q.setFromAxisAngle(UP, yaw), _s.setScalar(s)));
    const t = { id, kind, x, y, z, r: kinds[kind].trunk * s, yard, shown: true, tris: tris(geos[kind][yard ? 0 : 1]) };
    trees.push(t);
    const cell = key(Math.floor(x / CELL), Math.floor(z / CELL));
    let c = grid.get(cell);
    if (!c) grid.set(cell, c = []);
    c.push(t);
  }
  // one spare tree of each kind (yard geometry): the warm-up shows it next to the player (shadow programs)
  const spares = kinds.map((_, kind) => {
    const id = batch.addInstance(ids[kind][0]);
    batch.setVisibleAt(id, false);
    return id;
  });
  const yardTrees = trees.filter((t) => t.yard);
  batch.castShadow = batch.receiveShadow = true;
  batch.userData.k16static = true;      // shadows.js: a static caster (renderer.shadowMap.needsUpdate when a tree goes)
  batch.sortObjects = false;
  batch.frustumCulled = false;          // the trees are on the whole site: only the culling of each tree counts
  scene.add(batch);
  autumn.patch(batch);
  material.envMapIntensity = 1.0;       // autumn.patch gives a material without weather the light of a room
  lights.patchTree(batch, true);

  // the horizon geometries once more, for the sets of the territory tiles (town.js): each set is a BatchedMesh of
  // its own with the same material; its trunks are in `grid` with the key of the set (no crater rule)
  const sets = new Map();        // key -> { batch, trees }
  function addSet(key, rows) {
    if (sets.has(key)) removeSet(key);
    if (!rows.length) return;
    let v = 0, ix = 0;
    for (const g of geos) { v += g[1].attributes.position.count; ix += g[1].index.count; }
    const b = new THREE.BatchedMesh(rows.length, v, ix, material);
    b.name = `trees_${key}`;
    const gid = geos.map((pair) => b.addGeometry(pair[1]));
    const own = [];
    for (const [kind, x, y, z, yaw, sc] of rows) {
      const id = b.addInstance(gid[kind]);
      b.setMatrixAt(id, _m.compose(_p.set(x, y, z), _q.setFromAxisAngle(UP, yaw), _s.setScalar(sc)));
      const t = { id, kind, x, y, z, r: kinds[kind].trunk * sc, yard: false, shown: true, tris: tris(geos[kind][1]), set: key };
      own.push(t);
      const cell = key2(Math.floor(x / CELL), Math.floor(z / CELL));
      let c = grid.get(cell);
      if (!c) grid.set(cell, c = []);
      c.push(t);
    }
    b.castShadow = b.receiveShadow = true;
    b.userData.k16static = true;
    b.sortObjects = false;
    b.perObjectFrustumCulled = false;      // a tile of 8-triangle trees: the sphere of the set culls them all at once
    b.computeBoundingSphere();
    scene.add(b);
    sets.set(key, { batch: b, trees: own });
  }
  function removeSet(key) {
    const s = sets.get(key);
    if (!s) return;
    sets.delete(key);
    scene.remove(s.batch);
    s.batch.dispose();
    for (const t of s.trees) {
      const c = grid.get(key2(Math.floor(t.x / CELL), Math.floor(t.z / CELL)));
      if (!c) continue;
      const i = c.indexOf(t);
      if (i >= 0) c.splice(i, 1);
    }
  }
  const key2 = key;

  let wait = 0, gen = -1;
  const _push = { normal: new THREE.Vector3(), depth: 0 }, _c = new THREE.Vector3();
  return {
    batch,
    addSet,
    removeSet,
    /** Calls `fn(t)` for each shown tree within `r` m of (x, z): `t.x`, `t.y` (the ground), `t.z`, `t.kind`. */
    near(x, z, r, fn) {
      const i0 = Math.floor((x - r) / CELL), i1 = Math.floor((x + r) / CELL);
      const k0 = Math.floor((z - r) / CELL), k1 = Math.floor((z + r) / CELL);
      for (let i = i0; i <= i1; i++) {
        for (let k = k0; k <= k1; k++) {
          const c = grid.get(key(i, k));
          if (c) for (const t of c) if (t.shown && (t.x - x) ** 2 + (t.z - z) ** 2 < r * r) fn(t);
        }
      }
    },
    /** Each TICK seconds after a change of the ground: the trees in a crater go, the others come back. */
    update(dt) {
      wait -= dt;
      if (wait > 0) return;
      wait = TICK;
      if (terrain.gen === gen) return;
      gen = terrain.gen;
      let changed = false;
      for (const t of yardTrees) {
        const shown = !terrain.dugAt(t.x, t.z);
        if (shown === t.shown) continue;
        t.shown = shown;
        batch.setVisibleAt(t.id, shown);
        changed = true;
      }
      if (changed) renderer.shadowMap.needsUpdate = true;
    },
    /**
     * The trunks (vertical cylinders, TRUNK_H high) push a capsule (`start`, `end`, `radius`) out: { normal, depth }
     * (reused) of the deepest contact, or null. The same form as lights.collide.
     */
    collide(cap) {
      let found = false;
      _push.depth = 0;
      const i0 = Math.floor((Math.min(cap.start.x, cap.end.x) - cap.radius - 1) / CELL);
      const i1 = Math.floor((Math.max(cap.start.x, cap.end.x) + cap.radius + 1) / CELL);
      const k0 = Math.floor((Math.min(cap.start.z, cap.end.z) - cap.radius - 1) / CELL);
      const k1 = Math.floor((Math.max(cap.start.z, cap.end.z) + cap.radius + 1) / CELL);
      for (let i = i0; i <= i1; i++) {
        for (let k = k0; k <= k1; k++) {
          const c = grid.get(key(i, k));
          if (!c) continue;
          for (const t of c) {
            if (!t.shown) continue;
            for (const f of [0, 0.5, 1]) {
              _c.lerpVectors(cap.start, cap.end, f);
              if (_c.y < t.y - cap.radius || _c.y > t.y + TRUNK_H + cap.radius) continue;
              const dx = _c.x - t.x, dz = _c.z - t.z, d = Math.hypot(dx, dz), depth = cap.radius + t.r - d;
              if (d === 0 || depth <= _push.depth) continue;
              _push.depth = depth;
              _push.normal.set(dx / d, 0, dz / d);
              found = true;
            }
          }
        }
      }
      return found ? _push : null;
    },
    /** The warm-up (main.js): the spare trees stand 6 m from `at`, in the sun shadow, so their programs compile. */
    warm(at) {
      spares.forEach((id, n) => {
        const x = at.x + 6, z = at.z + (n - (spares.length - 1) / 2) * SPARE_GAP;
        batch.setMatrixAt(id, _m.compose(_p.set(x, terrain.baseY(x, z), z), _q.identity(), _s.setScalar(1)));
        batch.setVisibleAt(id, true);
      });
      renderer.shadowMap.needsUpdate = true;
    },
    warmEnd() {
      for (const id of spares) batch.setVisibleAt(id, false);
      renderer.shadowMap.needsUpdate = true;
    },
    /** `trees`, `shown`, `yard` (trees in the yard), `kinds` (count of each kind), `triangles` (of the shown trees). */
    state() {
      const count = {};
      let shown = 0, triangles = 0;
      for (const t of trees) {
        count[kinds[t.kind].name] = (count[kinds[t.kind].name] ?? 0) + 1;
        if (!t.shown) continue;
        shown++;
        triangles += t.tris;
      }
      let setTrees = 0;
      for (const s of sets.values()) setTrees += s.trees.length;
      return { trees: trees.length, shown, yard: yardTrees.length, kinds: count, triangles, sets: sets.size, setTrees };
    },
    /** Graphics option `aa` (4 × MSAA of the view): the cards use alpha to coverage, smoother edges. */
    get aa() { return material.alphaToCoverage; },
    set aa(on) {
      if (material.alphaToCoverage === !!on) return;
      material.alphaToCoverage = !!on;
      material.needsUpdate = true;
    },
  };
}
