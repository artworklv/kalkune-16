import * as THREE from 'three';
import { rng } from './noise.js';

// The reeds round the lake (AGENTS.md section 2n): the plants of data/lake.json (the reed belt of the laser scan) come
// with the tiles of the territory (town.js `addTile`: x, y, z, height, kind for each plant).
//
// The plants are made as the plants of TES V: Skyrim: a clump is a few crossed planes that lean outward, with a painted
// picture of many stalks, cut out by an alpha test. The same clump is drawn at each distance (no change of the shape
// when the camera comes near), it bends in the wind from the root up, its normals point up (an even light, no dark
// side), its root is darker, and at the end of the range the clumps sink into the ground instead of popping.
//
// 3 kinds of late October: 0 reed (straw stalks, dry leaves, brown plumes), 1 cattail with its spikes, 2 a low
// tussock of sedge; 2 pictures of each. The pictures are painted at the loading (`paint`: stalks, leaves and plumes as
// ribbons with veins and dry spots, rendered into an atlas with mipmaps): no texture file. One instanced mesh for all
// tiles; its list is made again when the camera has moved STEP metres. No collision, no shadow of their own.

const FAR = 230, FADE = 50, STEP = 6;      // m: the range, the last metres where the clumps sink, the step of the lists
const KINDS = 3, VARIANTS = 2;
const TW = 512, TH = 1024;                 // texels of one picture of the atlas
const WIDE = 0.62;                         // the width of a plane, for a height of 1
const PLANES = 3, BENDS = 3;               // planes of a clump, rows of quads of a plane
const LEAN = 0.16;                         // how far the top of a plane leans outward
const STRAW = [[0.40, 0.31, 0.16], [0.46, 0.37, 0.21], [0.34, 0.27, 0.13], [0.30, 0.29, 0.12]];
const PLUME = [0.27, 0.185, 0.12], SPIKE = [0.115, 0.062, 0.032];

/** The picture of one plane, 1 high and WIDE wide, as flat ribbons in depth order: position and colour. */
function painting(kind, seed) {
  const r = rng(seed), pos = [], col = [], index = [];
  const mix = (a, b, t) => a.map((v, i) => v + (b[i] - v) * t);
  let depth = 0;
  // a ribbon along `pts` ([x, y]) with the half widths `w`: a lit and a shaded half with a bright vein, as a leaf that
  // is folded along its middle
  const ribbon = (pts, w, c0, c1, dark = 1) => {
    depth += 0.001;
    const rows = pts.map(([x, y], i) => {
      const a = pts[Math.max(0, i - 1)], b = pts[Math.min(pts.length - 1, i + 1)], l = Math.hypot(b[0] - a[0], b[1] - a[1]) || 1;
      const n = [(b[1] - a[1]) / l * w[i], -(b[0] - a[0]) / l * w[i]], k = i / (pts.length - 1);
      const c = mix(c0, c1, k).map((v) => v * dark * (0.86 + 0.28 * r()));
      const at = (q, tone) => { pos.push(x + n[0] * q, y + n[1] * q, depth); col.push(c[0] * tone, c[1] * tone, c[2] * tone); return pos.length / 3 - 1; };
      return [at(-1, 0.72), at(-0.12, 0.86), at(0.05, 1.22), at(0.2, 1.05), at(1, 0.94)];
    });
    for (let i = 0; i + 1 < rows.length; i++) for (let q = 0; q < 4; q++) index.push(rows[i][q], rows[i][q + 1], rows[i + 1][q + 1], rows[i][q], rows[i + 1][q + 1], rows[i + 1][q]);
  };
  const curve = (n, fn) => Array.from({ length: n + 1 }, (_, i) => fn(i / n));
  const half = WIDE / 2 - 0.03, inside = (x) => Math.max(-half, Math.min(half, x));
  const back = kind === 2 ? 40 : 7, front = kind === 2 ? 34 : kind === 1 ? 10 : 6;
  for (let s = 0; s < back + front; s++) {
    // the stalks behind are darker: depth in one plane
    const near = s >= back, dark = near ? 1 : 0.55 + 0.3 * (s / back);
    const x0 = (r() * 2 - 1) * half * (kind === 2 ? 0.55 : 0.5), lean = (r() - 0.5) * (kind === 2 ? 0.55 : 0.14) + x0 * (kind === 2 ? 0.75 : 0.3);
    const h = kind === 2 ? 0.3 + 0.62 * r() : (near ? 0.55 : 0.66) + 0.26 * r();
    const base = STRAW[Math.floor(r() * STRAW.length)], green = [0.16, 0.20, 0.06];
    const tone = mix(base, green, r() < (kind === 0 ? 0.25 : 0.55) ? 0.25 + 0.5 * r() : 0.05);
    const at = (t) => [inside(x0 + lean * t * t * h), h * t];
    if (kind === 2 || (kind === 1 && s % 3 !== 0)) {
      // the blades of the sedge, the long leaves of the cattail: some are broken over
      const broken = r() < 0.3, f = 0.55 + 0.25 * r(), dir = lean < 0 ? -1 : 1, w = kind === 2 ? 0.0034 : 0.0078;
      ribbon(curve(9, (t) => {
        const [x, y] = at(broken ? Math.min(t, f) : t);
        const o = broken ? Math.max(0, t - f) : 0;
        return [inside(x + dir * o * 0.42 * h), y - o * o * 1.5 * h + o * 0.12 * h];
      }), curve(9, (t) => w * (0.75 + 0.6 * Math.sin(Math.PI * Math.min(1, t * 1.1))) * (1 - t ** 5) + 0.0006), mix(tone, [0.16, 0.13, 0.07], 0.35), mix(tone, [0.50, 0.40, 0.22], 0.65), dark);
      continue;
    }
    ribbon(curve(8, at), curve(8, (t) => (kind === 1 ? 0.0052 : 0.0036) * (1 - 0.55 * t)), mix(tone, [0.15, 0.12, 0.06], 0.3), mix(tone, [0.44, 0.35, 0.19], 0.4), dark);
    if (kind === 1) {
      const p = at(0.8), q = at(0.95), e = at(1.05);
      ribbon([p, [p[0], p[1] + 0.006], [(p[0] + q[0]) / 2, (p[1] + q[1]) / 2], [q[0], q[1] - 0.006], q, e], [0.004, 0.0135, 0.0145, 0.0135, 0.003, 0.0012], SPIKE, SPIKE, dark);
      continue;
    }
    // reed: alternate narrow leaves, stiff or hanging, and a plume: a bundle of fine threads that nods to one side
    const leaves = 4 + Math.floor(r() * 3);
    for (let k = 0; k < leaves; k++) {
      const t = 0.2 + 0.66 * (k + r() * 0.7) / leaves, p = at(t), dir = (k + s) % 2 ? 1 : -1, hang = 0.35 + 1.2 * r();
      const len = Math.min((0.13 + 0.11 * r()) * (1.1 - 0.35 * t), (half - dir * p[0]) / 0.72);
      if (len < 0.04) continue;
      ribbon(curve(8, (u) => [p[0] + dir * len * u * (0.95 - 0.25 * u), p[1] + len * (0.85 * u - hang * u * u)]),
        curve(8, (u) => 0.0058 * Math.sin(Math.PI * Math.min(1, 0.25 + 0.75 * u)) ** 0.7 * (1 - u ** 3) + 0.0004), tone, mix(tone, [0.50, 0.40, 0.23], 0.55), dark * (0.85 + 0.25 * r()));
    }
    if (r() < (near ? 0.85 : 0.5)) {
      const tip = at(1), dir = r() < 0.75 ? 1 : -1, len = 0.10 + 0.05 * r(), nod = dir * (0.2 + 0.5 * r());
      const axis = (t) => [tip[0] + nod * len * t * t, tip[1] - 0.02 + len * t * (1 - 0.22 * t)];
      for (let k = 0; k < 70; k++) {
        const t = r() ** 0.85, p = axis(t), l = (0.040 - 0.018 * t) * (0.6 + 0.7 * r()), o = (r() - 0.32) * dir * 0.75;
        ribbon(curve(3, (u) => [inside(p[0] + o * l * u * (1 + 0.5 * u)), p[1] + l * (0.95 * u - 0.55 * Math.abs(o) * u * u)]), [0.0007, 0.0017, 0.0014, 0.0003],
          mix(PLUME, STRAW[2], r() * 0.35), mix(PLUME, STRAW[1], 0.3 + 0.5 * r()), dark * (0.8 + 0.35 * r()));
      }
    }
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
  g.setAttribute('color', new THREE.Float32BufferAttribute(col, 3));
  g.setIndex(index);
  return g;
}

/** A clump, 1 high: PLANES crossed planes that lean outward and curve; uv of the picture; the colour is the darker root. */
function clump() {
  const pos = [], nor = [], uv = [], col = [], index = [];
  for (let q = 0; q < PLANES; q++) {
    const a = (q * Math.PI) / PLANES + 0.2 * q, c = Math.cos(a), s = Math.sin(a), side = q % 2 ? -1 : 1, b = pos.length / 3;
    for (let i = 0; i <= BENDS; i++) {
      const t = i / BENDS, out = side * (0.05 + LEAN * t * t);      // across the plane
      for (const e of [-1, 1]) {
        const x = e * WIDE / 2 * (0.88 + 0.2 * t);
        pos.push(x * c - out * s, t, x * s + out * c);
        nor.push(e * 0.3 * c - side * 0.2 * s, 1, e * 0.3 * s + side * 0.2 * c);
        uv.push(q === 1 ? 0.5 - e / 2 : 0.5 + e / 2, t);
        const dark = 0.42 + 0.58 * Math.min(1, t * 1.7);
        col.push(dark, dark, dark);
      }
      if (i) index.push(b + 2 * i - 2, b + 2 * i - 1, b + 2 * i + 1, b + 2 * i - 2, b + 2 * i + 1, b + 2 * i);
    }
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
  g.setAttribute('normal', new THREE.Float32BufferAttribute(nor, 3));
  g.setAttribute('uv', new THREE.Float32BufferAttribute(uv, 2));
  g.setAttribute('color', new THREE.Float32BufferAttribute(col, 3));
  g.setIndex(index);
  return g;
}

/** The atlas of the pictures: colour over black with the cover in the alpha (premultiplied), with mipmaps. */
function paint(renderer, pictures) {
  const n = pictures.length;
  const rt = new THREE.WebGLRenderTarget(TW * n, TH, { depthBuffer: true, samples: 4, generateMipmaps: true, minFilter: THREE.LinearMipmapLinearFilter, magFilter: THREE.LinearFilter, type: THREE.HalfFloatType });
  const mat = new THREE.MeshBasicMaterial({ vertexColors: true, side: THREE.DoubleSide, toneMapped: false });
  const scene = new THREE.Scene(), cam = new THREE.OrthographicCamera(0, WIDE * n, 1.06, 0, -5, 5);
  pictures.forEach((g, i) => { const m = new THREE.Mesh(g, mat); m.position.x = WIDE * (i + 0.5); scene.add(m); });
  const old = renderer.getRenderTarget(), clear = renderer.getClearColor(new THREE.Color()), alpha = renderer.getClearAlpha(), auto = renderer.autoClear;
  const shadows = renderer.shadowMap.autoUpdate;
  renderer.shadowMap.autoUpdate = false;
  renderer.setRenderTarget(rt);
  renderer.autoClear = true;
  renderer.setClearColor(0x000000, 0);
  renderer.clear();
  renderer.render(scene, cam);
  renderer.setRenderTarget(old);
  renderer.setClearColor(clear, alpha);
  renderer.autoClear = auto;
  renderer.shadowMap.autoUpdate = shadows;
  for (const g of pictures) g.dispose();
  mat.dispose();
  rt.texture.anisotropy = 8;
  return rt.texture;
}

/**
 * @param {object} o
 * @param {THREE.WebGLRenderer} o.renderer
 * @param {THREE.Scene} o.scene
 * @param {THREE.PerspectiveCamera} o.camera
 * @param {object} o.autumn   autumn.js: `state()` (rain, wind)
 * @param {object} o.lights   lights.js: `patch`
 * @returns {{ addTile(key: string, rows: number[]): void, removeTile(key: string): void, update(dt: number): void,
 *   warm(at: THREE.Vector3): void, warmEnd(): void, state(): object }}
 */
export function createReeds({ renderer, scene, camera, autumn, lights }) {
  const pictures = [];
  for (let k = 0; k < KINDS; k++) for (let v = 0; v < VARIANTS; v++) pictures.push(painting(k, 1601 + k * 31 + v * 7));
  const N = pictures.length, atlas = paint(renderer, pictures);
  const time = { value: 0 }, wind = { value: 0.4 };
  // lighter than the straw is: the ambient occlusion darkens thin stalks (as LIFT_AO in grass.js)
  const material = new THREE.MeshLambertMaterial({ name: 'k16_reed', map: atlas, vertexColors: true, alphaTest: 0.5, side: THREE.DoubleSide, color: new THREE.Color(1.75, 1.55, 1.2) });
  material.onBeforeCompile = (shader) => {
    Object.assign(shader.uniforms, { uReedTime: time, uReedWind: wind });
    shader.vertexShader = 'uniform float uReedTime, uReedWind;\nattribute vec2 aReed;\nvarying float vReedSeed;\n' + shader.vertexShader
      .replace('#include <uv_vertex>', `#include <uv_vertex>\nvMapUv = vec2((aReed.x + clamp(uv.x, 0.004, 0.996)) / ${N}.0, uv.y / 1.06);`)
      .replace('#include <color_vertex>', '#include <color_vertex>\nvColor.rgb *= aReed.y;')
      .replace('#include <project_vertex>', /* glsl */ `
      vec4 mvPosition = instanceMatrix * vec4(transformed, 1.0);
      {
        // the root stands, the top bends downwind with the gusts that travel over the bed, each clump with its flutter
        vec2 q = instanceMatrix[3].xz;
        float hgt = length(instanceMatrix[1].xyz), t = position.y;
        float gust = 0.55 + 0.45 * sin(dot(q, vec2(0.11, 0.07)) - uReedTime * 0.9);
        float s = sin(uReedTime * 1.7 + dot(q, vec2(1.3, 2.1))) * 0.6 + sin(uReedTime * 3.9 + dot(q, vec2(3.7, 1.9)) + position.x * 5.0) * 0.25;
        float bend = hgt * t * t * uReedWind * (0.10 * gust + 0.045 * s);
        mvPosition.xz += vec2(0.8, 0.6) * bend;
        mvPosition.y -= 0.35 * bend * t;
        // the end of the range: the clumps sink
        mvPosition.y -= hgt * 1.05 * smoothstep(${(FAR - FADE).toFixed(1)}, ${FAR.toFixed(1)}, distance(q, cameraPosition.xz));
        vReedSeed = floor(fract(dot(q, vec2(0.37, 0.73))) * 97.0);
      }
      mvPosition = modelViewMatrix * mvPosition;
      gl_Position = projectionMatrix * mvPosition;`);
    shader.fragmentShader = 'varying float vReedSeed;\n' + shader.fragmentShader
      .replace('#include <alphatest_fragment>', /* glsl */ `
      {
        // the picture has the straw over black (premultiplied). Where a stalk is thinner than a pixel the threshold is
        // random for each cell of the picture: a far clump thins out, it does not become a solid card
        diffuseColor.rgb /= max(texture2D(map, vMapUv).a, 0.02);
        vec2 sz = vec2(${TW * N}.0, ${TH}.0), td = fwidth(vMapUv * sz);
        float lod = max(0.0, log2(max(max(td.x, td.y), 1e-6)));
        vec2 cell = floor(vMapUv * sz / exp2(ceil(lod)));
        float h = fract(sin(dot(cell + vReedSeed, vec2(12.9898, 78.233))) * 43758.5453);
        float cut = mix(0.45, 0.12 + 0.8 * h, smoothstep(1.8, 3.4, lod));
        diffuseColor.a = clamp(diffuseColor.a * (1.0 + 0.16 * lod) - cut + 0.5, 0.0, 1.0);
      }
      #include <alphatest_fragment>`)
      // both faces take the light from above
      .replace('#include <normal_fragment_begin>', 'vec3 normal = normalize(vNormal);\nvec3 nonPerturbedNormal = normal;');
  };
  material.customProgramCacheKey = () => 'k16-reed';
  lights.patch(material);

  const geometry = clump();
  const group = new THREE.Group();
  group.name = 'reeds';
  scene.add(group);
  let mesh = null;
  const tiles = new Map();      // key -> { rows: Float32Array(n * 6): x, y, z, height, picture, turn }
  let dirty = false, total = 0;
  const last = new THREE.Vector3(Infinity, 0, 0);
  function room(n) {
    if (mesh && mesh.instanceMatrix.count >= n) return;
    if (mesh) { group.remove(mesh); mesh.geometry.dispose(); mesh.dispose(); }
    const g = geometry.clone(), size = Math.ceil(n / 1024) * 1024;
    g.setAttribute('aReed', new THREE.InstancedBufferAttribute(new Float32Array(size * 2), 2));      // the picture, the tone
    mesh = new THREE.InstancedMesh(g, material, size);
    mesh.name = 'reeds';
    mesh.frustumCulled = false;
    mesh.receiveShadow = true;
    mesh.castShadow = false;
    group.add(mesh);
  }
  const put = (arr, o, x, y, z, h, w, a) => {
    const c = Math.cos(a) * w, s = Math.sin(a) * w;
    arr[o] = c; arr[o + 1] = 0; arr[o + 2] = -s; arr[o + 3] = 0;
    arr[o + 4] = 0; arr[o + 5] = h; arr[o + 6] = 0; arr[o + 7] = 0;
    arr[o + 8] = s; arr[o + 9] = 0; arr[o + 10] = c; arr[o + 11] = 0;
    arr[o + 12] = x; arr[o + 13] = y; arr[o + 14] = z; arr[o + 15] = 1;
  };
  /** The clumps in the range round the camera, the near ones first (the early depth test). */
  function sort() {
    const p = camera.position;
    let n = 0;
    if (total) room(total);
    if (mesh) {
      const a = mesh.instanceMatrix, b = mesh.geometry.attributes.aReed;
      const rings = [0, 25, 70, FAR + STEP];
      for (let k = 0; k + 1 < rings.length; k++) {
        const d0 = rings[k] ** 2, d1 = rings[k + 1] ** 2;
        for (const { rows } of tiles.values()) {
          for (let q = 0; q < rows.length; q += 6) {
            const dx = rows[q] - p.x, dz = rows[q + 2] - p.z, d = dx * dx + dz * dz;
            if (d < d0 || d >= d1) continue;
            const h = rows[q + 3], t = rows[q + 5];
            put(a.array, 16 * n, rows[q], rows[q + 1], rows[q + 2], h * 1.06, (rows[q + 4] >= 2 * VARIANTS ? 1.0 : 0.75) + 0.45 * h, t);
            b.array[2 * n] = rows[q + 4];
            b.array[2 * n + 1] = 0.82 + 0.36 * ((t * 7.3) % 1);
            n++;
          }
        }
      }
      mesh.count = n;
      mesh.visible = n > 0;
      if (n) {
        a.clearUpdateRanges(); a.addUpdateRange(0, 16 * n); a.needsUpdate = true;
        b.clearUpdateRanges(); b.addUpdateRange(0, 2 * n); b.needsUpdate = true;
      }
    }
    last.copy(p);
    dirty = false;
  }

  return {
    /** Graphics option `grass` (main.js): the reeds go with the grass. */
    get enabled() { return group.visible; },
    set enabled(on) { group.visible = !!on; },
    /** The plants of a tile (build_lake.py `rows`): flat x, y, z, height, kind. */
    addTile(key, rows) {
      if (!rows?.length) return;
      const n = rows.length / 5, out = new Float32Array(n * 6);
      for (let k = 0; k < n; k++) {
        const [x, y, z, h, kind] = [rows[5 * k], rows[5 * k + 1], rows[5 * k + 2], rows[5 * k + 3], rows[5 * k + 4]];
        const s = Math.abs(Math.sin(x * 12.9898 + z * 78.233) * 43758.5453) % 1;
        out.set([x, y - 0.03, z, h, kind * VARIANTS + (s < 0.5 ? 0 : 1), s * 6.2832], 6 * k);
      }
      tiles.set(key, { rows: out });
      total += n;
      dirty = true;
    },
    removeTile(key) {
      const t = tiles.get(key);
      if (!t) return;
      tiles.delete(key);
      total -= t.rows.length / 6;
      dirty = true;
    },
    update(dt) {
      if (!tiles.size && !dirty) return;
      time.value += dt;
      wind.value = 0.45 + 0.75 * autumn.state().rain;
      if (dirty || camera.position.distanceToSquared(last) > STEP * STEP) sort();
    },
    /** The warm-up: one clump of each kind in front of `at`, so that the program compiles. */
    warm(at) {
      this.addTile('warm', [0, 1, 2].flatMap((k) => [at.x + 3, at.feet, at.z + k, 1.5, k]));
      sort();
    },
    warmEnd() { this.removeTile('warm'); sort(); },
    /** `plants` (of the loaded tiles), `drawn`, `triangles`. */
    state() {
      const n = mesh?.visible ? mesh.count : 0;
      return { plants: total, drawn: n, triangles: n * geometry.index.count / 3 };
    },
  };
}
