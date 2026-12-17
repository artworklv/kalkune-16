import * as THREE from 'three';
import { Octree } from 'three/addons/math/Octree.js';

// Destructible walls and the collapse of the house.
//
// Holes: a blast removes the wall material inside a sphere (server event `boom`/`blast` with `hole` > 0). All clients
// keep the same list of spheres. A 3D texture holds their union as a signed distance field (metres). The building
// shaders discard the wall faces inside it (with a jagged edge), darken the surfaces near it (soot), and the
// collision code ignores the wall triangles there. Liner meshes show the broken wall thickness at the edge of a hole.
//
// Collapse: the building cells (one section x one level, see `split_cells` in blender/build_k16.py) get a transform
// each, applied in the vertex shader. A 1D model per section crushes the storeys one after another (crush-down, then
// crush-up), from the storey with the most holes. Afterwards a rubble heap replaces the building for collision.

const LEVELS = ['B1', 'F1', 'F2', 'F3', 'F4', 'F5', 'AT'];
const CELLS = 4 * LEVELS.length;
const DECO = 1000;                        // cell code offset: cut every face of the cell (deco, glass), not only walls

const FH_GLSL = '2.8', SLAB_GLSL = '0.22';     // floor to floor, slab thickness (build_k16.py FH, SLAB)

// JS twin of k16dKeep (GLSL below).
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

// ---------------------------------------------------------------- hole field
const F_MIN = new THREE.Vector3(-2, -3.5, -3);
const F_CELL = 0.25;
const NX = 272, NY = 84, NZ = 64;         // 68 x 21 x 16 m: the house with its balconies, porches and roof

// Integer hash (pcg3d) and value noise: the same numbers in GLSL and JS, so the liners meet the jagged hole edges.
const NOISE_GLSL = /* glsl */ `
uint k16dPcg(uvec3 v) {
  v = v * 1664525u + 1013904223u;
  v.x += v.y * v.z; v.y += v.z * v.x; v.z += v.x * v.y;
  v ^= v >> 16u;
  v.x += v.y * v.z; v.y += v.z * v.x; v.z += v.x * v.y;
  return (v.x ^ v.y ^ v.z) & 65535u;
}
float k16dVal(vec3 p) {
  p += 4096.0;
  vec3 i = floor(p), f = p - i;
  f = f * f * (3.0 - 2.0 * f);
  uvec3 u = uvec3(i);
  float a = float(k16dPcg(u)), b = float(k16dPcg(u + uvec3(1u, 0u, 0u)));
  float c = float(k16dPcg(u + uvec3(0u, 1u, 0u))), d = float(k16dPcg(u + uvec3(1u, 1u, 0u)));
  float e = float(k16dPcg(u + uvec3(0u, 0u, 1u))), g = float(k16dPcg(u + uvec3(1u, 0u, 1u)));
  float h = float(k16dPcg(u + uvec3(0u, 1u, 1u))), k = float(k16dPcg(u + uvec3(1u, 1u, 1u)));
  return mix(mix(mix(a, b, f.x), mix(c, d, f.x), f.y), mix(mix(e, g, f.x), mix(h, k, f.x), f.y), f.z) / 65535.0;
}
float k16dJag(vec3 p) { return 0.34 * (k16dVal(p * 2.1) - 0.5) + 0.14 * (k16dVal(p * 5.3 + 31.0) - 0.5); }
`;

function pcg(x, y, z) {
  x = (Math.imul(x, 1664525) + 1013904223) | 0;
  y = (Math.imul(y, 1664525) + 1013904223) | 0;
  z = (Math.imul(z, 1664525) + 1013904223) | 0;
  x = (x + Math.imul(y, z)) | 0; y = (y + Math.imul(z, x)) | 0; z = (z + Math.imul(x, y)) | 0;
  x ^= x >>> 16; y ^= y >>> 16; z ^= z >>> 16;
  x = (x + Math.imul(y, z)) | 0; y = (y + Math.imul(z, x)) | 0; z = (z + Math.imul(x, y)) | 0;
  return (x ^ y ^ z) & 65535;
}
function valueNoise(x, y, z) {
  x += 4096; y += 4096; z += 4096;
  const ix = Math.floor(x), iy = Math.floor(y), iz = Math.floor(z);
  let fx = x - ix, fy = y - iy, fz = z - iz;
  fx = fx * fx * (3 - 2 * fx); fy = fy * fy * (3 - 2 * fy); fz = fz * fz * (3 - 2 * fz);
  const l = (a, b, t) => a + (b - a) * t;
  const v = (dx, dy, dz) => pcg(ix + dx, iy + dy, iz + dz);
  return l(l(l(v(0, 0, 0), v(1, 0, 0), fx), l(v(0, 1, 0), v(1, 1, 0), fx), fy),
    l(l(v(0, 0, 1), v(1, 0, 1), fx), l(v(0, 1, 1), v(1, 1, 1), fx), fy), fz) / 65535;
}
const jag = (x, y, z) => 0.34 * (valueNoise(x * 2.1, y * 2.1, z * 2.1) - 0.5) + 0.14 * (valueNoise(x * 5.3 + 31, y * 5.3 + 31, z * 5.3 + 31) - 0.5);

// Seeded random numbers: all clients run the same collapse.
function rng(seed) {
  let s = seed >>> 0 || 1;
  return () => {
    s = (s + 0x6d2b79f5) | 0;
    let t = Math.imul(s ^ (s >>> 15), 1 | s);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

class HoleField {
  constructor() {
    this.data = new Uint8Array(NX * NY * NZ).fill(255);
    this.texture = new THREE.Data3DTexture(this.data, NX, NY, NZ);
    this.texture.format = THREE.RedFormat;
    this.texture.type = THREE.UnsignedByteType;
    this.texture.minFilter = this.texture.magFilter = THREE.LinearFilter;
    this.texture.unpackAlignment = 1;
    this.texture.needsUpdate = true;
    this.count = 0;
  }

  add(cx, cy, cz, r) {
    const pad = r + 1;
    const lo = (c, m) => Math.max(0, Math.floor((c - pad - m) / F_CELL));
    const hi = (c, m, n) => Math.min(n - 1, Math.ceil((c + pad - m) / F_CELL));
    for (let k = lo(cz, F_MIN.z), k1 = hi(cz, F_MIN.z, NZ); k <= k1; k++) {
      const z = F_MIN.z + (k + 0.5) * F_CELL - cz;
      for (let j = lo(cy, F_MIN.y), j1 = hi(cy, F_MIN.y, NY); j <= j1; j++) {
        const y = F_MIN.y + (j + 0.5) * F_CELL - cy;
        let at = NX * (j + NY * k);
        for (let i = lo(cx, F_MIN.x), i1 = hi(cx, F_MIN.x, NX); i <= i1; i++) {
          const x = F_MIN.x + (i + 0.5) * F_CELL - cx;
          const d = Math.sqrt(x * x + y * y + z * z) - r;
          const v = Math.round((Math.min(1, Math.max(-1, d)) + 1) * 127.5);
          if (v < this.data[at + i]) this.data[at + i] = v;
        }
      }
    }
    this.count++;
    this.texture.needsUpdate = true;
  }

  clear() {
    this.data.fill(255);
    this.count = 0;
    this.texture.needsUpdate = true;
  }

  /** Signed distance to the hole union in metres (+1 = far, and outside the box of the field), trilinear like the GPU. */
  sdf(x, y, z) {
    const gx = (x - F_MIN.x) / F_CELL, gy = (y - F_MIN.y) / F_CELL, gz = (z - F_MIN.z) / F_CELL;
    if (gx < 0 || gx > NX || gy < 0 || gy > NY || gz < 0 || gz > NZ) return 1;
    const fx = Math.min(NX - 1.001, Math.max(0, gx - 0.5));
    const fy = Math.min(NY - 1.001, Math.max(0, gy - 0.5));
    const fz = Math.min(NZ - 1.001, Math.max(0, gz - 0.5));
    const i = Math.floor(fx), j = Math.floor(fy), k = Math.floor(fz);
    const tx = fx - i, ty = fy - j, tz = fz - k;
    const d = this.data, a = i + NX * (j + NY * k), sy = NX, sz = NX * NY;
    const l = (p, q, t) => p + (q - p) * t;
    const v = l(l(l(d[a], d[a + 1], tx), l(d[a + sy], d[a + sy + 1], tx), ty),
      l(l(d[a + sz], d[a + sz + 1], tx), l(d[a + sz + sy], d[a + sz + sy + 1], tx), ty), tz);
    return v / 127.5 - 1;
  }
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
// Outside the box of the field there are no holes (house 18): without this test the edge texels reach to infinity.
float k16dSdf(vec3 p) {
  vec3 q = (p - k16dMin) * k16dInv;
  float s = texture(k16dField, q).r * 2.0 - 1.0;
  return any(lessThan(q, vec3(0.0))) || any(greaterThan(q, vec3(1.0))) ? 1.0 : s;
}
// Horizontal surfaces that a hole does not cut: floors and ceilings (slab planes), the stair halls, everything
// outside the walls of the house. Sills, wall tops and lintels inside the house are cut.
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
vK16dCut = k16dC < -0.5 ? 0.0 : (k16dC > ${(DECO - 0.5).toFixed(1)} ? 2.0 : 1.0);
if (k16dC > ${(DECO - 0.5).toFixed(1)}) k16dC -= ${DECO.toFixed(1)};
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
{
  float s = k16dSdf(vK16dRest);
  if (s < 0.45) {
    s += k16dJag(vK16dRest);
    bool cut = !k16dStair(vK16dRest) && (vK16dCut > 1.5 || (vK16dCut > 0.5 && (abs(vK16dNy) < 0.5 || !k16dKeep(vK16dRest))));
    if (cut && s < K16D_BIAS) discard;
    k16dBurn = mix(K16D_SOOT, 1.0, smoothstep(0.0, 0.45, s));
  }
}
`;

/**
 * @param {object} o
 * @param {THREE.WebGLRenderer} o.renderer
 * @param {THREE.Scene} o.scene
 * @param {THREE.Camera} o.camera
 * @param {THREE.Object3D} o.root      the loaded building (gltf.scene)
 * @param {Octree} o.octree            collision of the standing building
 * @param {object} o.meta              k16_meta.json
 * @param {object[]} o.doors           door records of main.js
 * @param {object} o.light             lights.js: `patch(material)` adds the light of the lamps
 * @param {{ value: THREE.Color }} o.ambient   light on smoke and dust (autumn.js `light`)
 */
export function setupDestruction({ renderer, scene, camera, root, octree, meta, doors, audio, light, ambient }) {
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
  };

  /** Adds the hole cut, the soot and the cell transform to a building material (keeps earlier patches). */
  function patch(material, { liner = false } = {}) {
    if (material.userData.k16d) return;
    material.userData.k16d = true;
    const prev = material.onBeforeCompile;
    const prevKey = material.customProgramCacheKey;
    material.defines = { ...material.defines, K16D_BIAS: liner ? '-0.06' : '0.0', K16D_SOOT: liner ? '0.7' : '0.36' };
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
        .replace('#include <map_fragment>', '#include <map_fragment>\ndiffuseColor.rgb *= k16dBurn;');
    };
    material.customProgramCacheKey = () => `${prevKey.call(material)}|k16d${liner ? 'L' : ''}`;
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
  // A triangle that holes cut, as the shaders do: walls, and the sills and wall tops inside the house.
  // The site (ground, curbs, porch) and the floors stay.
  function cuttable(t) {
    if (t.k16c === undefined) {
      const n = triNormal(t);
      const x = (t.a.x + t.b.x + t.c.x) / 3, y = (t.a.y + t.b.y + t.c.y) / 3, z = (t.a.z + t.b.z + t.c.z) / 3;
      if (inStair(x, z)) t.k16c = false;
      else if (Math.abs(n.y) < 0.5) t.k16c = (x > -0.2 && x < 64.2 && z > -0.2 && z < 10) || Math.max(t.a.y, t.b.y, t.c.y) > -0.85;
      else t.k16c = !keepHorizontal(x, y, z);
    }
    return t.k16c;
  }
  // a cuttable triangle; the points `a` (and `b`), projected on its plane, lie inside a hole by `margin`
  function holed(t, margin, a, b) {
    if (!cuttable(t)) return false;
    const n = t.k16n;
    for (const p of b ? [a, b] : [a]) {
      const d = n.dot(_q.subVectors(p, t.a));
      _q.copy(p).addScaledVector(n, -d);
      if (field.sdf(_q.x, _q.y, _q.z) > -margin) return false;
    }
    return true;
  }

  const world = {
    /** Same result as Octree.capsuleIntersect, without the wall triangles inside holes. */
    capsuleIntersect(capsule) {
      const oct = active();
      if (!field.count || ruined) return oct.capsuleIntersect(capsule);
      const cap = capsule.clone();
      _tris.length = 0;
      oct.getCapsuleTriangles(cap, _tris);
      let hit = false;
      for (const t of _tris) {
        if (holed(t, cap.radius * 0.85, cap.start, cap.end)) continue;
        const r = oct.triangleCapsuleIntersect(cap, t);
        if (r) {
          hit = true;
          cap.translate(r.normal.multiplyScalar(r.depth));
        }
      }
      if (!hit) return false;
      const v = cap.getCenter(_c1).sub(capsule.getCenter(_c2));
      const depth = v.length();
      return { normal: v.normalize(), depth };
    },
    /** Same result as Octree.sphereIntersect, without the wall triangles inside holes. */
    sphereIntersect(sphere) {
      const oct = active();
      if (!field.count || ruined) return oct.sphereIntersect(sphere);
      _sphere.copy(sphere);
      _tris.length = 0;
      oct.getSphereTriangles(sphere, _tris);
      let hit = false;
      for (const t of _tris) {
        if (holed(t, sphere.radius, _sphere.center)) continue;
        const r = oct.triangleSphereIntersect(_sphere, t);
        if (r) {
          hit = true;
          _sphere.center.add(r.normal.multiplyScalar(r.depth));
        }
      }
      if (!hit) return false;
      const v = _sphere.center.clone().sub(sphere.center);
      const depth = v.length();
      return { normal: v.normalize(), depth };
    },
    /**
     * Distance to the first triangle on the ray, not more than `max`; both sides count (window glass has one side).
     * `normal` (optional) receives the normal of that triangle, turned against the ray; `hit` (optional) gets the
     * triangle in `hit.tri` (null when nothing is in reach).
     */
    rayDistance(ray, max, normal, hit) {
      _tris.length = 0;
      active().getRayTriangles(ray, _tris);
      let best = max * max, bestTri = null;
      const cut = field.count && !ruined;
      for (const t of _tris) {
        if (!ray.intersectTriangle(t.a, t.b, t.c, false, _hit)) continue;
        const d = _hit.distanceToSquared(ray.origin);
        if (d >= best) continue;
        if (cut && cuttable(t) && field.sdf(_hit.x, _hit.y, _hit.z) < 0) continue;
        best = d;
        bestTri = t;
      }
      if (normal && bestTri) {
        normal.copy(triNormal(bestTri));
        if (normal.dot(ray.direction) > 0) normal.negate();
      }
      if (hit) hit.tri = bestTri;
      return Math.sqrt(best);
    },
    sdf: (x, y, z) => field.sdf(x, y, z),
  };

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
  const linerMat = (src, shade) => {
    const m = src.clone();
    m.name = `${src.name}_liner`;
    m.color = m.color.clone().multiplyScalar(shade);
    m.side = THREE.DoubleSide;
    m.onBeforeCompile = () => {};
    m.customProgramCacheKey = () => m.name;
    patch(m, { liner: true });
    light.patch(m);
    return m;
  };
  const liners = { brick: new Growable(linerMat(brickMat, 0.8), 20000), concrete: new Growable(linerMat(concreteMat, 0.55), 20000) };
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

  function addLiners(cx, cy, cz, R) {
    for (const w of walls) linerFor(w, cx, cy, cz, R);
    liners.brick.commit();
    liners.concrete.commit();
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
  const debrisSets = [brickMat, concreteMat].map((src) => {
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

  /** Fire, smoke, dust, debris and camera shake of one blast. `power` 1 = rocket, 3 = C4. */
  function explosion(p, power, hole) {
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
    holes.push([x, y, z, r]);
    field.add(x, y, z, r);
    addLiners(x, y, z, r);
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
  function buildRubble() {
    // heap round the crushed storeys: the pancaked slabs stick out of it, broken material slides out over 4-5 m
    const W = 76, D = 24, x0 = -6, z0 = -7, step = 0.5;
    const geo = new THREE.PlaneGeometry(W, D, W / step, D / step);
    geo.rotateX(-Math.PI / 2);
    geo.translate(x0 + W / 2, 0, z0 + D / 2);
    const p = geo.attributes.position;
    const uv = geo.attributes.uv;
    const col = new Float32Array(p.count * 3);
    const ground = -0.96;
    const grey = new THREE.Color(0xb3aea5), brick = new THREE.Color(0xa05a42), dark = new THREE.Color(0x4a4643), c = new THREE.Color();
    for (let i = 0; i < p.count; i++) {
      const x = p.getX(i), z = p.getZ(i);
      // distance outside the footprint, with a ragged outline
      const out = Math.max(-0.3 - x, x - 64.3, -0.3 - z, z - 10.1, 0) - (valueNoise(x * 0.4, 9, z * 0.4) - 0.3) * 2.2;
      const top = RUBBLE_TOP * 0.62 + (valueNoise(x * 0.3, 0, z * 0.3) - 0.5) * 1.4;
      const k = 1 - THREE.MathUtils.smoothstep(out, 0, 4.5);
      const lumps = (valueNoise(x * 1.7, 5, z * 1.7) - 0.5) * 0.45 + (valueNoise(x * 4.1, 2, z * 4.1) - 0.5) * 0.18;
      p.setY(i, ground + Math.max(0, (top - ground) * k + lumps * k) - (k === 0 ? 0.05 : 0));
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
    rubbleOctree = new Octree();
    rubbleOctree.layers.set(1);
    rubbleOctree.fromGraphNode(group);
    rubble = { heap, geo };
  }

  // End of the collapse: big chunks on the heap; the players walk on the heap from now on.
  function settleRubble() {
    rubble.heap.scale.y = 1;
    const r = rng(holes.length + 11);
    const ray = new THREE.Raycaster();
    const surface = new THREE.Mesh(rubble.geo);
    for (let i = 0; i < 700; i++) {
      const x = -4 + r() * 72, z = -4.5 + r() * 19;
      ray.set(_v.set(x, 30, z), _w.set(0, -1, 0));
      const h = ray.intersectObject(surface, false)[0];
      if (!h || h.point.y < -0.94) continue;
      const size = 0.08 + r() ** 2.5 * 0.9;
      spawnChunk(debrisSets[r() < 0.45 ? 0 : 1], h.point.setY(h.point.y + size * 0.1), _w.set(0, 0, 0), size, false);
    }
    ruined = true;
    for (const d of doors) if (!d.k18) d.node.visible = false;
    renderer.shadowMap.needsUpdate = true;
  }

  // the site cells stay with the batches (no collision mesh of their own): keep their geometry for the heap octree.
  // House 18 does not fall: all its cells and its collision helper stay too.
  const siteNodes = root.children.filter((o) => /^(solid__[A-D]_site|solid__K\d_\w+|col__K18)$/.test(o.name));

  return {
    world,
    patch,
    depthMaterial,
    distanceMaterial,
    holes,
    get ruined() { return ruined; },
    get collapsing() { return !!sim; },
    /** Cell code of a static node: section x level, with `DECO` added for decoration and glass, -1 for the site. */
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
    /** A blast: effects for everyone; a hole when the server reports one. */
    blast(p, power, hole) {
      if (hole > 0) addHole(p[0], p[1], p[2], hole);
      explosion(new THREE.Vector3().fromArray(p), power, hole);
    },
    /** Holes of `welcome`, without effects. */
    setHoles(list) {
      holes.length = 0;
      field.clear();
      liners.brick.clear();
      liners.concrete.clear();
      for (const [x, y, z, r] of list) {
        holes.push([x, y, z, r]);
        field.add(x, y, z, r);
        for (const w of walls) linerFor(w, x, y, z, r);
      }
      liners.brick.commit();
      liners.concrete.commit();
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
      liners.brick.clear();
      liners.concrete.clear();
      clearDebris();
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
      moveDebris(dt);
      fire.update(dt);
      smoke.update(dt);
      shake = Math.max(0, shake - dt * 1.6);
    },
    siteNodes,
  };
}
