import * as THREE from 'three';
import { CubeOctree } from './octree.js';
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js';
import { NOISE_GLSL, valueNoise, jag, rng } from './noise.js';
import { createTerrain, TERRAIN_GLSL, LOW_UP, HOUSE, GROUND } from './terrain.js';

// Destructible walls and the collapse of the house.
//
// Holes: a blast removes the wall material inside a sphere (server event `boom`/`blast` with `hole` > 0). All clients
// keep the same list of spheres. A 3D texture holds their union as a signed distance field (metres). The building
// shaders discard the wall faces inside it (with a jagged edge), darken the surfaces near it (soot), and the
// collision code ignores the wall triangles there. Floor slabs, ceilings, balcony slabs and the roof are harder: a
// hole cuts them only where it is `SLAB_CUT` deep. Liner meshes show the broken wall and slab thickness at the edge
// of a hole, rebar rods stick out of it.
//
// Balconies: when the holes take a large part of a balcony slab or its support at the wall, the balcony breaks off.
// The green channel of the field removes it from the building (no noise: the facade behind it stays), and a separate
// mesh of the balcony tips over, falls as a Rapier body and breaks into pieces at the first hard impact. Which balconies
// break follows from the hole list, so all clients agree; the flight of the pieces is each client's own.
//
// Craters and soil: terrain.js. The building shaders here drop the low site faces over changed ground and lay the
// thrown soil on the ground; the world collision takes the soil from terrain.js.
//
// Collapse: the building cells (one section x one level, see `split_cells` in blender/build_k16.py) get a transform
// each, applied in the vertex shader. A 1D model per section crushes the storeys one after another (crush-down, then
// crush-up), from the storey with the most holes. Afterwards a rubble heap replaces the building for collision.

const LEVELS = ['B1', 'F1', 'F2', 'F3', 'F4', 'F5', 'AT'];
const CELLS = 4 * LEVELS.length;
const DECO = 1000;                        // cell code offset: cut every face of the cell (deco, glass), not only walls
const NOCUT = 2000;                       // cell code offset: follow the cell at a collapse, never cut (rebar)
const SLAB_CUT = -0.35;                   // a hole cuts slabs only this deep inside its sphere (metres)

const FH_GLSL = '2.8', SLAB_GLSL = '0.22';     // floor to floor, slab thickness (build_k16.py FH, SLAB)

// JS twin of k16dKeep (GLSL below): horizontal faces that are cut like slabs (SLAB_CUT), not like walls.
function keepHorizontal(x, y, z) {
  if (x < -0.16 || x > 64.16 || z < -0.16 || z > 9.96 || y < -2.35) return true;
  const m = (((y + 0.5) % 2.8) + 2.8) % 2.8 - 0.5;
  if (Math.abs(m) < 0.03 || Math.abs(m + 0.22) < 0.03) return true;
  const xw = ((x % 16) + 16) % 16;
  return xw > 6.35 && xw < 9.65 && z < 4.95;
}
// JS twin of k16dStair: inside the walls of a stair hall (flights, landings, rails) nothing is cut.
function inStair(x, z) {
  const xw = ((x % 16) + 16) % 16;
  return x > 0 && x < 64 && xw > 6.5 && xw < 9.5 && z > 0.16 && z < 4.82;
}
// JS twin of k16dSlab: the horizontal faces that a deep hole cuts. Not the basement floor on the ground, not the
// porches and pads outside the walls.
function slabCuttable(x, y, z) {
  const outside = x < -0.16 || x > 64.16 || z < -0.16 || z > 9.96;
  return outside ? y > -0.5 : y > -2.35;
}

// ---------------------------------------------------------------- hole field
const F_MIN = new THREE.Vector3(-2, -3.5, -3);
const F_CELL = 0.25;
const NX = 272, NY = 84, NZ = 64;         // 68 x 21 x 16 m: the house with its balconies, porches and roof

// Two channels: red = distance to the union of the hole spheres, green = distance to the broken-off balconies.
class HoleField {
  constructor() {
    this.data = new Uint8Array(NX * NY * NZ * 2).fill(255);
    this.texture = new THREE.Data3DTexture(this.data, NX, NY, NZ);
    this.texture.format = THREE.RGFormat;
    this.texture.type = THREE.UnsignedByteType;
    this.texture.minFilter = this.texture.magFilter = THREE.LinearFilter;
    this.texture.unpackAlignment = 1;
    this.texture.needsUpdate = true;
    this.count = 0;
    this.boxes = 0;
    this.gen = 0;          // changes with every write: caches of cut tests compare it
  }

  // writes min(old, distance) into channel `ch` for the voxels within `pad` of the box lo..hi
  write(ch, lo, hi, pad, dist) {
    const i0 = (c, m) => Math.max(0, Math.floor((c - pad - m) / F_CELL));
    const i1 = (c, m, n) => Math.min(n - 1, Math.ceil((c + pad - m) / F_CELL));
    for (let k = i0(lo[2], F_MIN.z), k1 = i1(hi[2], F_MIN.z, NZ); k <= k1; k++) {
      const z = F_MIN.z + (k + 0.5) * F_CELL;
      for (let j = i0(lo[1], F_MIN.y), j1 = i1(hi[1], F_MIN.y, NY); j <= j1; j++) {
        const y = F_MIN.y + (j + 0.5) * F_CELL;
        const at = NX * (j + NY * k);
        for (let i = i0(lo[0], F_MIN.x), ie = i1(hi[0], F_MIN.x, NX); i <= ie; i++) {
          const x = F_MIN.x + (i + 0.5) * F_CELL;
          const v = Math.round((Math.min(1, Math.max(-1, dist(x, y, z))) + 1) * 127.5);
          const a = (at + i) * 2 + ch;
          if (v < this.data[a]) this.data[a] = v;
        }
      }
    }
    this.gen++;
    this.texture.needsUpdate = true;
  }

  add(cx, cy, cz, r) {
    this.write(0, [cx - r, cy - r, cz - r], [cx + r, cy + r, cz + r], 1, (x, y, z) => Math.hypot(x - cx, y - cy, z - cz) - r);
    this.count++;
  }

  /** Box lo..hi (exact signed distance: flat faces stay flat after the trilinear filter). */
  addBox(lo, hi) {
    this.write(1, lo, hi, 1, (x, y, z) => {
      const dx = Math.max(lo[0] - x, x - hi[0]), dy = Math.max(lo[1] - y, y - hi[1]), dz = Math.max(lo[2] - z, z - hi[2]);
      return Math.hypot(Math.max(dx, 0), Math.max(dy, 0), Math.max(dz, 0)) + Math.min(Math.max(dx, dy, dz), 0);
    });
    this.boxes++;
  }

  clear() {
    this.data.fill(255);
    this.count = 0;
    this.boxes = 0;
    this.gen++;
    this.texture.needsUpdate = true;
  }

  // channel `ch` in metres (+1 = far, and outside the box of the field: house 18), trilinear like the GPU
  read(ch, x, y, z) {
    const gx = (x - F_MIN.x) / F_CELL, gy = (y - F_MIN.y) / F_CELL, gz = (z - F_MIN.z) / F_CELL;
    if (gx < 0 || gx > NX || gy < 0 || gy > NY || gz < 0 || gz > NZ) return 1;
    const fx = Math.min(NX - 1.001, Math.max(0, gx - 0.5));
    const fy = Math.min(NY - 1.001, Math.max(0, gy - 0.5));
    const fz = Math.min(NZ - 1.001, Math.max(0, gz - 0.5));
    const i = Math.floor(fx), j = Math.floor(fy), k = Math.floor(fz);
    const tx = fx - i, ty = fy - j, tz = fz - k;
    const d = this.data, a = (i + NX * (j + NY * k)) * 2 + ch, sx = 2, sy = NX * 2, sz = NX * NY * 2;
    const l = (p, q, t) => p + (q - p) * t;
    const v = l(l(l(d[a], d[a + sx], tx), l(d[a + sy], d[a + sy + sx], tx), ty),
      l(l(d[a + sz], d[a + sz + sx], tx), l(d[a + sz + sy], d[a + sz + sy + sx], tx), ty), tz);
    return v / 127.5 - 1;
  }

  /** Signed distance to the hole union in metres (+1 = far). */
  sdf(x, y, z) { return this.read(0, x, y, z); }

  /** Signed distance to the broken-off balconies (< 0 = the balcony is gone there). */
  box(x, y, z) { return this.boxes ? this.read(1, x, y, z) : 1; }
}

// ---------------------------------------------------------------- shaders
const FIELD_GLSL = /* glsl */ `
uniform highp sampler3D k16dField;
uniform vec3 k16dMin;
uniform vec3 k16dInv;
varying vec3 vK16dRest;
varying float vK16dNy;
varying float vK16dCut;
${NOISE_GLSL}
${TERRAIN_GLSL}
uniform float k16tTop;      // terrain.js: the highest base ground of the map + LOW_UP (no low site face above it)
// red: holes, green: broken-off balconies (metres). Outside the box of the field there are none (house 18):
// without this test the edge texels reach to infinity.
vec2 k16dField2(vec3 p) {
  vec3 q = (p - k16dMin) * k16dInv;
  vec2 s = texture(k16dField, q).rg * 2.0 - 1.0;
  return any(lessThan(q, vec3(0.0))) || any(greaterThan(q, vec3(1.0))) ? vec2(1.0) : s;
}
// Horizontal surfaces cut like slabs (only deep in a hole): floors and ceilings (slab planes), the stair halls,
// everything outside the walls of the house. Sills, wall tops and lintels inside the house are cut like walls.
bool k16dKeep(vec3 p) {
  if (p.x < -0.16 || p.x > 64.16 || p.z < -0.16 || p.z > 9.96 || p.y < -2.35) return true;
  float m = mod(p.y + 0.5, ${FH_GLSL}) - 0.5;
  if (abs(m) < 0.03 || abs(m + ${SLAB_GLSL}) < 0.03) return true;
  float xw = mod(p.x, 16.0);
  return xw > 6.35 && xw < 9.65 && p.z < 4.95;
}
// Inside the walls of a stair hall nothing is cut: the flights, landings and rails stay usable.
bool k16dStair(vec3 p) {
  float xw = mod(p.x, 16.0);
  return p.x > 0.0 && p.x < 64.0 && xw > 6.5 && xw < 9.5 && p.z > 0.16 && p.z < 4.82;
}
// Slab-like faces that a deep hole cuts: not the basement floor on the ground, not the porches and pads outside.
bool k16dSlab(vec3 p) {
  bool outside = p.x < -0.16 || p.x > 64.16 || p.z < -0.16 || p.z > 9.96;
  return outside ? p.y > -0.5 : p.y > -2.35;
}
`;

const VERTEX_HEAD = /* glsl */ `
attribute float k16cell;
uniform highp sampler2D k16dCells;
varying vec3 vK16dRest;
varying float vK16dNy;
varying float vK16dCut;
mat4 k16dCellMat(float c) {
  int i = int(c + 0.5);
  return mat4(texelFetch(k16dCells, ivec2(0, i), 0), texelFetch(k16dCells, ivec2(1, i), 0),
    texelFetch(k16dCells, ivec2(2, i), 0), texelFetch(k16dCells, ivec2(3, i), 0));
}
`;

// After <batching_vertex>: rest position (holes stay on the walls while a cell falls) and the cell transform.
const VERTEX_CELL = /* glsl */ `
float k16dC = k16cell;
vK16dCut = k16dC < -0.5 || k16dC > ${(NOCUT - 0.5).toFixed(1)} ? 0.0 : (k16dC > ${(DECO - 0.5).toFixed(1)} ? 2.0 : 1.0);
if (k16dC > ${(NOCUT - 0.5).toFixed(1)}) k16dC -= ${NOCUT.toFixed(1)};
else if (k16dC > ${(DECO - 0.5).toFixed(1)}) k16dC -= ${DECO.toFixed(1)};
#ifdef USE_BATCHING
  mat4 k16dM = modelMatrix * batchingMatrix;
#else
  mat4 k16dM = modelMatrix;
#endif
vK16dRest = (k16dM * vec4(position, 1.0)).xyz;
vK16dNy = normalize(mat3(k16dM) * normal).y;
mat4 k16dAnim = k16dC > -0.5 ? k16dCellMat(k16dC) : mat4(1.0);
#ifdef USE_BATCHING
  batchingMatrix = k16dAnim * batchingMatrix;
#endif
`;

const FRAGMENT_CUT = /* glsl */ `
float k16dBurn = 1.0;
// the low site faces (grass, asphalt, curbs, porches, benches) go where the ground changed; thrown soil on the rest
float k16tCover = 0.0;
if (vK16dRest.y < k16tTop && k16tOutside(vK16dRest)) {
  vec4 k16tT = k16tAt(vK16dRest.xz);
  if (vK16dRest.y < k16tT.a + ${LOW_UP.toFixed(3)}) {
    if (k16tT.g > 0.5) discard;
    if (vK16dNy > 0.5) k16tCover = k16tClods(vK16dRest, k16tT.b);
  }
}
{
  vec2 k16dF = k16dField2(vK16dRest);
  // a broken-off balcony goes up to the facade (4 cm of margin for the filtered box edges); the facade stays
  if (vK16dCut > 0.5 && k16dF.y < 0.04 && (vK16dRest.z < -0.162 || vK16dRest.z > 9.962)) discard;
  float s = k16dF.x;
  if (s < 0.45) {
    s += k16dJag(vK16dRest);
    if (vK16dCut > 0.5 && !k16dStair(vK16dRest)) {
      bool wall = vK16dCut > 1.5 || abs(vK16dNy) < 0.5 || !k16dKeep(vK16dRest);
      if (wall ? s < K16D_BIAS : (s < K16D_SLAB && k16dSlab(vK16dRest))) discard;
    }
    k16dBurn = mix(K16D_SOOT, 1.0, smoothstep(0.0, 0.45, s));
  }
}
`;
/**
 * Gives a mesh the cell code of its vertices (attribute `k16cell`: see `cellCode`). House 20 uses the meshes of
 * house 16 (k16.glb has each mesh once). A geometry that has a code already is such a mesh: this mesh then gets its
 * own geometry with the same vertex data.
 */
export function setCell(mesh, code) {
  let g = mesh.geometry;
  if (g.hasAttribute('k16cell')) {
    const own = new THREE.BufferGeometry();
    own.index = g.index;
    for (const name in g.attributes) own.setAttribute(name, g.attributes[name]);
    for (const group of g.groups) own.addGroup(group.start, group.count, group.materialIndex);
    own.boundingBox = g.boundingBox;
    own.boundingSphere = g.boundingSphere;
    mesh.geometry = g = own;
  }
  g.setAttribute('k16cell', new THREE.BufferAttribute(new Float32Array(g.attributes.position.count).fill(code), 1));
}


/**
 * @param {object} o
 * @param {THREE.WebGLRenderer} o.renderer
 * @param {THREE.Scene} o.scene
 * @param {THREE.Camera} o.camera
 * @param {THREE.Object3D} o.root      the loaded building (gltf.scene)
 * @param {Octree} o.octree            collision of the standing building
 * @param {object} o.meta              k16_meta.json
 * @param {object[]} o.doors           door records of main.js
 * @param {object} [o.physics]         physics.js: its static world gets the cut (setFilter, refresh)
 * @param {object} o.light             lights.js: `patch(material)` adds the light of the lamps
 * @param {{ value: THREE.Color }} o.ambient   light on smoke and dust (autumn.js `light`)
 */
export function setupDestruction({ renderer, scene, camera, root, octree, meta, doors, audio, physics = null, light, ambient }) {
  const field = new HoleField();
  const holes = [];                  // [x, y, z, r] in the order of the server

  // cell transforms, one mat4 per texel row
  const cellData = new Float32Array(4 * 4 * CELLS);
  const cellTex = new THREE.DataTexture(cellData, 4, CELLS, THREE.RGBAFormat, THREE.FloatType);
  cellTex.minFilter = cellTex.magFilter = THREE.NearestFilter;
  const cellMats = Array.from({ length: CELLS }, () => new THREE.Matrix4());
  function uploadCells() {
    for (let i = 0; i < CELLS; i++) cellData.set(cellMats[i].elements, i * 16);
    cellTex.needsUpdate = true;
  }
  uploadCells();

  const uniforms = {
    k16dField: { value: field.texture },
    k16dMin: { value: F_MIN },
    k16dInv: { value: new THREE.Vector3(1 / (NX * F_CELL), 1 / (NY * F_CELL), 1 / (NZ * F_CELL)) },
    k16dCells: { value: cellTex },
    k16tMap: { value: null },          // terrain.js: the changed ground
    k16tTop: { value: 0 },
  };

  /** Adds the hole cut, the soot and the cell transform to a building material (keeps earlier patches). */
  // `liner`: a mesh on the edge of a hole (moved by its own cell attribute, cut only when a later hole takes its
  // edge); `slab`: a liner on a slab edge, at SLAB_CUT
  function patch(material, { liner = false, slab = false } = {}) {
    if (material.userData.k16d) return;
    material.userData.k16d = true;
    const prev = material.onBeforeCompile;
    const prevKey = material.customProgramCacheKey;
    const lb = (SLAB_CUT - 0.06).toFixed(2);
    material.defines = {
      ...material.defines,
      K16D_BIAS: slab ? lb : liner ? '-0.06' : '0.0',
      K16D_SLAB: liner ? lb : SLAB_CUT.toFixed(2),
      K16D_SOOT: liner ? '0.7' : '0.36',
    };
    if (liner) material.defines.K16D_ATTR_ANIM = '';
    material.onBeforeCompile = (shader, r) => {
      prev.call(material, shader, r);
      Object.assign(shader.uniforms, uniforms);
      shader.vertexShader = VERTEX_HEAD + shader.vertexShader
        .replace('#include <batching_vertex>', '#include <batching_vertex>\n' + VERTEX_CELL)
        .replace('#include <beginnormal_vertex>', '#include <beginnormal_vertex>\n#ifdef K16D_ATTR_ANIM\nobjectNormal = mat3(k16dAnim) * objectNormal;\n#endif')
        .replace('#include <begin_vertex>', '#include <begin_vertex>\n#ifdef K16D_ATTR_ANIM\ntransformed = (k16dAnim * vec4(transformed, 1.0)).xyz;\n#endif');
      shader.fragmentShader = FIELD_GLSL + shader.fragmentShader
        .replace('#include <clipping_planes_fragment>', '#include <clipping_planes_fragment>\n' + FRAGMENT_CUT)
        .replace('#include <map_fragment>', '#include <map_fragment>\ndiffuseColor.rgb = mix(diffuseColor.rgb, k16tDirt(vK16dRest), k16tCover) * k16dBurn;');
    };
    material.customProgramCacheKey = () => `${prevKey.call(material)}|k16d${liner ? 'L' : ''}${slab ? 'S' : ''}`;
    material.needsUpdate = true;
  }

  // shadows: the same cut and cell transform in the depth pass (sun) and in the distance pass (lamps)
  const depthMaterial = new THREE.MeshDepthMaterial();
  patch(depthMaterial);
  const distanceMaterial = new THREE.MeshDistanceMaterial();
  patch(distanceMaterial);

  // ---------------------------------------------------------------- world collision (holes and ruins)
  let ruined = false;
  let rubbleOctree = null;
  const active = () => (ruined && rubbleOctree) || octree;
  const _tris = [];
  const _q = new THREE.Vector3(), _hit = new THREE.Vector3(), _c1 = new THREE.Vector3(), _c2 = new THREE.Vector3();
  const _sphere = new THREE.Sphere();

  function triNormal(t) {
    if (!t.k16n) t.k16n = t.getNormal(new THREE.Vector3());
    return t.k16n;
  }
  // How deep in a hole the shaders cut a triangle: 0 for walls (and the sills and wall tops inside the house),
  // SLAB_CUT for floors, ceilings, balcony slabs and the roof, NaN for never (stair halls, the ground, curbs, porches).
  function cutDepth(t) {
    if (t.k16c === undefined) {
      const n = triNormal(t);
      const x = (t.a.x + t.b.x + t.c.x) / 3, y = (t.a.y + t.b.y + t.c.y) / 3, z = (t.a.z + t.b.z + t.c.z) / 3;
      if (inStair(x, z)) t.k16c = NaN;
      else if (Math.abs(n.y) < 0.5) t.k16c = (x > -0.2 && x < 64.2 && z > -0.2 && z < 10) || Math.max(t.a.y, t.b.y, t.c.y) > -0.85 ? 0 : NaN;
      else if (!keepHorizontal(x, y, z)) t.k16c = 0;
      else t.k16c = slabCuttable(x, y, z) ? SLAB_CUT : NaN;
      t.k16m = [x, y, z];
    }
    return t.k16c;
  }
  // a triangle of a broken-off balcony (not the facade it hung on)
  function brokenOff(t) {
    if (!field.boxes) return false;
    cutDepth(t);
    const m = t.k16m;
    return (m[2] < -0.18 || m[2] > 9.98) && field.box(m[0], m[1], m[2]) < 0.04;
  }
  // a cuttable triangle; the points `a` (and `b`), projected on its plane, lie inside a hole by `margin`
  function holed(t, margin, a, b) {
    const depth = cutDepth(t);
    if (Number.isNaN(depth)) return false;
    if (brokenOff(t)) return true;
    const n = t.k16n;
    for (const p of b ? [a, b] : [a]) {
      const d = n.dot(_q.subVectors(p, t.a));
      _q.copy(p).addScaledVector(n, -d);
      if (field.sdf(_q.x, _q.y, _q.z) > depth - margin) return false;
    }
    return true;
  }
  const cutting = () => (field.count || field.boxes) && !ruined;
  // a low site face outside the house (grass, asphalt, curb, porch, bench): it goes where the ground changed
  function lowSite(t) {
    if (t.k16low === undefined) {
      const x = (t.a.x + t.b.x + t.c.x) / 3, y = (t.a.y + t.b.y + t.c.y) / 3, z = (t.a.z + t.b.z + t.c.z) / 3;
      t.k16low = (x < HOUSE.x0 - 0.03 || x > HOUSE.x1 + 0.03 || z < HOUSE.z0 - 0.03 || z > HOUSE.z1 + 0.03) && y < terrain.baseY(x, z) + LOW_UP;
    }
    return t.k16low;
  }
  const groundGone = (t, x, z) => lowSite(t) && terrain.dugAt(x, z);
  const SOIL = { surface: 'grass' };     // `hit.tri` of a ray that hits the soil
  const _n1 = new THREE.Vector3();

  const world = {
    /** Same result as Octree.capsuleIntersect, without the wall triangles inside holes; with the soil. */
    capsuleIntersect(capsule) {
      const oct = active();
      const cut = cutting(), dig = terrain.count > 0;
      if (!cut && !dig) return oct.capsuleIntersect(capsule);
      const cap = capsule.clone();
      _tris.length = 0;
      oct.getCapsuleTriangles(cap, _tris);
      let hit = false;
      for (const t of _tris) {
        if (cut && holed(t, cap.radius * 0.85, cap.start, cap.end)) continue;
        if (dig && groundGone(t, cap.start.x, cap.start.z)) continue;
        const r = oct.triangleCapsuleIntersect(cap, t);
        if (r) {
          hit = true;
          cap.translate(r.normal.multiplyScalar(r.depth));
        }
      }
      // the soil: craters, and the earth behind the basement walls
      for (let i = 0; i < 3; i++) {
        const c = i === 0 ? cap.start : i === 1 ? cap.getCenter(_c1) : cap.end;
        const d = terrain.soilDepth(c, cap.radius, _n1);
        if (d > 0) {
          hit = true;
          cap.translate(_n1.multiplyScalar(d));
        }
      }
      if (!hit) return false;
      const v = cap.getCenter(_c1).sub(capsule.getCenter(_c2));
      const depth = v.length();
      return { normal: v.normalize(), depth };
    },
    /** Same result as Octree.sphereIntersect, without the wall triangles inside holes; with the soil. */
    sphereIntersect(sphere) {
      const oct = active();
      const cut = cutting(), dig = terrain.count > 0;
      if (!cut && !dig) return oct.sphereIntersect(sphere);
      _sphere.copy(sphere);
      _tris.length = 0;
      oct.getSphereTriangles(sphere, _tris);
      let hit = false;
      for (const t of _tris) {
        if (cut && holed(t, sphere.radius, _sphere.center)) continue;
        if (dig && groundGone(t, _sphere.center.x, _sphere.center.z)) continue;
        const r = oct.triangleSphereIntersect(_sphere, t);
        if (r) {
          hit = true;
          _sphere.center.add(r.normal.multiplyScalar(r.depth));
        }
      }
      const d = terrain.soilDepth(_sphere.center, _sphere.radius, _n1);
      if (d > 0) {
        hit = true;
        _sphere.center.addScaledVector(_n1, d);
      }
      if (!hit) return false;
      const v = _sphere.center.clone().sub(sphere.center);
      const depth = v.length();
      return { normal: v.normalize(), depth };
    },
    /**
     * Distance to the first triangle on the ray, not more than `max`; both sides count (window glass has one side).
     * `normal` (optional) receives the normal of that triangle, turned against the ray; `hit` (optional) gets the
     * triangle in `hit.tri` (null when nothing is in reach; `{ surface: 'grass' }` for the soil).
     */
    rayDistance(ray, max, normal, hit) {
      _tris.length = 0;
      active().getRayTriangles(ray, _tris);
      let best = max * max, bestTri = null;
      const cut = cutting(), dig = terrain.count > 0;
      for (const t of _tris) {
        if (!ray.intersectTriangle(t.a, t.b, t.c, false, _hit)) continue;
        const d = _hit.distanceToSquared(ray.origin);
        if (d >= best) continue;
        if (cut && (brokenOff(t) || field.sdf(_hit.x, _hit.y, _hit.z) < cutDepth(t))) continue;
        if (dig && groundGone(t, _hit.x, _hit.z)) continue;
        best = d;
        bestTri = t;
      }
      let dist = Math.sqrt(best);
      if (cut || dig) {
        const s = terrain.raycast(ray, dist, _n1);
        if (s < dist) {
          dist = s;
          bestTri = SOIL;
          normal?.copy(_n1);
        }
      }
      if (normal && bestTri && bestTri !== SOIL) {
        normal.copy(triNormal(bestTri));
        if (normal.dot(ray.direction) > 0) normal.negate();
      }
      if (hit) hit.tri = bestTri;
      return dist;
    },
    sdf: (x, y, z) => field.sdf(x, y, z),
    /**
     * Rigid-body physics (physics.js): the solid parts of triangle `t` inside the cell `box` as [a, b, c] triples.
     * A big triangle is split to pieces near the cell (so that a new hole rebuilds only the cells near it); near a
     * hole the pieces go down to 0.2 m, and the pieces in the cut go away.
     */
    staticParts(t, box, out) {
      const depth = cutDepth(t);
      const cut = cutting() && !Number.isNaN(depth) && nearCut(t);
      if (cut && brokenOff(t)) return;
      if (terrain.count && lowSite(t) && terrain.near(box.min.x - 0.5, box.min.z - 0.5, box.max.x + 0.5, box.max.z + 0.5)) {
        splitGround(t.a, t.b, t.c, box, out, 0);
        return;
      }
      splitSolid(t.a, t.b, t.c, cut ? depth : NaN, box, out, 0, cut ? t.k16holes : NO_HOLES);
    },
    /** Rigid-body physics: the soil faces (changed ground, earth behind the basement walls) inside the cell `box`. */
    soilParts: (box, out) => terrain.staticParts(box, out),
  };
  const NO_HOLES = [];
  const _sb = new THREE.Box3(), _sc = new THREE.Box3();

  // A low site face near changed ground: the pieces in the cell, without the pieces over the changed ground.
  function splitGround(a, b, c, box, out, level) {
    if (!box.intersectsTriangle(_st.set(a, b, c))) return;
    _sb.setFromPoints([a, b, c]);
    const local = _sc.copy(box).expandByScalar(0.5).containsBox(_sb);
    if (local && !terrain.near(_sb.min.x - 0.3, _sb.min.z - 0.3, _sb.max.x + 0.3, _sb.max.z + 0.3)) { out.push([a, b, c]); return; }
    const reach = Math.max(a.distanceTo(b), b.distanceTo(c), c.distanceTo(a));
    if (local && (reach < 0.3 || level > 18)) {
      if (!terrain.dugAt((a.x + b.x + c.x) / 3, (a.z + b.z + c.z) / 3)) out.push([a, b, c]);
      return;
    }
    const ab = a.clone().lerp(b, 0.5), bc = b.clone().lerp(c, 0.5), ca = c.clone().lerp(a, 0.5);
    splitGround(a, ab, ca, box, out, level + 1);
    splitGround(ab, b, bc, box, out, level + 1);
    splitGround(ca, bc, c, box, out, level + 1);
    splitGround(ab, bc, ca, box, out, level + 1);
  }

  // a triangle that a hole may cut (a big slab triangle reaches far out of a physics cell): `t.k16holes` = those holes
  const _tb = new THREE.Box3();
  function nearCut(t) {
    const key = field.gen;
    if (t.k16nearKey !== key) {
      _tb.setFromPoints([t.a, t.b, t.c]);
      t.k16nearKey = key;
      t.k16holes = holes.filter(([x, y, z, r]) => _tb.distanceToPoint(_q.set(x, y, z)) < r);
    }
    return t.k16holes.length > 0 || field.boxes > 0;
  }
  // distance to the union of `list` holes (exact spheres, as the field before its clamp to 1 m)
  function holeDist(list, x, y, z) {
    let d = Infinity;
    for (const [hx, hy, hz, r] of list) d = Math.min(d, Math.hypot(x - hx, y - hy, z - hz) - r);
    return d;
  }
  const _st = new THREE.Triangle();
  function splitSolid(a, b, c, depth, box, out, level, list) {
    if (!box.intersectsTriangle(_st.set(a, b, c))) return;
    const mx = (a.x + b.x + c.x) / 3, my = (a.y + b.y + c.y) / 3, mz = (a.z + b.z + c.z) / 3;
    // the farthest corner from the centroid bounds the change of the distance over the piece
    const reach = Math.sqrt(Math.max(_q.set(mx, my, mz).distanceToSquared(a), _q.distanceToSquared(b), _q.distanceToSquared(c)));
    const s = holeDist(list, mx, my, mz);
    const local = _sc.copy(box).expandByScalar(1).containsBox(_sb.setFromPoints([a, b, c]));
    if (local && !(s - reach <= depth)) { out.push([a, b, c]); return; }   // near the cell and outside the cut
    if (s + reach < depth) return;                                         // all of it in the cut
    if (reach < 0.2 || level > 14) {
      if (s >= depth) out.push([a, b, c]);
      return;
    }
    const ab = a.clone().lerp(b, 0.5), bc = b.clone().lerp(c, 0.5), ca = c.clone().lerp(a, 0.5);
    splitSolid(a, ab, ca, depth, box, out, level + 1, list);
    splitSolid(ab, b, bc, depth, box, out, level + 1, list);
    splitSolid(ca, bc, c, depth, box, out, level + 1, list);
    splitSolid(ab, bc, ca, depth, box, out, level + 1, list);
  }

  // ---------------------------------------------------------------- materials found in the building
  const mats = {};
  root.traverse((o) => {
    if (!o.isMesh) return;
    for (const m of Array.isArray(o.material) ? o.material : [o.material]) mats[m.name] = m;
  });
  const fallback = new THREE.MeshStandardMaterial({ color: 0x8a8580, roughness: 0.95 });
  light.patch(fallback);
  const brickMat = mats.k16_brick ?? fallback;
  const concreteMat = mats.k16_concrete ?? mats.k16_plaster ?? fallback;

  // ---------------------------------------------------------------- craters and soil (terrain.js)
  const terrain = createTerrain({ scene, light, blocked: meta.k18?.boxes ?? [], ground: meta.ground });
  uniforms.k16tMap.value = terrain.texture;
  uniforms.k16tTop.value = terrain.top + LOW_UP;
  // the Poly Haven props on the ground (manholes, plants): a crater under them blows them away
  const props = [];
  root.traverse((o) => {
    if (!/^prop_/.test(o.name)) return;
    const b = new THREE.Box3().setFromObject(o);
    if (!b.isEmpty()) props.push({ o, x: (b.min.x + b.max.x) / 2, z: (b.min.z + b.max.z) / 2 });
  });
  function hideProps() {
    for (const p of props) p.o.visible = !terrain.dugAt(p.x, p.z);
  }

  // ---------------------------------------------------------------- walls from the floor plans
  const walls = [];
  for (const [lvl, L] of Object.entries(meta.levels)) {
    const li = LEVELS.indexOf(lvl);
    if (li < 0) continue;
    const yb = L.z, yt = lvl === 'B1' ? -0.22 : lvl === 'AT' ? 15.2 : L.z + 2.58;
    for (const [x0, z0, x1, z1, t] of L.walls) {
      const len = Math.hypot(x1 - x0, z1 - z0);
      if (len < 0.02) continue;
      const ux = (x1 - x0) / len, uz = (z1 - z0) / len;
      const sec = Math.min(3, Math.max(0, Math.floor((x0 + x1) / 2 / 16)));
      walls.push({ x0, z0, ux, uz, nx: -uz, nz: ux, len, t, yb, yt, cell: sec * LEVELS.length + li, brick: t >= 0.14 });
    }
  }

  // ---------------------------------------------------------------- liners: the broken wall thickness
  class Growable {
    constructor(material, cap) {
      this.material = material;
      this.count = 0;
      this.alloc(cap);
    }
    alloc(cap) {
      const old = this.geo;
      this.cap = cap;
      this.geo = new THREE.BufferGeometry();
      for (const [name, size] of [['position', 3], ['normal', 3], ['uv', 2], ['k16cell', 1]]) {
        const a = new THREE.BufferAttribute(new Float32Array(cap * size), size);
        a.setUsage(THREE.DynamicDrawUsage);
        if (old) a.array.set(old.attributes[name].array.subarray(0, this.count * size));
        this.geo.setAttribute(name, a);
      }
      this.geo.boundingSphere = new THREE.Sphere(new THREE.Vector3(32, 6, 5), 60);
      this.geo.setDrawRange(0, this.count);
      if (this.mesh) {
        this.mesh.geometry = this.geo;
        old.dispose();
      } else {
        this.mesh = new THREE.Mesh(this.geo, this.material);
        this.mesh.frustumCulled = false;
        this.mesh.receiveShadow = true;
      }
    }
    push(p, n, uv, cell) {
      if (this.count + 1 > this.cap) this.alloc(this.cap * 2);
      const i = this.count++;
      const a = this.geo.attributes;
      a.position.array.set(p, i * 3);
      a.normal.array.set(n, i * 3);
      a.uv.array[i * 2] = uv[0];
      a.uv.array[i * 2 + 1] = uv[1];
      a.k16cell.array[i] = cell;
    }
    commit() {
      this.geo.setDrawRange(0, this.count);
      for (const a of Object.values(this.geo.attributes)) a.needsUpdate = true;
    }
    clear() {
      this.count = 0;
      this.commit();
    }
  }
  const linerMat = (src, shade, slab = false) => {
    const m = src.clone();
    m.name = `${src.name}_${slab ? 'slab_' : ''}liner`;
    m.color = m.color.clone().multiplyScalar(shade);
    m.side = THREE.DoubleSide;
    m.onBeforeCompile = () => {};
    m.customProgramCacheKey = () => m.name;
    m.userData = {};
    patch(m, { liner: true, slab });
    light.patch(m);
    return m;
  };
  const liners = {
    brick: new Growable(linerMat(brickMat, 0.8), 20000),
    concrete: new Growable(linerMat(concreteMat, 0.55), 20000),
    slab: new Growable(linerMat(concreteMat, 0.55, true), 20000),
  };
  for (const l of Object.values(liners)) scene.add(l.mesh);

  const RING = 24;
  const _pa = [0, 0, 0], _n = [0, 0, 0];
  // one wall x one hole: rings through the thickness, from the face near the centre to the far face (tube),
  // or to the end of the sphere inside the wall (crater)
  function linerFor(w, cx, cy, cz, R) {
    const dx = cx - w.x0, dz = cz - w.z0;
    const cu = dx * w.ux + dz * w.uz, cw = dx * w.nx + dz * w.nz;
    const half = w.t / 2;
    if (Math.abs(cw) - half >= R - 0.05 || cu < -R || cu > w.len + R || cy < w.yb - R || cy > w.yt + R) return;
    const side = cw >= 0 ? 1 : -1;
    const wNear = side * half;               // the face on the side of the centre
    const wFar = -wNear;
    const through = Math.abs(wFar - cw) < R - 0.08;
    const depths = [];
    if (through) for (let s = 0; s <= 3; s++) depths.push(wNear + (wFar - wNear) * s / 3);
    else {
      const wEnd = cw - side * (R - 0.02);
      for (let s = 0; s <= 4; s++) depths.push(wNear + (wEnd - wNear) * Math.sin((s / 4) * Math.PI / 2));
    }
    const rings = depths.map((wd, s) => {
      const out = [];
      const last = !through && s === depths.length - 1;
      for (let k = 0; k < RING; k++) {
        const a = (k / RING) * Math.PI * 2, ca = Math.cos(a), sa = Math.sin(a);
        const dw = wd - cw;
        let r = Math.sqrt(Math.max(0, R * R - dw * dw));
        if (!last) {
          for (let it = 0; it < 3; it++) {
            const u = cu + r * ca, y = cy + r * sa;
            const x = w.x0 + w.ux * u + w.nx * wd, z = w.z0 + w.uz * u + w.nz * wd;
            const re = R - jag(x, y, z);
            r = Math.sqrt(Math.max(0, re * re - dw * dw));
          }
        } else r = 0;
        const u = Math.min(w.len - 0.005, Math.max(0.005, cu + r * ca));
        const y = Math.min(w.yt - 0.01, Math.max(w.yb + 0.01, cy + r * sa));
        out.push([w.x0 + w.ux * u + w.nx * wd, y, w.z0 + w.uz * u + w.nz * wd, a * R, wd]);
      }
      return out;
    });
    const target = w.brick ? liners.brick : liners.concrete;
    const axisX = w.x0 + w.ux * cu, axisZ = w.z0 + w.uz * cu;
    const tri = (A, B, C) => {
      // flat normal, turned to the hole axis
      const e1x = B[0] - A[0], e1y = B[1] - A[1], e1z = B[2] - A[2];
      const e2x = C[0] - A[0], e2y = C[1] - A[1], e2z = C[2] - A[2];
      let nx = e1y * e2z - e1z * e2y, ny = e1z * e2x - e1x * e2z, nz = e1x * e2y - e1y * e2x;
      const len = Math.hypot(nx, ny, nz);
      if (len < 1e-7) return;
      nx /= len; ny /= len; nz /= len;
      // the axis point at the same depth as A
      const ax = axisX + w.nx * (A[4]), az = axisZ + w.nz * (A[4]);
      if (nx * (ax - A[0]) + ny * (cy - A[1]) + nz * (az - A[2]) < 0) {
        [B, C] = [C, B];
        nx = -nx; ny = -ny; nz = -nz;
      }
      _n[0] = nx; _n[1] = ny; _n[2] = nz;
      for (const P of [A, B, C]) {
        _pa[0] = P[0]; _pa[1] = P[1]; _pa[2] = P[2];
        target.push(_pa, _n, [P[3] * 0.5, P[4] * 0.5 + P[1] * 0.5], w.cell);
      }
    };
    for (let s = 0; s + 1 < rings.length; s++) {
      const r0 = rings[s], r1 = rings[s + 1];
      for (let k = 0; k < RING; k++) {
        const k1 = (k + 1) % RING;
        tri(r0[k], r0[k1], r1[k1]);
        tri(r0[k], r1[k1], r1[k]);
      }
    }
  }

  // ---------------------------------------------------------------- slabs: floors, the attic floor, balconies
  const DEPTH = 9.8;
  const balconies = (meta.balconies ?? []).map((b, i) => {
    const front = b.wall < 5;
    return {
      i, ...b, front,
      // what breaks off: slab, lip, parapet, rails (build_balcony), up to the facade
      lo: [b.X0 - 0.03, b.Y - 0.32, front ? b.Z0 - 0.08 : b.wall + 0.004],
      hi: [b.X1 + 0.03, b.Y + 1.3, front ? b.wall - 0.004 : b.Z1 + 0.08],
      broken: false,
    };
  });
  const slabs = [];
  for (const lvl of LEVELS.slice(1)) {
    const y = meta.levels[lvl]?.z;
    if (y === undefined) continue;
    slabs.push({ x0: 0, x1: 64, z0: 0, z1: DEPTH, yt: y, yb: y - 0.22, stair: true });
  }
  for (const b of balconies) slabs.push({ x0: b.X0, x1: b.X1, z0: b.Z0, z1: b.Z1, yt: b.Y - 0.04, yb: b.Y - 0.14, stair: false, balcony: b });
  const cellAtXY = (x, y) => {
    const sec = Math.min(3, Math.max(0, Math.floor(x / 16)));
    const lvl = y < -0.3 ? 0 : Math.min(6, Math.floor((y + 0.3) / FH) + 1);
    return sec * LEVELS.length + lvl;
  };

  // one slab x one hole: rings through the thickness (tube) or a crater from the face near the centre
  function slabLinerFor(sl, cx, cy, cz, R) {
    const Re = R + SLAB_CUT;
    if (Re <= 0.1 || cx < sl.x0 - Re || cx > sl.x1 + Re || cz < sl.z0 - Re || cz > sl.z1 + Re) return;
    const dNear = cy > sl.yt ? cy - sl.yt : cy < sl.yb ? sl.yb - cy : 0;
    if (dNear >= Re - 0.05) return;
    const side = cy >= (sl.yt + sl.yb) / 2 ? 1 : -1;
    const near = side > 0 ? sl.yt : sl.yb, far = side > 0 ? sl.yb : sl.yt;
    const through = Math.abs(far - cy) < Re - 0.08;
    const depths = [];
    if (through) for (let s = 0; s <= 2; s++) depths.push(near + (far - near) * s / 2);
    else {
      const end = cy - side * (Re - 0.02);
      for (let s = 0; s <= 3; s++) depths.push(near + (end - near) * Math.sin((s / 3) * Math.PI / 2));
    }
    const rings = depths.map((y, s) => {
      const out = [];
      const last = !through && s === depths.length - 1;
      for (let k = 0; k < RING; k++) {
        const a = (k / RING) * Math.PI * 2, ca = Math.cos(a), sa = Math.sin(a);
        const dy = y - cy;
        let r = 0;
        if (!last) {
          r = Math.sqrt(Math.max(0, Re * Re - dy * dy));
          for (let it = 0; it < 3; it++) {
            const re = Re - jag(cx + r * ca, y, cz + r * sa);
            r = Math.sqrt(Math.max(0, re * re - dy * dy));
          }
        }
        const x = Math.min(sl.x1 - 0.005, Math.max(sl.x0 + 0.005, cx + r * ca));
        const z = Math.min(sl.z1 - 0.005, Math.max(sl.z0 + 0.005, cz + r * sa));
        out.push([x, y, z, a * Re, y, sl.stair && inStair(x, z)]);
      }
      return out;
    });
    const cell = cellAtXY(cx, (sl.yt + sl.yb) / 2);
    const tri = (A, B, C) => {
      if (A[5] || B[5] || C[5]) return;
      const e1x = B[0] - A[0], e1y = B[1] - A[1], e1z = B[2] - A[2];
      const e2x = C[0] - A[0], e2y = C[1] - A[1], e2z = C[2] - A[2];
      let nx = e1y * e2z - e1z * e2y, ny = e1z * e2x - e1x * e2z, nz = e1x * e2y - e1y * e2x;
      const len = Math.hypot(nx, ny, nz);
      if (len < 1e-7) return;
      nx /= len; ny /= len; nz /= len;
      if (nx * (cx - A[0]) + ny * (cy - A[1]) + nz * (cz - A[2]) < 0) {
        [B, C] = [C, B];
        nx = -nx; ny = -ny; nz = -nz;
      }
      _n[0] = nx; _n[1] = ny; _n[2] = nz;
      for (const P of [A, B, C]) {
        _pa[0] = P[0]; _pa[1] = P[1]; _pa[2] = P[2];
        liners.slab.push(_pa, _n, [P[3] * 0.5, P[4] * 0.5], cell);
      }
    };
    for (let s = 0; s + 1 < rings.length; s++) {
      const r0 = rings[s], r1 = rings[s + 1];
      for (let k = 0; k < RING; k++) {
        const k1 = (k + 1) % RING;
        tri(r0[k], r0[k1], r1[k1]);
        tri(r0[k], r1[k1], r1[k]);
      }
    }
  }

  // ---------------------------------------------------------------- rebar: rods out of the broken edges
  // A rod starts in the material at the jagged edge of a hole and sticks into the hole, bent by the blast and by
  // its own weight. It goes away when a later hole takes its base, or with its balcony.
  // A new rod is appended to the mesh; a rod that goes away becomes degenerate triangles until the mesh is compacted.
  const REBAR_R = 0.0065, REBAR_SIDES = 4;
  const rebarStep = (R) => (R > 2 ? 0.4 : 0.25);     // a C4 hole shows a coarser mesh: fewer rods, same look
  const rebarMat = new THREE.MeshStandardMaterial({ color: 0x4b3326, roughness: 0.62, metalness: 0.55 });
  rebarMat.name = 'k16_rebar';
  patch(rebarMat, { liner: true });
  light.patch(rebarMat);
  const rebar = new Growable(rebarMat, 30000);
  rebar.mesh.castShadow = false;
  scene.add(rebar.mesh);
  const rods = [];         // { pts: [[x, y, z], ...], base: [x, y, z], depth, cell, anchor, start, n }
  let rebarDirty = false;
  let rebarDead = 0;       // vertices of removed rods still in the mesh
  const _rd = new THREE.Vector3(), _rb = new THREE.Vector3(), _ra = new THREE.Vector3(), _rc = new THREE.Vector3();

  // `B` base on the edge, `d` direction into the hole, `bend` the push of the blast, `maxLen` the free room
  function addRod(r, B, d, bend, maxLen, depth, anchor = false) {
    const L = Math.min(maxLen, 0.1 + r() ** 1.4 * 0.55);
    if (L < 0.06) return;
    // from 5 cm inside the material: three segments, each bent more
    const n = 3, seg = (L + 0.05) / n;
    _rd.copy(d);
    _rb.copy(B).addScaledVector(d, -0.05);
    const pts = [_rb.toArray()];
    const k = 0.25 + r() * 0.6;
    for (let s = 0; s < n; s++) {
      if (s) _rd.addScaledVector(bend, k * (0.5 + s * 0.5)).add(_ra.set(r() - 0.5, r() - 0.5, r() - 0.5).multiplyScalar(0.3)).normalize();
      _rb.addScaledVector(_rd, seg);
      pts.push(_rb.toArray());
    }
    const rod = { pts, base: [B.x, B.y, B.z], depth, cell: NOCUT + cellAtXY(B.x, B.y), anchor, start: 0, n: 0 };
    rods.push(rod);
    emitRod(rod);
    rebarDirty = true;
  }

  // a rod whose base a later hole or a broken-off balcony took (the anchors of a balcony stay in the facade)
  function rodGone(rod) {
    const [x, y, z] = rod.base;
    return field.sdf(x, y, z) + jag(x, y, z) < rod.depth - 0.1 || (!rod.anchor && field.box(x, y, z) < 0.02);
  }

  // the free length along the rod line: the chord of the hole (the rod reaches at most 45% across it)
  const chord = (h) => Math.max(0, h) * 0.9;

  // walls of 14 cm and more: one mesh of bars in the middle plane, horizontal and vertical
  function wallRods(w, cx, cy, cz, R, r) {
    if (w.t < 0.14) return;
    const dx = cx - w.x0, dz = cz - w.z0;
    const cu = dx * w.ux + dz * w.uz, cw = dx * w.nx + dz * w.nz;
    if (Math.abs(cw) >= R - 0.1 || cu < -R || cu > w.len + R || cy < w.yb - R || cy > w.yt + R) return;
    const rc = Math.sqrt(R * R - cw * cw);
    const away = Math.abs(cw) < 0.02 ? (r() < 0.5 ? 1 : -1) : -Math.sign(cw);
    _rc.set(w.nx * away, -0.7, w.nz * away);
    const at = (u, y) => _ra.set(w.x0 + w.ux * u, y, w.z0 + w.uz * u);
    // edge distance from the centre along a line, with the jagged edge of the shaders
    const edge = (u0, y0, du, dy, h) => {
      let t = h;
      for (let it = 0; it < 3; it++) {
        const p = at(u0 + du * t, y0 + dy * t);
        const re = R - jag(p.x, p.y, p.z);
        const h2 = re * re - cw * cw - (du ? (y0 - cy) ** 2 : (u0 - cu) ** 2);
        t = Math.sqrt(Math.max(0, h2));
      }
      return t;
    };
    const st = rebarStep(R);
    const y0 = Math.ceil((Math.max(w.yb + 0.08, cy - rc)) / st) * st;
    for (let y = y0; y < Math.min(w.yt - 0.08, cy + rc); y += st) {
      for (const sg of [-1, 1]) {
        const h = edge(cu, y, sg, 0, Math.sqrt(Math.max(0, rc * rc - (y - cy) ** 2)));
        const u = cu + sg * h;
        if (u < 0.05 || u > w.len - 0.05 || h < 0.05) continue;
        addRod(r, at(u, y).clone(), _rd.set(-sg * w.ux, 0, -sg * w.uz).clone(), _rc, chord(h), 0);
      }
    }
    const u0 = Math.ceil(Math.max(0.05, cu - rc) / st) * st;
    for (let u = u0; u < Math.min(w.len - 0.05, cu + rc); u += st) {
      for (const sg of [-1, 1]) {
        const h = edge(u, cy, 0, sg, Math.sqrt(Math.max(0, rc * rc - (u - cu) ** 2)));
        const y = cy + sg * h;
        if (y < w.yb + 0.03 || y > w.yt - 0.03 || h < 0.05) continue;
        addRod(r, at(u, y).clone(), _rd.set(0, -sg, 0).clone(), _rc, chord(h), 0);
      }
    }
  }

  // slabs: one mesh of bars in the middle plane, along x and along z
  function slabRods(sl, cx, cy, cz, R, r) {
    const Re = R + SLAB_CUT;
    const ym = (sl.yt + sl.yb) / 2, dy = ym - cy;
    if (Re <= 0.1 || Math.abs(dy) >= Re - 0.05 || cx < sl.x0 - Re || cx > sl.x1 + Re || cz < sl.z0 - Re || cz > sl.z1 + Re) return;
    const rc = Math.sqrt(Re * Re - dy * dy);
    _rc.set(0, cy > ym ? -1.1 : 0.2, 0);
    const edge = (x0, z0, dx, dz, h) => {
      let t = h;
      for (let it = 0; it < 3; it++) {
        const re = Re - jag(x0 + dx * t, ym, z0 + dz * t);
        t = Math.sqrt(Math.max(0, re * re - dy * dy - (dx ? (z0 - cz) ** 2 : (x0 - cx) ** 2)));
      }
      return t;
    };
    const ok = (x, z) => x > sl.x0 + 0.04 && x < sl.x1 - 0.04 && z > sl.z0 + 0.04 && z < sl.z1 - 0.04 && !(sl.stair && inStair(x, z));
    const st = rebarStep(R);
    for (let z = Math.ceil(Math.max(sl.z0, cz - rc) / st) * st; z < Math.min(sl.z1, cz + rc); z += st) {
      for (const sg of [-1, 1]) {
        const h = edge(cx, z, sg, 0, Math.sqrt(Math.max(0, rc * rc - (z - cz) ** 2)));
        const x = cx + sg * h;
        if (h < 0.05 || !ok(x, z)) continue;
        addRod(r, new THREE.Vector3(x, ym, z), new THREE.Vector3(-sg, 0, 0), _rc, chord(h), SLAB_CUT);
      }
    }
    for (let x = Math.ceil(Math.max(sl.x0, cx - rc) / st) * st; x < Math.min(sl.x1, cx + rc); x += st) {
      for (const sg of [-1, 1]) {
        const h = edge(x, cz, 0, sg, Math.sqrt(Math.max(0, rc * rc - (x - cx) ** 2)));
        const z = cz + sg * h;
        if (h < 0.05 || !ok(x, z)) continue;
        addRod(r, new THREE.Vector3(x, ym, z), new THREE.Vector3(0, 0, -sg), _rc, chord(h), SLAB_CUT);
      }
    }
  }

  // one rod as a thin tube at the end of the rebar mesh
  const _rp = [0, 0, 0], _rn = [0, 0, 0], _ruv = [0, 0];
  const _rt = new THREE.Vector3(), _rx = new THREE.Vector3(), _ry = new THREE.Vector3(), _rup = new THREE.Vector3();
  const QUAD = [[0, 0], [1, 0], [1, 1], [0, 0], [1, 1], [0, 1]];
  function emitRod(rod) {
    rod.start = rebar.count;
    const P = rod.pts;
    for (let i = 0; i + 1 < P.length; i++) {
      _rt.fromArray(P[i + 1]).sub(_ra.fromArray(P[i])).normalize();
      _rup.set(0, 1, 0);
      if (Math.abs(_rt.y) > 0.9) _rup.set(1, 0, 0);
      _rx.crossVectors(_rt, _rup).normalize();
      _ry.crossVectors(_rt, _rx);
      for (let k = 0; k < REBAR_SIDES; k++) {
        for (const [dj, dk] of QUAD) {
          const Q = P[i + dj], ang = ((k + dk) / REBAR_SIDES) * Math.PI * 2, c = Math.cos(ang), s = Math.sin(ang);
          _rn[0] = _rx.x * c + _ry.x * s; _rn[1] = _rx.y * c + _ry.y * s; _rn[2] = _rx.z * c + _ry.z * s;
          _rp[0] = Q[0] + _rn[0] * REBAR_R; _rp[1] = Q[1] + _rn[1] * REBAR_R; _rp[2] = Q[2] + _rn[2] * REBAR_R;
          _ruv[0] = (k + dk) / REBAR_SIDES; _ruv[1] = (i + dj) * 0.1;
          rebar.push(_rp, _rn, _ruv, rod.cell);
        }
      }
    }
    rod.n = rebar.count - rod.start;
  }

  // the whole mesh again, without the rods that holes and balconies took
  function buildRebar() {
    let keep = 0;
    for (const rod of rods) if (!rodGone(rod)) rods[keep++] = rod;
    rods.length = keep;
    rebar.count = 0;
    rebarDead = 0;
    for (const rod of rods) emitRod(rod);
    rebar.commit();
    rebarDirty = false;
  }

  // removes the rods that holes and balconies took (their triangles collapse to a point); compacts when half is dead
  function pruneRods() {
    const pos = rebar.geo.attributes.position.array;
    let keep = 0;
    for (const rod of rods) {
      if (!rodGone(rod)) {
        rods[keep++] = rod;
        continue;
      }
      const a = rod.start * 3;
      for (let i = a + 3; i < a + rod.n * 3; i += 3) {
        pos[i] = pos[a]; pos[i + 1] = pos[a + 1]; pos[i + 2] = pos[a + 2];
      }
      rebarDead += rod.n;
    }
    rods.length = keep;
    if (rebarDead > rebar.count / 2) buildRebar();
    else {
      rebar.commit();
      rebarDirty = false;
    }
  }

  // ---------------------------------------------------------------- balconies that break off
  const partMats = (() => {
    const own = (src, fallbackColor) => {
      const m = (src ?? new THREE.MeshStandardMaterial({ color: fallbackColor, roughness: 0.8 })).clone();
      m.onBeforeCompile = () => {};
      m.customProgramCacheKey = () => `${m.name}_falling`;
      light.patch(m);
      return m;
    };
    return { concrete: own(concreteMat), screen: own(mats.k16_screen, 0x9a9a92), metal: own(mats.k16_metal_dark, 0x2c2c2c) };
  })();
  const rodMat = new THREE.MeshStandardMaterial({ color: 0x4b3326, roughness: 0.62, metalness: 0.55 });
  light.patch(rodMat);
  // A broken balcony tips about its hinge at the wall, then falls as one rigid body (Rapier). The first hard impact
  // (the ground, a balcony below, the pieces of another balcony) breaks it: the slab in 3-4 parts with bars at the
  // breaks, the support beam in 2, each screen cracked in 2, the front frame and the two side frames. The pieces
  // collide with the static world and with each other. A piece at rest (or older than PIECE_LIFE) leaves the physics
  // and stays as a mesh. A player who joins later sees the pieces lying in heaps (no simulation).
  const PIECE_GROUP = 0x00080009;          // physics.js: member 0x0008, collides with the static world and pieces
  const PIECE_LIFE = 9, MAX_BODIES = 160, IMPACT = 3.5;
  const falling = [];      // { b, g, phase: wait | tip | fly | done, t, angle, w, tipTo, r, body, prev, flown }
  const pieces = [];       // { obj, body (null: at rest), age }

  // The parts of a balcony as build_balcony makes them, in the frame of the hinge (slab bottom at the wall): x along
  // the facade, y up, z out of the facade. Boxes [x0, x1, y0, y1, z0, z1].
  function balconyParts(b) {
    const L = b.X1 - b.X0, D = Math.abs((b.front ? b.Z0 : b.Z1) - b.wall), x0 = -L / 2, x1 = L / 2;
    return {
      L, D, x0, x1,
      slab: [x0, x1, 0.16, 0.26, 0, D],
      support: [x0, x1, 0, 0.16, 0, D * 0.2],
      screens: [[x0 + 0.03, -0.025, 0.34, 1.2, D, D + 0.02], [0.025, x1 - 0.03, 0.34, 1.2, D, D + 0.02]],
      sides: [x0, x1].map((xs) => [[xs - 0.015, xs + 0.015, 0.34, 1.2, 0, D], [xs - 0.025, xs + 0.025, 1.265, 1.315, 0, D]]),
      front: [...[x0, 0, x1].map((xp) => [xp - 0.025, xp + 0.025, 0.26, 1.29, D - 0.025, D + 0.025]), [x0, x1, 1.265, 1.315, D - 0.025, D + 0.025]],
    };
  }
  const boxGeo = ([x0, x1, y0, y1, z0, z1], c = _zero3) => new THREE.BoxGeometry(x1 - x0, y1 - y0, z1 - z0)
    .translate((x0 + x1) / 2 - c.x, (y0 + y1) / 2 - c.y, (z0 + z1) / 2 - c.z);
  const _zero3 = new THREE.Vector3();
  const boxCentre = (bx) => new THREE.Vector3((bx[0] + bx[1]) / 2, (bx[2] + bx[3]) / 2, (bx[4] + bx[5]) / 2);
  const merged = (geos) => {
    const g = mergeGeometries(geos.map((x) => x.index ? x.toNonIndexed() : x));
    geos.forEach((x) => x.dispose());
    return g;
  };

  // the intact balcony: a group at the hinge; the front balconies turn half round (local z out of the facade)
  function balconyMesh(b) {
    const P = balconyParts(b);
    const g = new THREE.Group();
    const M = partMats;
    for (const [geos, mat] of [[[P.slab, P.support], M.concrete], [P.screens, M.screen], [[...P.sides.flat(), ...P.front], M.metal]]) {
      const m = new THREE.Mesh(merged(geos.map((bx) => boxGeo(bx))), mat);
      m.castShadow = m.receiveShadow = true;
      g.add(m);
    }
    g.position.set((b.X0 + b.X1) / 2, b.Y - 0.3, b.wall);
    g.quaternion.setFromAxisAngle(_Y, b.front ? Math.PI : 0);
    g.userData.base = g.quaternion.clone();
    scene.add(g);
    return g;
  }
  const _Y = new THREE.Vector3(0, 1, 0), _X = new THREE.Vector3(1, 0, 0), _Z = new THREE.Vector3(0, 0, 1);

  // A convex prism: polygon `poly` ([u, v] pairs, counter-clockwise) in the plane of the axes `a`, `b` (0 = x,
  // 1 = y, 2 = z), from `t0` to `t1` along the third axis. Flat normals, UVs in metres x 0.6.
  function prism(poly, a, b, t0, t1, c) {
    const n = 3 - a - b, pos = [], nrm = [], uv = [];
    const P = (u, v, t) => { const p = [0, 0, 0]; p[a] = u; p[b] = v; p[n] = t; return [p[0] - c.x, p[1] - c.y, p[2] - c.z]; };
    // the right-handed side of the polygon plane
    const sign = ((a + 1) % 3 === b) ? 1 : -1;
    const tri = (p, q, r, nn, uvs) => { pos.push(...p, ...q, ...r); for (let i = 0; i < 3; i++) nrm.push(...nn); uv.push(...uvs); };
    const capN = (s) => { const v = [0, 0, 0]; v[n] = s; return v; };
    for (let i = 1; i < poly.length - 1; i++) {
      const [p0, p1, p2] = [poly[0], poly[i], poly[i + 1]];
      const uvs = [p0, p1, p2].flatMap(([u, v]) => [u * 0.6, v * 0.6]);
      // top (t1) faces +n when the polygon turns counter-clockwise in a right-handed (a, b)
      if (sign > 0) {
        tri(P(...p0, t1), P(...p1, t1), P(...p2, t1), capN(1), uvs);
        tri(P(...p0, t0), P(...p2, t0), P(...p1, t0), capN(-1), [uvs[0], uvs[1], uvs[4], uvs[5], uvs[2], uvs[3]]);
      } else {
        tri(P(...p0, t1), P(...p2, t1), P(...p1, t1), capN(1), [uvs[0], uvs[1], uvs[4], uvs[5], uvs[2], uvs[3]]);
        tri(P(...p0, t0), P(...p1, t0), P(...p2, t0), capN(-1), uvs);
      }
    }
    for (let i = 0; i < poly.length; i++) {
      const [u0, v0] = poly[i], [u1, v1] = poly[(i + 1) % poly.length];
      // outward normal of the edge in the (a, b) plane
      let eu = v1 - v0, ev = -(u1 - u0);
      const l = Math.hypot(eu, ev) || 1;
      eu /= l; ev /= l;
      const nn = [0, 0, 0]; nn[a] = eu; nn[b] = ev;
      const len = Math.hypot(u1 - u0, v1 - v0) * 0.6, h0 = t0 * 0.6, h1 = t1 * 0.6;
      const q0 = P(u0, v0, t0), q1 = P(u1, v1, t0), q2 = P(u1, v1, t1), q3 = P(u0, v0, t1);
      if (sign > 0) {
        tri(q0, q1, q2, nn, [0, h0, len, h0, len, h1]);
        tri(q0, q2, q3, nn, [0, h0, len, h1, 0, h1]);
      } else {
        tri(q0, q2, q1, nn, [0, h0, len, h1, len, h0]);
        tri(q0, q3, q2, nn, [0, h0, 0, h1, len, h1]);
      }
    }
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
    g.setAttribute('normal', new THREE.Float32BufferAttribute(nrm, 3));
    g.setAttribute('uv', new THREE.Float32BufferAttribute(uv, 2));
    return g;
  }
  const centroid2 = (poly) => poly.reduce((s, [u, v]) => [s[0] + u / poly.length, s[1] + v / poly.length], [0, 0]);
  const hullOf = (geo) => new Float32Array(geo.attributes.position.array);

  // The pieces of a broken balcony, in the hinge frame: { geo (around c), c, mat, hull | boxes, density, size, rods }
  function shatterParts(b, r) {
    const P = balconyParts(b), out = [];
    const { D, x0, x1, L } = P;
    // the slab: cuts across it, slanting, at random places
    const n = L > 3 ? 4 : 3;
    const cuts = [];
    for (let i = 1; i < n; i++) {
      const x = x0 + L * i / n + (r() - 0.5) * L / n * 0.5;
      cuts.push([x + (r() - 0.5) * 0.35, x + (r() - 0.5) * 0.35]);      // at the wall (z = 0), at the edge (z = D)
    }
    const edges = [[x0, x0], ...cuts, [x1, x1]];
    for (let i = 0; i < n; i++) {
      const [a0, aD] = edges[i], [b0, bD] = edges[i + 1];
      // polygon in (z, x): counter-clockwise for the axes z -> x (y is the thickness)
      const poly = [[0, a0], [D, aD], [D, bD], [0, b0]];
      const [cz, cx] = centroid2(poly);
      const c = new THREE.Vector3(cx, 0.21, cz);
      const geo = prism(poly, 2, 0, 0.16, 0.26, c);
      // bars stick out of the breaks
      const rods = [];
      for (const [k, [e0, eD], dir] of [[i, edges[i], -1], [i + 1, edges[i + 1], 1]]) {
        if (k === 0 || k === n) continue;
        for (let j = 0; j < 3; j++) {
          const t = (j + 0.5 + (r() - 0.5) * 0.5) / 3;
          const len = 0.08 + r() * 0.22;
          const sx = e0 + (eD - e0) * t, sz = D * t;
          const bend = (r() - 0.3) * 0.8;
          const g = new THREE.BoxGeometry(len, 0.012, 0.012).translate(dir * len / 2, 0, 0)
            .rotateZ(-bend * dir).translate(sx - c.x, 0.21 - c.y, sz - c.z);
          rods.push(g);
        }
      }
      out.push({ geo, c, mat: partMats.concrete, hull: hullOf(geo), density: 2400, rods: rods.length ? merged(rods) : null, flat: 1 });
    }
    // the support beam in two
    const xs = x0 + L * (0.3 + r() * 0.4);
    for (const bx of [[x0, xs, 0, 0.16, 0, D * 0.2], [xs, x1, 0, 0.16, 0, D * 0.2]]) {
      const c = boxCentre(bx);
      out.push({ geo: boxGeo(bx, c), c, mat: partMats.concrete, boxes: [bx], density: 2400, flat: 1 });
    }
    // each screen cracks along a slanting line
    for (const [a, cc, y0, y1, z0, z1] of P.screens) {
      const xt = a + (cc - a) * (0.25 + r() * 0.5), xb = a + (cc - a) * (0.25 + r() * 0.5);
      for (const poly of [[[a, y0], [xb, y0], [xt, y1], [a, y1]], [[xb, y0], [cc, y0], [cc, y1], [xt, y1]]]) {
        const [cx, cy] = centroid2(poly);
        const c = new THREE.Vector3(cx, cy, (z0 + z1) / 2);
        const geo = prism(poly, 0, 1, z0, z1, c);
        out.push({ geo, c, mat: partMats.screen, hull: hullOf(geo), density: 1600, flat: 2 });
      }
    }
    // the frames: in front (posts and rail), at each side
    for (const boxes of [P.front, ...P.sides]) {
      const lo = [Infinity, Infinity, Infinity], hi = [-Infinity, -Infinity, -Infinity];
      for (const bx of boxes) for (let k = 0; k < 3; k++) { lo[k] = Math.min(lo[k], bx[2 * k]); hi[k] = Math.max(hi[k], bx[2 * k + 1]); }
      const c = new THREE.Vector3((lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, (lo[2] + hi[2]) / 2);
      out.push({ geo: merged(boxes.map((bx) => boxGeo(bx, c))), c, mat: partMats.metal, boxes, density: 600, flat: boxes === P.front ? 2 : 3 });
    }
    return out;
  }

  function pieceObject(s) {
    const m = new THREE.Mesh(s.geo, s.mat);
    m.castShadow = m.receiveShadow = true;
    if (s.rods) m.add(new THREE.Mesh(s.rods, rodMat));
    scene.add(m);
    return m;
  }

  // a dynamic body for a piece at the world pose (p, q), moving with v, w
  function pieceBody(s, p, q, v, w) {
    const R = physics.RAPIER;
    const body = physics.world.createRigidBody(R.RigidBodyDesc.dynamic().setTranslation(p.x, p.y, p.z)
      .setRotation({ x: q.x, y: q.y, z: q.z, w: q.w }).setLinvel(v.x, v.y, v.z).setAngvel({ x: w.x, y: w.y, z: w.z })
      .setLinearDamping(0.05).setAngularDamping(0.4).setCcdEnabled(true));
    const descs = [];
    if (s.hull) {
      const d = R.ColliderDesc.convexHull(s.hull);
      if (d) descs.push(d);
    }
    for (const bx of s.boxes ?? []) {
      descs.push(R.ColliderDesc.cuboid(Math.max(0.01, (bx[1] - bx[0]) / 2), Math.max(0.01, (bx[3] - bx[2]) / 2), Math.max(0.01, (bx[5] - bx[4]) / 2))
        .setTranslation((bx[0] + bx[1]) / 2 - s.c.x, (bx[2] + bx[3]) / 2 - s.c.y, (bx[4] + bx[5]) / 2 - s.c.z));
    }
    for (const d of descs) physics.world.createCollider(d.setDensity(s.density).setFriction(0.8).setRestitution(0.08).setCollisionGroups(PIECE_GROUP), body);
    return body;
  }

  function freeze(pc) {
    if (!pc.body) return;
    physics.world.removeRigidBody(pc.body);
    pc.body = null;
    renderer.shadowMap.needsUpdate = true;
  }

  // the share of the slab and of its support row at the wall that the holes took
  function balconyDamage(b) {
    let cut = 0, all = 0, sup = 0, supAll = 0;
    const y = b.Y - 0.09;
    for (let i = 0; i < 9; i++) {
      const x = b.X0 + 0.1 + (b.X1 - b.X0 - 0.2) * i / 8;
      for (let j = 0; j < 4; j++) {
        const z = b.Z0 + 0.08 + (b.Z1 - b.Z0 - 0.16) * j / 3;
        const gone = field.sdf(x, y, z) + jag(x, y, z) < SLAB_CUT;
        all++;
        if (gone) cut++;
        if ((b.front && j === 3) || (!b.front && j === 0)) {
          supAll++;
          if (gone) sup++;
        }
      }
    }
    return { slab: cut / all, support: sup / supAll };
  }

  // Breaks a balcony off: the house loses it, its mesh falls. `instant`: a player who joins later sees it lying.
  function breakBalcony(b, instant, delay = 0) {
    if (b.broken) return;
    b.broken = true;
    field.addBox(b.lo, b.hi);
    physics?.refresh(new THREE.Vector3((b.lo[0] + b.hi[0]) / 2, (b.lo[1] + b.hi[1]) / 2, (b.lo[2] + b.hi[2]) / 2), 3);
    const g = balconyMesh(b);
    const r = rng(1000 + b.i);
    // the slab bars stay in the facade, bent down
    const bend = new THREE.Vector3(0, -1.4, 0), d = new THREE.Vector3(0, 0, b.front ? -1 : 1);
    for (let x = b.X0 + 0.12; x < b.X1 - 0.08; x += 0.2) {
      addRod(r, new THREE.Vector3(x, b.Y - 0.09, b.wall), d, bend, 0.75, 0, true);
    }
    rebarDirty = true;
    const f = { b, g, phase: delay > 0 ? 'wait' : 'tip', t: -delay, angle: 0, w: 0, tipTo: 0.35 + r() * 0.5, r, body: null, prev: new THREE.Vector3(), flown: 0 };
    falling.push(f);
    if (instant || !physics) while (f.phase !== 'done') stepFall(f, 1 / 30, false);
  }

  // The pieces of a balcony that fell before (a later joiner): in a heap on the ground under it, no physics.
  const heap = new Map();     // 0.5 m ground cell -> top of the heap
  function restPieces(f) {
    const { b, r } = f;
    const out = b.front ? -1 : 1, xm = (b.X0 + b.X1) / 2;
    const base = f.g.userData.base;
    for (const s of shatterParts(b, r)) {
      const obj = pieceObject(s);
      // lying flat: the slab parts as they are, the screens and the front frame on their back, the side frames on
      // their side
      const q = new THREE.Quaternion().setFromAxisAngle(_Y, (r() - 0.5) * 0.9);
      if (s.flat === 2) q.multiply(_fq.setFromAxisAngle(_X, -Math.PI / 2));
      if (s.flat === 3) q.multiply(_fq.setFromAxisAngle(_Z, Math.PI / 2));
      q.premultiply(base);
      obj.quaternion.copy(q);
      const x = xm + (b.front ? -1 : 1) * s.c.x * (0.9 + r() * 0.3) + (r() - 0.5) * 0.5;
      const z = b.wall + out * (0.7 + r() * 2.2);
      obj.position.set(x, 0, z);
      obj.updateMatrixWorld();
      const box = new THREE.Box3().setFromObject(obj, true);
      _fray.origin.set(x, b.Y - 0.5, z);
      _fray.direction.set(0, -1, 0);
      const ground = b.Y - 0.5 - world.rayDistance(_fray, 40);
      const key = `${Math.round(x * 2)},${Math.round(z * 2)}`;
      const y0 = Math.max(ground, heap.get(key) ?? -Infinity);
      obj.position.y = y0 - box.min.y + 0.005;
      heap.set(key, y0 + (box.max.y - box.min.y));
      pieces.push({ obj, body: null, age: 0 });
    }
  }

  const _fq = new THREE.Quaternion(), _fc = new THREE.Vector3(), _fray = new THREE.Ray(), _fw = new THREE.Vector3();
  const _fp = new THREE.Vector3(), _fv = new THREE.Vector3();
  // the ground under a falling balcony; a balcony below it breaks off too (it falls a little later)
  function landingY(f, x, y, z, effects) {
    for (let guard = 0; guard < 8; guard++) {
      _fray.origin.set(x, y, z);
      _fray.direction.set(0, -1, 0);
      const d = world.rayDistance(_fray, 40);
      const py = y - d;
      const below = balconies.find((o) => !o.broken && x > o.lo[0] && x < o.hi[0] && z > o.lo[2] - 0.3 && z < o.hi[2] + 0.3 && py > o.lo[1] - 0.05 && py < o.hi[1]);
      if (!below) return d >= 40 ? terrain.baseY(x, z) : py;
      breakBalcony(below, !effects, Math.sqrt(Math.max(0, 2 * (y - py) / 9.81)));
    }
    return terrain.baseY(x, z);
  }

  function removeGroup(f) {
    scene.remove(f.g);
    f.g.traverse((o) => o.geometry?.dispose());
  }

  // The falling balcony hit something hard: dust, sound, and the pieces fly on from its pose and velocity.
  function shatter(f) {
    const body = f.body;
    const lv = body.linvel(), av = body.angvel(), com = body.worldCom?.() ?? body.translation();
    f.g.updateMatrixWorld();
    const q = f.g.quaternion;
    let n = 0;
    for (const s of shatterParts(f.b, f.r)) {
      const obj = pieceObject(s);
      _fp.copy(s.c).applyMatrix4(f.g.matrixWorld);
      obj.position.copy(_fp);
      obj.quaternion.copy(q);
      // velocity of that point of the body, a kick apart, a tumble
      _fc.set(_fp.x - com.x, _fp.y - com.y, _fp.z - com.z);
      _fv.set(av.x, av.y, av.z).cross(_fc).add(_fc.set(lv.x, lv.y, lv.z).multiplyScalar(0.55));
      _fv.x += (Math.random() - 0.5) * 2.4; _fv.z += (Math.random() - 0.5) * 2.4; _fv.y += 0.5 + Math.random() * 1.8;
      _fw.set(Math.random() - 0.5, Math.random() - 0.5, Math.random() - 0.5).multiplyScalar(5);
      pieces.push({ obj, body: pieceBody(s, _fp, q, _fv, _fw), age: 0 });
      n++;
    }
    physics.world.removeRigidBody(body);
    f.body = null;
    removeGroup(f);
    // too many bodies: the oldest pieces stop where they are
    let active = pieces.reduce((k, pc) => k + (pc.body ? 1 : 0), 0);
    for (const pc of pieces) {
      if (active <= MAX_BODIES) break;
      if (pc.body) { freeze(pc); active--; }
    }
    const p = _fp.set(com.x, com.y, com.z);
    for (let i = 0; i < 40; i++) {
      randDir(_w);
      _w.y = Math.abs(_w.y) * 0.5;
      smoke.add(_v.set(p.x + (Math.random() - 0.5) * 3, p.y + 0.2, p.z + (Math.random() - 0.5)), _w.multiplyScalar(1 + Math.random() * 2.5),
        3 + Math.random() * 4, 0.6, 2.4 + Math.random() * 1.5, DUST0, DUST1, 0.5, 1.2, 0.1);
      if (i % 2 === 0) spawnChunk(debrisSets[1], _v.set(p.x + (Math.random() - 0.5) * 2, p.y + 0.3, p.z + (Math.random() - 0.5)), _w.set((Math.random() - 0.5) * 4, 2 + Math.random() * 3, (Math.random() - 0.5) * 4), 0.04 + Math.random() ** 2 * 0.16);
    }
    addShake(p, 1.2);
    audio.play('collapse', p, 0.45);
    renderer.shadowMap.needsUpdate = true;
    return n;
  }

  function stepFall(f, dt, effects) {
    f.t += dt;
    if (f.phase === 'wait') {
      if (f.t >= 0) f.phase = 'tip';
      return;
    }
    if (f.phase === 'tip') {
      // the broken support turns about the hinge first: the free edge drops (about local x)
      f.w += 7 * dt;
      f.angle += f.w * dt;
      f.g.quaternion.copy(f.g.userData.base).multiply(_fq.setFromAxisAngle(_X, f.angle));
      if (f.angle < f.tipTo) return;
      // the release. A balcony under it breaks too (it falls a little later): the same on every client.
      const p = f.g.position, out = f.b.front ? -1 : 1;
      landingY(f, p.x, p.y - 0.05, p.z + out * 0.4, effects);
      if (!effects || !physics) {
        restPieces(f);
        removeGroup(f);
        f.phase = 'done';
        return;
      }
      // one rigid body from here: the velocity of the turn, a little spin of its own
      const P = balconyParts(f.b);
      const R = physics.RAPIER, q = f.g.quaternion;
      _fw.copy(_X).applyQuaternion(q).multiplyScalar(f.w);
      _fc.set(0, 0.2, P.D / 2).applyQuaternion(q);
      _fv.copy(_fw).cross(_fc);
      f.body = physics.world.createRigidBody(R.RigidBodyDesc.dynamic().setTranslation(p.x, p.y, p.z)
        .setRotation({ x: q.x, y: q.y, z: q.z, w: q.w }).setLinvel(_fv.x, _fv.y, _fv.z)
        .setAngvel({ x: _fw.x * 0.6 + (f.r() - 0.5) * 0.8, y: (f.r() - 0.5) * 0.8, z: _fw.z * 0.6 + (f.r() - 0.5) * 0.8 }).setCcdEnabled(true));
      for (const [bx, density] of [[P.slab, 2400], [P.support, 2400], [[P.x0, P.x1, 0.26, 1.315, P.D - 0.025, P.D + 0.025], 600],
        [[P.x0 - 0.025, P.x0 + 0.025, 0.34, 1.315, 0, P.D], 300], [[P.x1 - 0.025, P.x1 + 0.025, 0.34, 1.315, 0, P.D], 300]]) {
        physics.world.createCollider(R.ColliderDesc.cuboid((bx[1] - bx[0]) / 2, (bx[3] - bx[2]) / 2, (bx[5] - bx[4]) / 2)
          .setTranslation((bx[0] + bx[1]) / 2, (bx[2] + bx[3]) / 2, (bx[4] + bx[5]) / 2)
          .setDensity(density).setFriction(0.7).setRestitution(0.05).setCollisionGroups(PIECE_GROUP), f.body);
      }
      f.prev.copy(_fv);
      f.phase = 'fly';
      return;
    }
    if (f.phase === 'fly') {
      const body = f.body;
      const t = body.translation(), q = body.rotation(), v = body.linvel();
      f.g.position.set(t.x, t.y, t.z);
      f.g.quaternion.set(q.x, q.y, q.z, q.w);
      physics.ensureStatic(f.g.position, 4);
      f.flown += dt;
      // a hard impact: the velocity changed by more than IMPACT within the frame
      const dv = Math.hypot(v.x - f.prev.x, v.y - f.prev.y - -9.81 * dt, v.z - f.prev.z);
      f.prev.set(v.x, v.y, v.z);
      if ((dv > IMPACT && f.flown > 0.08) || f.flown > 6 || t.y < -30) {
        shatter(f);
        f.phase = 'done';
      }
    }
  }

  function checkBalconies(instant) {
    for (const b of balconies) {
      if (b.broken) continue;
      const dmg = balconyDamage(b);
      if (dmg.slab >= 0.35 || dmg.support >= 0.5) breakBalcony(b, instant);
    }
  }

  function clearBalconies() {
    for (const f of falling) {
      if (f.body) physics.world.removeRigidBody(f.body);
      if (f.phase !== 'done') removeGroup(f);
    }
    falling.length = 0;
    for (const pc of pieces) {
      if (pc.body) physics.world.removeRigidBody(pc.body);
      scene.remove(pc.obj);
      pc.obj.traverse((o) => o.geometry?.dispose());
    }
    pieces.length = 0;
    heap.clear();
    for (const b of balconies) b.broken = false;
  }

  // pieces in flight follow their bodies; at rest (or old) they leave the physics
  function movePieces(dt) {
    let moving = false;
    for (const pc of pieces) {
      if (!pc.body) continue;
      pc.age += dt;
      const t = pc.body.translation(), q = pc.body.rotation();
      pc.obj.position.set(t.x, t.y, t.z);
      pc.obj.quaternion.set(q.x, q.y, q.z, q.w);
      physics.ensureStatic(pc.obj.position, 2);
      if (pc.body.isSleeping() || pc.age > PIECE_LIFE || t.y < -30) freeze(pc);
      else moving = true;
    }
    if (moving) renderer.shadowMap.needsUpdate = true;
  }

  // wall and slab liners, rods and balconies of one hole (`commit`: upload; `instant`: a past hole, no effects)
  function addLiners(cx, cy, cz, R, commit = true, instant = false) {
    for (const w of walls) linerFor(w, cx, cy, cz, R);
    for (const sl of slabs) if (!sl.balcony?.broken) slabLinerFor(sl, cx, cy, cz, R);
    const r = rng(Math.round(cx * 131 + cy * 17 + cz * 7 + R * 1000));
    for (const w of walls) wallRods(w, cx, cy, cz, R, r);
    for (const sl of slabs) if (!sl.balcony?.broken) slabRods(sl, cx, cy, cz, R, r);
    if (!commit) return;
    checkBalconies(instant);
    for (const l of Object.values(liners)) l.commit();
    pruneRods();
  }

  // ---------------------------------------------------------------- debris: rigid chunks with simple physics
  const rockGeo = (() => {
    const g = new THREE.IcosahedronGeometry(1, 0).toNonIndexed();
    const p = g.attributes.position;
    const r = rng(7);
    const moved = new Map();
    for (let i = 0; i < p.count; i++) {
      const key = `${p.getX(i).toFixed(3)},${p.getY(i).toFixed(3)},${p.getZ(i).toFixed(3)}`;
      if (!moved.has(key)) moved.set(key, [0.65 + r() * 0.5, 0.55 + r() * 0.45, 0.65 + r() * 0.5]);
      const [a, b, c] = moved.get(key);
      p.setXYZ(i, p.getX(i) * a, p.getY(i) * b, p.getZ(i) * c);
    }
    g.computeVertexNormals();
    return g;
  })();
  const DEBRIS_CAP = 1600;
  const soilChunkMat = new THREE.MeshStandardMaterial({ name: 'k16_soil_clod', color: 0x3a2a1d, roughness: 0.95 });
  const debrisSets = [brickMat, concreteMat, soilChunkMat].map((src) => {
    const m = src.clone();
    m.onBeforeCompile = () => {};
    m.customProgramCacheKey = () => `${src.name}_debris`;
    light.patch(m);
    const mesh = new THREE.InstancedMesh(rockGeo, m, DEBRIS_CAP);
    mesh.count = 0;
    mesh.frustumCulled = false;
    mesh.castShadow = false;
    mesh.receiveShadow = true;
    mesh.instanceMatrix.setUsage(THREE.DynamicDrawUsage);
    scene.add(mesh);
    return { mesh, next: 0, chunks: [] };
  });
  const _m = new THREE.Matrix4(), _qt = new THREE.Quaternion(), _s = new THREE.Vector3(), _e = new THREE.Euler();
  const _dsph = new THREE.Sphere();

  function spawnChunk(set, p, v, size, awake = true) {
    const i = set.next;
    set.next = (set.next + 1) % DEBRIS_CAP;
    const c = set.chunks[i] ?? (set.chunks[i] = { p: new THREE.Vector3(), v: new THREE.Vector3(), q: new THREE.Quaternion(), w: new THREE.Vector3() });
    c.p.copy(p);
    c.v.copy(v);
    c.q.setFromEuler(_e.set(Math.random() * 6, Math.random() * 6, Math.random() * 6));
    c.w.set(Math.random() - 0.5, Math.random() - 0.5, Math.random() - 0.5).multiplyScalar(14);
    c.size = size;
    c.awake = awake;
    c.age = 0;
    set.mesh.count = Math.max(set.mesh.count, i + 1);
    set.dirty = true;
  }

  function moveDebris(dt) {
    for (const set of debrisSets) {
      for (let i = 0; i < set.mesh.count; i++) {
        const c = set.chunks[i];
        if (c.awake) {
          c.age += dt;
          c.v.y -= 9.81 * dt;
          c.p.addScaledVector(c.v, dt);
          _qt.setFromAxisAngle(_s.copy(c.w).normalize(), c.w.length() * dt);
          c.q.premultiply(_qt);
          _dsph.set(c.p, c.size * 0.8);
          // during a collapse the standing house is not there any more for the chunks: only the heap is
          const r = sim ? rubbleOctree.sphereIntersect(_dsph) : world.sphereIntersect(_dsph);
          if (r) {
            c.p.addScaledVector(r.normal, r.depth);
            const vn = c.v.dot(r.normal);
            if (vn < 0) c.v.addScaledVector(r.normal, -1.35 * vn);
            c.v.multiplyScalar(r.normal.y > 0.5 ? 0.62 : 0.85);
            c.w.multiplyScalar(0.7);
            if (r.normal.y > 0.5 && c.v.lengthSq() < 0.25) c.awake = false;
          }
          if (c.p.y < -30 || c.age > 12) c.awake = false;
          set.dirty = true;
        }
        if (set.dirty) set.mesh.setMatrixAt(i, _m.compose(c.p, c.q, _s.setScalar(c.size)));
      }
      if (set.dirty) {
        set.mesh.instanceMatrix.needsUpdate = true;
        set.dirty = false;
      }
    }
  }

  function clearDebris() {
    for (const set of debrisSets) {
      set.mesh.count = 0;
      set.next = 0;
    }
  }

  // ---------------------------------------------------------------- particles: fire, smoke, dust (billboards)
  class Particles {
    constructor(cap, additive) {
      this.cap = cap;
      this.n = 0;
      this.list = [];
      const geo = new THREE.InstancedBufferGeometry();
      geo.setAttribute('position', new THREE.BufferAttribute(new Float32Array([-0.5, -0.5, 0, 0.5, -0.5, 0, 0.5, 0.5, 0, -0.5, 0.5, 0]), 3));
      geo.setIndex([0, 1, 2, 0, 2, 3]);
      this.off = new THREE.InstancedBufferAttribute(new Float32Array(cap * 4), 4).setUsage(THREE.DynamicDrawUsage);
      this.col = new THREE.InstancedBufferAttribute(new Float32Array(cap * 4), 4).setUsage(THREE.DynamicDrawUsage);
      geo.setAttribute('aOff', this.off);
      geo.setAttribute('aCol', this.col);
      geo.instanceCount = 0;
      this.mat = new THREE.ShaderMaterial({
        transparent: true,
        depthWrite: false,
        blending: additive ? THREE.AdditiveBlending : THREE.NormalBlending,
        fog: true,
        // smoke and dust take the light of the day and of the lamps; fire shines by itself
        uniforms: { ...THREE.UniformsUtils.merge([THREE.UniformsLib.fog]), k16Amb: additive ? { value: new THREE.Color(1, 1, 1) } : ambient },
        vertexShader: /* glsl */ `
          attribute vec4 aOff;   // centre, size
          attribute vec4 aCol;   // colour, alpha
          varying vec4 vCol;
          varying vec2 vUv;
          #include <fog_pars_vertex>
          void main() {
            vec4 mvPosition = modelViewMatrix * vec4(aOff.xyz, 1.0);
            float a = aOff.x * 1.7 + aOff.z * 2.3;     // a fixed turn per particle
            vec2 c = mat2(cos(a), -sin(a), sin(a), cos(a)) * position.xy;
            mvPosition.xy += c * aOff.w;
            gl_Position = projectionMatrix * mvPosition;
            vCol = aCol;
            vUv = position.xy + 0.5;
            #include <fog_vertex>
          }`,
        fragmentShader: /* glsl */ `
          uniform vec3 k16Amb;
          varying vec4 vCol;
          varying vec2 vUv;
          #include <fog_pars_fragment>
          void main() {
            vec2 d = vUv - 0.5;
            float r = length(d) * 2.0;
            // lumpy edge: a cloud, not a disc
            float lump = 0.82 + 0.18 * sin(atan(d.y, d.x) * 5.0 + vCol.a * 7.0);
            float a = vCol.a * smoothstep(1.0, 0.25, r / lump);
            if (a < 0.004) discard;
            gl_FragColor = vec4(vCol.rgb * k16Amb, a);
            #include <fog_fragment>
          }`,
      });
      this.mesh = new THREE.Mesh(geo, this.mat);
      this.mesh.frustumCulled = false;
      this.mesh.renderOrder = 6;
      scene.add(this.mesh);
    }
    /** `c0`, `c1`: colour at birth and at death; `a0`: alpha at birth; sizes in metres. */
    add(p, v, life, s0, s1, c0, c1, a0, drag = 1.5, lift = 0, grow = 0.5) {
      const q = this.list.length < this.cap ? {} : this.list[this.n++ % this.cap];
      if (this.list.length < this.cap) this.list.push(q);
      q.p = p.clone();
      q.v = v.clone();
      q.t = 0;
      Object.assign(q, { life, s0, s1, c0, c1, a0, drag, lift, grow });
    }
    update(dt) {
      let n = 0;
      const off = this.off.array, col = this.col.array;
      for (const q of this.list) {
        if (q.t >= q.life) continue;
        q.t += dt;
        const k = Math.min(1, q.t / q.life);
        q.v.multiplyScalar(Math.exp(-q.drag * dt));
        q.v.y += q.lift * dt;
        q.p.addScaledVector(q.v, dt);
        off[n * 4] = q.p.x; off[n * 4 + 1] = q.p.y; off[n * 4 + 2] = q.p.z;
        off[n * 4 + 3] = q.s0 + (q.s1 - q.s0) * k ** q.grow;
        col[n * 4] = q.c0.r + (q.c1.r - q.c0.r) * k;
        col[n * 4 + 1] = q.c0.g + (q.c1.g - q.c0.g) * k;
        col[n * 4 + 2] = q.c0.b + (q.c1.b - q.c0.b) * k;
        col[n * 4 + 3] = q.a0 * (1 - k) * Math.min(1, q.t * 12);
        n++;
      }
      this.mesh.geometry.instanceCount = n;
      if (n) {
        this.off.needsUpdate = true;
        this.col.needsUpdate = true;
      }
    }
    clear() { this.list.length = 0; }
  }
  const fire = new Particles(500, true);
  const smoke = new Particles(3200, false);

  const C = (hex, k = 1) => new THREE.Color(hex).multiplyScalar(k);
  const FIRE0 = C(0xffc070, 9), FIRE1 = C(0xa02808, 1.2), SMOKE0 = C(0x4a4642), SMOKE1 = C(0x8d8984);
  const DUST0 = C(0xa49a8a), DUST1 = C(0xc9c2b6), FLASH = C(0xfff0d0, 30);
  const SOIL0 = C(0x3e3126), SOIL1 = C(0x8a7c68);
  const HEAT0 = C(0xfff4dc, 34), HEAT1 = C(0xffb050, 7);
  const SOOT0 = C(0x2e2b29), SOOT1 = C(0x74706b);
  const _v = new THREE.Vector3(), _w = new THREE.Vector3();
  const randDir = (out) => {
    const u = Math.random() * 2 - 1, a = Math.random() * Math.PI * 2, s = Math.sqrt(1 - u * u);
    return out.set(s * Math.cos(a), u, s * Math.sin(a));
  };

  let shake = 0;
  function addShake(p, power) {
    const d = camera.position.distanceTo(p);
    shake = Math.min(1, shake + power / (1 + d * d / (power * 60)));
  }

  // The blast of a shaped charge (PG-7V) that flew along `jet`: a short white flash, a flat ring of dark smoke round
  // the hit, a puff back along the flight and smoke behind the wall. No ball of fire: the charge is small, its force
  // goes into the jet (the jet and the sparks: `blast` in fx.js).
  const _jx = new THREE.Vector3(), _jy = new THREE.Vector3();
  function heat(p, jet) {
    _jx.set(0, 1, 0);
    if (Math.abs(jet.y) > 0.9) _jx.set(1, 0, 0);
    _jx.cross(jet).normalize();
    _jy.crossVectors(jet, _jx);
    fire.add(p, _v.set(0, 0, 0), 0.07, 0.8, 3.2, HEAT0, HEAT1, 1);
    fire.add(p, _v.copy(jet).multiplyScalar(-3), 0.16, 0.5, 1.6, HEAT1, FIRE1, 0.9, 4);
    for (let i = 0; i < 26; i++) {      // the ring: fast along the wall, soon still
      const a = (i + Math.random()) / 26 * Math.PI * 2;
      _w.copy(_jx).multiplyScalar(Math.cos(a)).addScaledVector(_jy, Math.sin(a)).multiplyScalar(6 + Math.random() * 7)
        .addScaledVector(jet, -1 - Math.random() * 2);
      smoke.add(_v.copy(p).addScaledVector(jet, -0.15), _w, 1.8 + Math.random() * 2.2, 0.35, 1.3 + Math.random() * 0.9, SOOT0, SOOT1, 0.6, 4.5, 0.25);
    }
    for (let i = 0; i < 9; i++) {       // the puff back
      randDir(_w).multiplyScalar(1.2).addScaledVector(jet, -(3 + Math.random() * 6));
      smoke.add(_v.copy(p).addScaledVector(jet, -0.2), _w, 2.2 + Math.random() * 2.5, 0.4, 1.6 + Math.random() * 1.2, SOOT0, SMOKE1, 0.55, 3, 0.4);
    }
    for (let i = 0; i < 8; i++) {       // behind the wall: the jet throws smoke and dust into the room
      randDir(_w).multiplyScalar(1.5).addScaledVector(jet, 4 + Math.random() * 8);
      smoke.add(_v.copy(p).addScaledVector(jet, 0.5), _w, 1.5 + Math.random() * 2, 0.3, 1 + Math.random() * 0.8, SMOKE0, DUST1, 0.45, 3.5, 0.2);
    }
  }

  /**
   * Fire, smoke, dust, debris and camera shake of one blast. `power` 1 = rocket, 3 = C4; `soil` > 0: a new crater;
   * `jet` = the flight direction of a rocket with a shaped charge (no ball of fire).
   */
  function explosion(p, power, hole, soil = 0, jet = null) {
    if (soil > 0) {
      // a fountain of earth: brown dust and clods
      for (let i = 0; i < 20 * power; i++) {
        randDir(_w);
        _w.y = Math.abs(_w.y) * 1.8 + 0.5;
        smoke.add(_v.copy(p).addScaledVector(_w, 0.2), _w.multiplyScalar((1.5 + Math.random() * 4.5) * Math.sqrt(power)), 2.5 + Math.random() * 3.5,
          0.5 * power, (1.6 + Math.random() * 1.8) * power, SOIL0, SOIL1, 0.62, 1.5, -0.5);
      }
      for (let i = 0; i < 36 * power; i++) {
        randDir(_w);
        _v.copy(p).addScaledVector(_w.setY(0), Math.random() * soil * 0.5);
        _v.y = Math.max(_v.y, p.y) + 0.1;
        _w.multiplyScalar(2 + Math.random() * 4).setY((4 + Math.random() * 8) * Math.sqrt(power));
        spawnChunk(debrisSets[2], _v, _w, 0.03 + Math.random() ** 2 * 0.14 * Math.sqrt(power));
      }
    }
    if (jet) heat(p, jet);
    else {
      fire.add(p, _v.set(0, 0, 0), 0.12, 1.5 * power, 5 * power, FLASH, FIRE0, 1);
      for (let i = 0; i < 14 * power; i++) {
        randDir(_w);
        fire.add(_v.copy(p).addScaledVector(_w, 0.2 * power), _w.multiplyScalar((3 + Math.random() * 6) * power), 0.25 + Math.random() * 0.45,
          0.4 * power, (1.4 + Math.random()) * power, FIRE0, FIRE1, 0.9, 3.5, 1.5);
      }
      for (let i = 0; i < 18 * power; i++) {
        randDir(_w);
        smoke.add(_v.copy(p).addScaledVector(_w, 0.3 * power), _w.multiplyScalar((1 + Math.random() * 3) * power), 3 + Math.random() * 4,
          0.8 * power, (2.5 + Math.random() * 2) * power, SMOKE0, SMOKE1, 0.55, 1.2, 0.35);
      }
    }
    if (hole > 0) {
      for (let i = 0; i < 16 * power; i++) {
        randDir(_w);
        smoke.add(_v.copy(p).addScaledVector(_w, hole * 0.6), _w.multiplyScalar(1 + Math.random() * 2.5), 4 + Math.random() * 5,
          0.6 * power, (2 + Math.random() * 2) * power, DUST0, DUST1, 0.45, 0.9, -0.08);
      }
      // chunks from the wall material inside the hole
      const count = Math.round(26 * power);
      for (let i = 0; i < count; i++) {
        randDir(_w);
        _v.copy(p).addScaledVector(_w, Math.random() * hole * 0.7);
        const sx = field.sdf(_v.x, _v.y, _v.z);   // inside the hole, near the old wall
        if (sx > 0) _v.copy(p);
        _w.multiplyScalar(4 + Math.random() * 9 * Math.sqrt(power));
        _w.y += 2 + Math.random() * 3;
        spawnChunk(debrisSets[Math.random() < 0.55 ? 0 : 1], _v, _w, 0.04 + Math.random() ** 2 * 0.22 * Math.sqrt(power));
      }
    }
    addShake(p, power);
  }

  // ---------------------------------------------------------------- holes
  function addHole(x, y, z, r) {
    if (y - r < GROUND) terrain.loadTextures();      // the soil behind a basement wall shows
    holes.push([x, y, z, r]);
    field.add(x, y, z, r);
    addLiners(x, y, z, r);
    physics?.refresh(new THREE.Vector3(x, y, z), r);
    renderer.shadowMap.needsUpdate = true;
  }

  // ---------------------------------------------------------------- collapse
  const FH = 2.8;
  const STOREYS = 6;                                   // F1..F5 and the attic with the roof
  const B0 = [0, FH, 2 * FH, 3 * FH, 4 * FH, 14.0];    // rest bottom of each storey
  const H = [FH, FH, FH, FH, FH, 1.61];
  const CRUSHED = [0.46, 0.44, 0.44, 0.42, 0.42, 0.4];
  const RUBBLE_TOP = CRUSHED.reduce((a, b) => a + b, 0);
  const SIM_DT = 1 / 120;
  let sim = null;            // { t, secs: [...] }
  let simDone = false;
  let rubble = null;         // heap mesh and scattered chunks

  function holesPerSection() {
    const per = Array.from({ length: 4 }, () => new Array(STOREYS).fill(0));
    for (const [x, y, , r] of holes) {
      const s = Math.min(3, Math.max(0, Math.floor(x / 16)));
      const j = Math.min(STOREYS - 1, Math.max(0, Math.floor(y / FH)));
      per[s][j] += r * r * r;
    }
    return per;
  }

  function startSim(seed) {
    const rand = rng(seed);
    const per = holesPerSection();
    const totals = per.map((a) => a.reduce((x, y) => x + y, 0));
    const first = totals.indexOf(Math.max(...totals));
    sim = {
      t: 0,
      secs: per.map((weights, s) => {
        const max = Math.max(...weights);
        return {
          start: Math.abs(s - first) * 0.3 + (s === first ? 0 : rand() * 0.2),
          k: max > 0 ? weights.indexOf(max) : 0,       // storey that fails first
          v: 0,
          h: [...H],
          crushed: new Array(STOREYS).fill(false),
          done: false,
          lean: new THREE.Vector3((rand() - 0.5) * 0.12, 0, (rand() - 0.5) * 0.06),
          drift: new THREE.Vector3((rand() - 0.5) * 1.2, 0, (rand() - 0.5) * 2.4),
          impacts: [],
        };
      }),
    };
    simDone = false;
  }

  // One section, one step: the failed storey `k` shrinks under the block above it; the block falls with it.
  function stepSection(s, t, dt) {
    if (s.done || t < s.start) return;
    s.v += 9.81 * 0.45 * dt;                 // gravity minus the resistance of the crushed walls
    s.h[s.k] -= s.v * dt;
    if (s.h[s.k] > CRUSHED[s.k]) return;
    s.h[s.k] = CRUSHED[s.k];
    s.crushed[s.k] = true;
    s.impacts.push({ k: s.k, v: s.v });
    s.v *= 0.35;                             // momentum lost in the impact
    // crush-down to the ground first, then crush-up from the lowest storey that still stands
    let next = -1;
    for (let j = s.k - 1; j >= 0; j--) if (!s.crushed[j]) { next = j; break; }
    if (next < 0) for (let j = 0; j < STOREYS; j++) if (!s.crushed[j]) { next = j; break; }
    if (next < 0) s.done = true;
    else s.k = next;
  }

  const CRUSH_TOTAL = H.reduce((a, b, j) => a + b - CRUSHED[j], 0);
  const progressOf = (s) => 1 - s.h.reduce((a, h, j) => a + h - CRUSHED[j], 0) / CRUSH_TOTAL;
  const _t1 = new THREE.Matrix4(), _t2 = new THREE.Matrix4(), _r = new THREE.Matrix4();
  function writeCells() {
    for (let si = 0; si < 4; si++) {
      const s = sim.secs[si];
      const progress = progressOf(s);
      let bottom = 0;
      for (let j = 0; j < STOREYS; j++) {
        const sy = s.h[j] / H[j];
        const up = (j + 1) / STOREYS;
        const m = cellMats[si * LEVELS.length + 1 + j];
        // squash about the rest bottom, move to the new bottom, then lean and drift with the section
        m.makeTranslation(0, -B0[j], 0)
          .premultiply(_t1.makeScale(1, sy, 1))
          .premultiply(_t1.makeTranslation(s.drift.x * progress * up, bottom, s.drift.z * progress * up));
        _r.makeRotationFromEuler(_e.set(s.lean.z * progress * up, 0, s.lean.x * progress * up));
        _t2.makeTranslation(16 * si + 8, 0, 4.9);
        m.premultiply(_t1.copy(_t2).invert()).premultiply(_r).premultiply(_t2);
        bottom += s.h[j];
      }
    }
    uploadCells();
    renderer.shadowMap.needsUpdate = true;
  }

  // dust and chunks where a storey hit the one below
  function impactEffects(si, imp) {
    const s = sim.secs[si];
    let y = 0;
    for (let j = 0; j < imp.k; j++) y += s.h[j];
    const power = Math.min(1.5, 0.4 + imp.v / 6);
    for (let i = 0; i < 70 * power; i++) {
      const edge = Math.random() * 4;
      const along = Math.random();
      const x = edge < 2 ? 16 * si + along * 16 : edge < 3 ? 16 * si : 16 * si + 16;
      const z = edge < 1 ? -0.3 : edge < 2 ? 10.1 : along * 9.8;
      _w.set(x - (16 * si + 8), 0, z - 4.9).normalize();
      _w.multiplyScalar(3 + Math.random() * 7 * power);
      _w.y = Math.random() * 2;
      smoke.add(_v.set(x, y + Math.random() * 1.5, z), _w, 12 + Math.random() * 14, 2 + Math.random() * 2, 10 + Math.random() * 14,
        DUST0, DUST1, 0.5, 0.4, 0.22, 1);
      if (i % 3 === 0) spawnChunk(debrisSets[i % 4 === 0 ? 0 : 1], _v, _w.multiplyScalar(0.8), 0.08 + Math.random() ** 2 * 0.45);
    }
    addShake(_v.set(16 * si + 8, y, 4.9), 2.5 * power);
    audio.play('collapse', _v, power / 1.5);
  }

  function advanceSim(dt, effects) {
    const end = sim.t + dt;
    while (sim.t < end) {
      for (const s of sim.secs) stepSection(s, sim.t, SIM_DT);
      sim.t += SIM_DT;
    }
    sim.secs.forEach((s, si) => {
      if (effects) for (const imp of s.impacts) impactEffects(si, imp);
      s.impacts.length = 0;
    });
    writeCells();
    // the heap grows with the broken material
    rubble.heap.scale.y = 0.05 + 0.95 * Math.min(1, sim.secs.reduce((a, s) => a + progressOf(s), 0) / 4 * 1.15);
    if (!simDone && sim.secs.every((s) => s.done)) {
      simDone = true;
      settleRubble();
    }
  }

  // Doors are separate nodes: they follow the transform of their cell. The doors of house 18 (`k18`) stay.
  const doorRest = doors.filter((d) => !d.k18).map((d) => {
    const p = d.node.position;
    const sec = Math.min(3, Math.max(0, Math.floor(p.x / 16)));
    const lvl = p.y < 0 ? 0 : Math.min(6, Math.floor(p.y / FH) + 1);
    return { door: d, cell: sec * LEVELS.length + lvl };
  });
  function moveDoors() {
    for (const { door, cell } of doorRest) {
      const n = door.node;
      n.updateMatrix();
      n.matrixAutoUpdate = false;
      n.matrix.premultiply(cellMats[cell]);
      n.matrixWorldNeedsUpdate = true;
    }
  }

  // The heap and its collision, made at the start of the collapse: chunks thrown by the falling storeys land on it.
  // The grid of the heap (buildRubble): W x D metres from (x0, z0), cells of `step`.
  const HEAP = { W: 76, D: 24, x0: -6, z0: -7, step: 0.5 };
  function buildRubble() {
    // heap round the crushed storeys: the pancaked slabs stick out of it, broken material slides out over 4-5 m
    const { W, D, x0, z0, step } = HEAP;
    const geo = new THREE.PlaneGeometry(W, D, W / step, D / step);
    geo.rotateX(-Math.PI / 2);
    geo.translate(x0 + W / 2, 0, z0 + D / 2);
    const p = geo.attributes.position;
    const uv = geo.attributes.uv;
    const col = new Float32Array(p.count * 3);
    const ground = GROUND;      // the heap grows from here
    const grey = new THREE.Color(0xb3aea5), brick = new THREE.Color(0xa05a42), dark = new THREE.Color(0x4a4643), c = new THREE.Color();
    for (let i = 0; i < p.count; i++) {
      const x = p.getX(i), z = p.getZ(i);
      // distance outside the footprint, with a ragged outline
      const out = Math.max(-0.3 - x, x - 64.3, -0.3 - z, z - 10.1, 0) - (valueNoise(x * 0.4, 9, z * 0.4) - 0.3) * 2.2;
      const top = RUBBLE_TOP * 0.62 + (valueNoise(x * 0.3, 0, z * 0.3) - 0.5) * 1.4;
      const k = 1 - THREE.MathUtils.smoothstep(out, 0, 4.5);
      const lumps = (valueNoise(x * 1.7, 5, z * 1.7) - 0.5) * 0.45 + (valueNoise(x * 4.1, 2, z * 4.1) - 0.5) * 0.18;
      const g0 = terrain.baseY(x, z);
      p.setY(i, g0 + Math.max(0, (top - g0) * k + lumps * k) - (k === 0 ? 0.05 : 0));
      uv.setXY(i, x * 0.45, z * 0.45);
      // concrete dust, broken brick, soot
      const b = THREE.MathUtils.smoothstep(valueNoise(x * 0.9, 3, z * 0.9), 0.55, 0.75);
      const d = THREE.MathUtils.smoothstep(valueNoise(x * 0.6, 7, z * 0.6), 0.62, 0.85) * 0.7;
      c.copy(grey).lerp(brick, b).lerp(dark, d).multiplyScalar(0.85 + valueNoise(x * 6, 1, z * 6) * 0.3);
      c.toArray(col, i * 3);
    }
    geo.setAttribute('color', new THREE.BufferAttribute(col, 3));
    geo.computeVertexNormals();
    const mat = new THREE.MeshStandardMaterial({ map: concreteMat.map, normalMap: concreteMat.normalMap, vertexColors: true, roughness: 0.97 });
    light.patch(mat);
    // the mesh grows from the ground (y scale about the ground level)
    const heap = new THREE.Mesh(geo.clone().translate(0, -ground, 0), mat);
    heap.position.y = ground;
    heap.scale.y = 0.05;
    heap.receiveShadow = true;
    heap.castShadow = true;
    scene.add(heap);
    // collision: the site cells and the heap
    const group = new THREE.Group();
    for (const node of siteNodes) {
      node.traverse((o) => {
        if (!o.isMesh) return;
        const m = new THREE.Mesh(o.geometry);
        m.matrixAutoUpdate = false;
        m.matrix.copy(o.matrixWorld);
        m.layers.enable(1);
        group.add(m);
      });
    }
    const heapCol = new THREE.Mesh(geo);
    heapCol.layers.enable(1);
    group.add(heapCol);
    rubbleOctree = new CubeOctree();
    rubbleOctree.layers.set(1);
    rubbleOctree.fromGraphNode(group);
    rubble = { heap, geo };
  }

  // End of the collapse: big chunks on the heap; the players walk on the heap from now on.
  function settleRubble() {
    rubble.heap.scale.y = 1;
    const r = rng(holes.length + 11);
    for (let i = 0; i < 700; i++) {
      const x = -4 + r() * 72, z = -4.5 + r() * 19;
      const y = heapY(x, z);
      if (y < -0.94) continue;
      const size = 0.08 + r() ** 2.5 * 0.9;
      spawnChunk(debrisSets[r() < 0.45 ? 0 : 1], _v.set(x, y + size * 0.1, z), _w.set(0, 0, 0), size, false);
    }
    ruined = true;
    for (const d of doors) if (!d.k18) d.node.visible = false;
    renderer.shadowMap.needsUpdate = true;
  }

  // Height of the heap surface at (x, z), inside the grid: the 2 triangles of the grid cell as PlaneGeometry makes them
  // (a = (i, j), b = (i, j + 1), c = (i + 1, j + 1), d = (i + 1, j); faces a-b-d and b-c-d).
  function heapY(x, z) {
    const { W, x0, z0, step } = HEAP;
    const row = W / step + 1, p = rubble.geo.attributes.position;
    const fx = (x - x0) / step, fz = (z - z0) / step;
    const i = Math.floor(fx), j = Math.floor(fz), u = fx - i, v = fz - j;
    const a = p.getY(i + row * j), b = p.getY(i + row * (j + 1));
    const c = p.getY(i + 1 + row * (j + 1)), d = p.getY(i + 1 + row * j);
    return u + v <= 1 ? a + u * (d - a) + v * (b - a) : c + (1 - u) * (b - c) + (1 - v) * (d - c);
  }

  // the site cells stay with the batches (no collision mesh of their own): keep their geometry for the heap octree.
  // Houses 18 and 20 do not fall: all their cells (K1..K9; K0 is the ground) and their collision helpers stay too.
  const siteNodes = root.children.filter((o) => /^(solid__[A-D]_site|solid__K\d_\w+|col__K\d+)$/.test(o.name));

  return {
    world,
    patch,
    depthMaterial,
    distanceMaterial,
    holes,
    get ruined() { return ruined; },
    get collapsing() { return !!sim; },
    /** Balconies of the meta with their `broken` flag; the number of rebar rods now shown. */
    balconies,
    get rods() { return rods.length; },
    /**
     * Cell code of a static node: section x level, with `DECO` added for decoration and glass; -1 for the site and
     * for houses 18 and 20 (nothing cuts or moves these vertices).
     */
    cellCode(name) {
      const m = /^(solid|deco|glass)__([A-D])_(\w+)$/.exec(name);
      if (!m || m[3] === 'site') return -1;
      return 'ABCD'.indexOf(m[2]) * LEVELS.length + LEVELS.indexOf(m[3]) + (m[1] === 'solid' ? 0 : DECO);
    },
    /** Cell index (section x level) of a point of the standing house, for a player who rides the collapse. */
    cellAt(x, y) {
      const sec = Math.min(3, Math.max(0, Math.floor(x / 16)));
      const lvl = y < -0.3 ? 0 : Math.min(6, Math.floor((y + 0.3) / FH) + 1);
      return sec * LEVELS.length + lvl;
    },
    cellMatrix: (i) => cellMats[i],
    /** A point in house 16 or on its balconies: its glass has a cell. */
    inHouse: (x, z) => x > HOUSE.x0 - 1.5 && x < HOUSE.x1 + 1.5 && z > HOUSE.z0 - 1.5 && z < HOUSE.z1 + 1.5,
    /**
     * A blast: effects for everyone; a hole and a crater when the server reports them (their radius). `jet` = the
     * flight direction (Vector3) of a rocket with a shaped charge.
     */
    blast(p, power, hole, crater = 0, jet = null) {
      if (hole > 0) addHole(p[0], p[1], p[2], hole);
      const dug = crater > 0 && terrain.crater(p[0], p[1], p[2], crater);
      if (dug) {
        hideProps();
        physics?.refresh(new THREE.Vector3().fromArray(p), crater * 2.5);
        renderer.shadowMap.needsUpdate = true;
      }
      explosion(new THREE.Vector3().fromArray(p), power, hole, dug ? crater : 0, jet);
    },
    /** Holes and craters of `welcome`, without effects. */
    setHoles(list, craters = []) {
      terrain.set(craters);
      hideProps();
      holes.length = 0;
      field.clear();
      for (const l of Object.values(liners)) l.clear();
      rods.length = 0;
      rebar.count = 0;
      clearBalconies();
      for (const [x, y, z, r] of list) {
        holes.push([x, y, z, r]);
        field.add(x, y, z, r);
        if (y - r < GROUND) terrain.loadTextures();
      }
      for (const [x, y, z, r] of list) addLiners(x, y, z, r, false);
      checkBalconies(true);
      for (const l of Object.values(liners)) l.commit();
      buildRebar();
      physics?.refresh();
      renderer.shadowMap.needsUpdate = true;
    },
    /** Starts the collapse; `age` > 0 for a player who joins during it (no effects for the past part). */
    collapse(seed, age = 0) {
      startSim(seed);
      clearDebris();
      buildRubble();
      if (age > 0) advanceSim(age, false);
      moveDoors();
    },
    rebuild() {
      sim = null;
      simDone = false;
      ruined = false;
      rubbleOctree = null;
      if (rubble) {
        scene.remove(rubble.heap);
        rubble.heap.geometry.dispose();
        rubble.geo.dispose();
        rubble = null;
      }
      for (const m of cellMats) m.identity();
      uploadCells();
      for (const d of doors) {
        d.node.visible = true;
        d.node.matrixAutoUpdate = true;
      }
      holes.length = 0;
      field.clear();
      for (const l of Object.values(liners)) l.clear();
      rods.length = 0;
      buildRebar();
      clearBalconies();
      clearDebris();
      terrain.clear();
      hideProps();
      physics?.refresh();
      renderer.shadowMap.needsUpdate = true;
    },
    /** Camera shake offset for this frame (metres). */
    shake(out) {
      return out.set(Math.random() - 0.5, Math.random() - 0.5, Math.random() - 0.5).multiplyScalar(shake * 0.18);
    },
    update(dt) {
      if (sim && !simDone) {
        advanceSim(dt, true);
        moveDoors();
      }
      for (const f of falling) {
        if (f.phase === 'done') continue;
        stepFall(f, dt, true);
        renderer.shadowMap.needsUpdate = true;
      }
      if (pieces.length) movePieces(dt);
      if (rebarDirty) pruneRods();
      moveDebris(dt);
      fire.update(dt);
      smoke.update(dt);
      shake = Math.max(0, shake - dt * 1.6);
    },
    siteNodes,
    terrain,
  };
}
