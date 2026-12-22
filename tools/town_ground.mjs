// The ground, the trees and the poles of published tiles of the territory, for the builders of the detail layer
// (blender/build_detail.py, blender/detail_street.py). The published tile is the only source of heights: the raw
// scan and the height grid are not in git, and the new road surface must meet the vertices that the game draws.
//
//   bun tools/town_ground.mjs [--force] 14,6 [13,6 ...]
//
// Writes into ../.street/tiles/ (outside git): t_<i>_<j>.glb as served, and g_<i>_<j>.json:
//   meshes  [{material, pos, nor, col, idx}] of solid__W_<i>_<j>_ground, one per material, triangle order as in the file
//   trees   [[kind, x, y, z, yaw, scale]]    (kind = index in web/public/trees/trees.json `kinds`)
//   inst    {pole, sign, barrier: [[x, y, z, yaw]]}
//   rails   [{pts, s0, width}]
//   decks   [[[x, z] x 3]] the triangles of the bridge slabs (the road there is not the ground)
//   houses  {bid: {ymin, ymax}} of the placeholder houses
//   tile    {x0, z0, size},  version of the tiles
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const OUT = join(ROOT, '..', '.street', 'tiles');
// the packages of a worktree without `bun install`: those of the main checkout next to it
const LIBS = 'web/node_modules/three/examples/jsm/libs/meshopt_decoder.module.js';
const lib = [ROOT, join(ROOT, '..', 'kalkune-16')].map((r) => join(r, LIBS)).find(existsSync);
if (!lib) throw new Error(`${LIBS} not found: run bun install in web/`);
const { MeshoptDecoder } = await import(lib);
await MeshoptDecoder.ready;

const META = JSON.parse(readFileSync(join(ROOT, 'web', 'public', 'town_meta.json'), 'utf8'));
const COMPONENT = { 5120: [Int8Array, 'getInt8'], 5121: [Uint8Array, 'getUint8'], 5122: [Int16Array, 'getInt16'], 5123: [Uint16Array, 'getUint16'], 5125: [Uint32Array, 'getUint32'], 5126: [Float32Array, 'getFloat32'] };
const SIZE = { SCALAR: 1, VEC2: 2, VEC3: 3, VEC4: 4 };

/** {json, view(k)}: the JSON of a GLB and its decoded buffer views. */
function parse(bytes) {
  const dv = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  if (dv.getUint32(0, true) !== 0x46546c67) throw new Error('not a GLB');
  let json = null, bin = null;
  for (let off = 12; off < bytes.byteLength;) {
    const len = dv.getUint32(off, true), type = dv.getUint32(off + 4, true), data = bytes.subarray(off + 8, off + 8 + len);
    if (type === 0x4e4f534a) json = JSON.parse(new TextDecoder().decode(data));
    else if (type === 0x004e4942) bin = data;
    off += 8 + len;
  }
  const cache = new Map();
  const view = (k) => {
    if (cache.has(k)) return cache.get(k);
    const bv = json.bufferViews[k], ext = bv.extensions?.EXT_meshopt_compression;
    let r;
    if (ext) {
      const data = new Uint8Array(ext.count * ext.byteStride);
      const at = ext.byteOffset ?? 0;
      MeshoptDecoder.decodeGltfBuffer(data, ext.count, ext.byteStride, bin.subarray(at, at + ext.byteLength), ext.mode, ext.filter);
      r = { data, stride: ext.byteStride };
    } else r = { data: bin.subarray(bv.byteOffset ?? 0, (bv.byteOffset ?? 0) + bv.byteLength), stride: bv.byteStride ?? 0 };
    cache.set(k, r);
    return r;
  };
  return { json, view };
}

/** The values of an accessor; `norm`: normalized integers become 0..1. */
function accessor({ json, view }, index, norm = false) {
  const a = json.accessors[index], [T, get] = COMPONENT[a.componentType], n = SIZE[a.type];
  const out = new (norm ? Float64Array : T)(a.count * n);
  if (a.bufferView === undefined) return out;
  const { data, stride } = view(a.bufferView);
  const dv = new DataView(data.buffer, data.byteOffset, data.byteLength);
  const step = stride || n * T.BYTES_PER_ELEMENT, base = a.byteOffset ?? 0;
  const scale = norm && T !== Float32Array ? 1 / (2 ** (8 * T.BYTES_PER_ELEMENT) - 1) : 1;
  for (let i = 0; i < a.count; i++) for (let k = 0; k < n; k++) out[i * n + k] = dv[get](base + i * step + k * T.BYTES_PER_ELEMENT, true) * scale;
  return out;
}

const plain = (n) => !n.matrix && !n.translation && !n.rotation && !n.scale;

function extract(glb, i, j) {
  const { json } = glb;
  const meshes = [], houses = {}, decks = [];
  let extras = {};
  for (const node of json.nodes) {
    if (node.name === 'town_extras') extras = JSON.parse(node.extras?.json ?? '{}');
    if (node.mesh === undefined) continue;
    const ground = node.name === `solid__W_${i}_${j}_ground`, house = /_(houses|dachas)$/.test(node.name), deck = node.name.endsWith('_decks');
    if (!ground && !house && !deck) continue;
    if (!plain(node)) throw new Error(`${node.name}: the node has a transform`);
    for (const p of json.meshes[node.mesh].primitives) {
      const pos = accessor(glb, p.attributes.POSITION);
      if (ground) {
        const c = accessor(glb, p.attributes.COLOR_0, true), n = SIZE[json.accessors[p.attributes.COLOR_0].type];
        // the distance to the border of two surfaces / 2 m (build_town.py); the blue channel (mown lots) has no use here
        const col = Array.from({ length: pos.length / 3 }, (_, k) => Math.round(c[k * n] * 1e4) / 1e4);
        const nor = Array.from(accessor(glb, p.attributes.NORMAL), (v) => Math.round(v * 1e4) / 1e4);
        meshes.push({ material: json.materials[p.material].name, pos: Array.from(pos), nor, col, idx: Array.from(accessor(glb, p.indices)) });
      } else if (deck) {
        const idx = accessor(glb, p.indices);
        for (let t = 0; t < idx.length; t += 3) decks.push([0, 1, 2].map((k) => [pos[idx[t + k] * 3], pos[idx[t + k] * 3 + 2]]));
      } else if (p.attributes._FEATURE_ID_0 !== undefined) {
        const fid = accessor(glb, p.attributes._FEATURE_ID_0);
        for (let k = 0; k < fid.length; k++) {
          const h = (houses[Math.round(fid[k])] ??= { ymin: Infinity, ymax: -Infinity }), y = pos[k * 3 + 1];
          h.ymin = Math.min(h.ymin, y);
          h.ymax = Math.max(h.ymax, y);
        }
      }
    }
  }
  const T = META.tiles;
  return {
    version: META.version, tile: { x0: T.x0 + T.size * i, z0: T.z0 + T.size * j, size: T.size },
    meshes, houses, trees: extras.trees ?? [], inst: extras.inst ?? {}, rails: extras.rails ?? [], decks,
  };
}

const args = process.argv.slice(2);
const force = args.includes('--force');
const tiles = args.filter((a) => a !== '--force').flatMap((a) => a.split(';')).filter(Boolean).map((a) => a.split(',').map(Number));
if (!tiles.length || tiles.some((t) => t.length !== 2 || t.some(Number.isNaN))) {
  console.error('usage: bun tools/town_ground.mjs [--force] i,j [i,j ...]');
  process.exit(2);
}
mkdirSync(OUT, { recursive: true });
for (const [i, j] of tiles) {
  const src = join(OUT, `t_${i}_${j}.glb`), dst = join(OUT, `g_${i}_${j}.json`);
  if (!force && existsSync(dst) && existsSync(src) && JSON.parse(readFileSync(dst, 'utf8')).version === META.version) {
    console.log(`tile ${i} ${j}: up to date`);
    continue;
  }
  const url = `${META.base}/${META.version}/t_${i}_${j}.glb`;
  const res = await fetch(url);
  if (!res.ok) throw new Error(`${url}: ${res.status}`);
  const bytes = new Uint8Array(await res.arrayBuffer());
  const g = extract(parse(bytes), i, j);
  if (!g.meshes.length) throw new Error(`tile ${i} ${j}: no ground mesh`);
  writeFileSync(src, bytes);
  writeFileSync(dst, JSON.stringify(g));
  console.log(`tile ${i} ${j}: ${g.meshes.map((m) => `${m.material} ${m.idx.length / 3}`).join(', ')} triangles, ${g.trees.length} trees, ${Object.keys(g.houses).length} houses`);
}
