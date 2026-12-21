// The pure parts of the levels of detail (no three.js, no WebAssembly): the cut of the triangles under a cover and
// the level codes of capLevels. lodWorker.js runs them; lod.js is the client on the main thread.

const COVER = 0.03;                 // metres: a surface this far under another surface is under it
const SINK = 0.002;                 // metres: the ray starts this far below the surface (2 surfaces can touch)
const OWN = 0.001;                  // metres: a layer of the same mesh is a cover from this far above the vertex
const cellOf = (v) => Math.floor(v / COVER) + 512;
const keyOf = (x, y, z) => x + (y << 10) + (z << 20);

// The triangles of a cover in cells of COVER metres: `cells` has for each cell the places of its triangles in `index`.
export function gridOf({ p, index }) {
  const cells = new Map();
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
  return { p, index, cells };
}

// The ray from (ox, oy, oz) along the unit vector (dx, dy, dz) meets the back of the triangle at `t` of the grid, from
// `from` to `len` metres. Only the back: a surface that looks at the ray (the side of the body at the arm) is no cover.
export function meets({ p, index }, t, ox, oy, oz, dx, dy, dz, from, len) {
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
 * The triangles of `part.index` that are not under one of the `grids` (gridOf of the covers, with their `key`: parts
 * of the same model, in the same frame; the part itself can be one: a mesh with 2 layers). A triangle is under a
 * cover when the ray of COVER metres from each of its 3 vertices, along the normal, meets the back of the cover. For
 * the far levels of a body under clothes: 2 surfaces that are some millimetres apart cut through each other when
 * each one is made simpler by itself. `part` = { key, rp, rn (positions and normals as getX/Y/Z give them), index }.
 * It returns `{ index, lock }`: `lock` has 1 for each vertex of a triangle that stays and is partly under a cover
 * (the strip at the edge of the cover: the simplifier must not move it), or is `null`.
 */
export function uncoveredArrays(part, grids) {
  const { rp, rn, index } = part, count = rp.length / 3;
  const len = COVER + SINK;
  const state = new Uint8Array(count);      // 1 = under a cover, 2 = free
  const under = (i) => {
    if (state[i]) return state[i] === 1;
    const dx = rn[3 * i], dy = rn[3 * i + 1], dz = rn[3 * i + 2];
    const ox = rp[3 * i] - dx * SINK, oy = rp[3 * i + 1] - dy * SINK, oz = rp[3 * i + 2] - dz * SINK;
    const ex = ox + dx * len, ey = oy + dy * len, ez = oz + dz * len;
    const x1 = cellOf(Math.max(ox, ex)), y1 = cellOf(Math.max(oy, ey)), z1 = cellOf(Math.max(oz, ez));
    for (const grid of grids) {
      const from = grid.key === part.key ? SINK + OWN : 0;       // not the surface of the vertex itself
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
  const out = new index.constructor(index.length), lock = new Uint8Array(count);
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


/** The level arrays of capLevels as codes: a TypedArray (new), -1 (the input index), or k (the same as level k). */
export function capIndices(index, positions, caps, far, lock, flags, simplify) {
  const out = [];
  let cur = index, made = null, madeAt = -1;
  caps.forEach((e, n) => {
    if (n === 1 && far) cur = far;
    if (e > 0) cur = simplify(cur, positions, 0, e, flags, lock);
    if (cur !== made) { made = cur; madeAt = n; out.push(cur === index ? -1 : cur); }
    else out.push(madeAt);
  });
  return out;
}
