// The plan of a house for the wall holes and the collapse (destruction.js), in the frame of the house (houses.js).
// Houses 16 and 20 have the plan '16', house 18 has the plan '18'. A plan gives:
//
// - `out`: the rectangles [x0, z0, x1, z1] of the outer wall faces (the footprint is their union);
// - `stairs`: the stair halls inside their walls (nothing is cut there), `keeps`: the same a little wider (the
//   horizontal faces there are cut as slabs), `planes`: the heights of the slab faces (floors and ceilings);
// - `ground`: the street level of the house (the yard round it is level there), `footing`: the lower end of its
//   basement walls. All heights of a plan are heights in the frame of the house (game height - `houses[h].y`);
// - `yFloor`: below it the horizontal faces in the house lie on the ground (never cut), `yOut`: the horizontal faces
//   outside the walls are cut only above it (not the porches and pads);
// - the cells of the static model: `levels` (names in the node names), `blockAt`, `levelAt`, `cellAt`;
// - the collapse: `blocks` (rectangle, middle, long axis, place in the row), `storeys` (rest bottom, height, crushed
//   height of each storey above the basement);
// - `walls`, `slabs`, `balconies` for the liners, the rebar and the balconies that break off;
// - `field`: the box of the hole field (0.25 m cells);
// - `heap`: the rectangle [x0, z0, width, depth] of the rubble heap mesh, `scatter`: [x0, z0, width, depth, count] of
//   the chunks on it; `brick`: the name of the brick material of the liners; `drive`: the drive in front of the house
//   (the soil under it has asphalt on crushed stone).
//
// The rules `keepHorizontal`, `inStair`, `slabCuttable` and `inside` have twins in GLSL (`planGlsl`: the same numbers
// as constants in the shader). They must give the same result: else the player collides with walls that are not
// visible, or walks through walls that are visible.

const inRects = (rects, x, z, pad = 0) => {
  for (const r of rects) if (x > r[0] - pad && x < r[2] + pad && z > r[1] - pad && z < r[3] + pad) return true;
  return false;
};
const boundsOf = (rects) => [Math.min(...rects.map((r) => r[0])), Math.min(...rects.map((r) => r[1])), Math.max(...rects.map((r) => r[2])), Math.max(...rects.map((r) => r[3]))];
const wallOf = ([x0, z0, x1, z1, t], yb, yt, cell) => {
  const len = Math.hypot(x1 - x0, z1 - z0);
  if (len < 0.02) return null;
  const ux = (x1 - x0) / len, uz = (z1 - z0) / len;
  return { x0, z0, ux, uz, nx: -uz, nz: ux, len, t, yb, yt, cell, brick: t >= 0.14 };
};

// what all plans share
function finish(p) {
  p.bounds = boundsOf(p.out);
  p.nLevels = p.levels.length;
  p.cells = p.blocks.length * p.nLevels;
  p.cellAt = (x, y, z) => p.blockAt(x, z) * p.nLevels + p.levelAt(y);
  /** Inside the outer wall faces, `pad` m wider. GLSL: k16dIn. */
  p.inside = (x, z, pad = 0) => inRects(p.out, x, z, pad);
  /** Horizontal faces that are cut like slabs (only deep in a hole), not like walls. GLSL: k16dKeep. */
  p.keepHorizontal = (x, y, z) => {
    if (!inRects(p.out, x, z, 0.01) || y < p.yFloor) return true;
    for (const c of p.planes) if (Math.abs(y - c) < 0.03) return true;
    return inRects(p.keeps, x, z);
  };
  /** Inside the walls of a stair hall (flights, landings, rails): nothing is cut. GLSL: k16dStair. */
  p.inStair = (x, z) => inRects(p.stairs, x, z);
  /** The slab-like faces that a deep hole cuts. GLSL: k16dSlab. */
  p.slabCuttable = (x, y, z) => (inRects(p.out, x, z, 0.01) ? y > p.yFloor : y > p.yOut);
  p.storeyAt = (y) => {
    let j = -1;
    for (const y0 of p.storeys.y0) if (y >= y0) j++;
    return Math.max(0, j);
  };
  return p;
}

/** The plan of houses 16 and 20 (`meta` = k16_meta.json). */
export function plan16(meta) {
  const LEVELS = ['B1', 'F1', 'F2', 'F3', 'F4', 'F5', 'AT'];
  const FH = 2.8, SLAB = 0.22, DEPTH = 9.8;      // build_k16.py FH, SLAB
  const walls = [];
  for (const [lvl, L] of Object.entries(meta.levels)) {
    const li = LEVELS.indexOf(lvl);
    if (li < 0) continue;
    const yt = lvl === 'B1' ? -0.22 : lvl === 'AT' ? 15.2 : L.z + 2.58;
    for (const w of L.walls) {
      const sec = Math.min(3, Math.max(0, Math.floor((w[0] + w[2]) / 2 / 16)));
      const wall = wallOf(w, L.z, yt, sec * LEVELS.length + li);
      if (wall) walls.push(wall);
    }
  }
  const slabs = [];
  for (const lvl of LEVELS.slice(1)) {
    const y = meta.levels[lvl]?.z;
    if (y !== undefined) slabs.push({ x0: 0, x1: 64, z0: 0, z1: DEPTH, yt: y, yb: y - SLAB, stair: true });
  }
  const tops = [0, 1, 2, 3, 4, 5, 6].map((i) => i * FH);
  return finish({
    key: '16',
    out: [[-0.15, -0.15, 64.15, DEPTH + 0.15]],
    stairs: [0, 1, 2, 3].map((i) => [16 * i + 6.5, 0.16, 16 * i + 9.5, 4.82]),
    keeps: [0, 1, 2, 3].map((i) => [16 * i + 6.35, -1, 16 * i + 9.65, 4.95]),
    planes: [...tops, ...tops.map((y) => y - SLAB)],
    yFloor: -2.35,
    yOut: -0.5,
    levels: LEVELS,
    blockAt: (x) => Math.min(3, Math.max(0, Math.floor(x / 16))),
    levelAt: (y) => (y < -0.3 ? 0 : Math.min(6, Math.floor((y + 0.3) / FH) + 1)),
    blocks: [0, 1, 2, 3].map((i) => ({ x0: 16 * i, z0: 0, x1: 16 * i + 16, z1: DEPTH, cx: 16 * i + 8, cz: DEPTH / 2, long: 'x', pos: i })),
    storeys: { y0: [0, FH, 2 * FH, 3 * FH, 4 * FH, 14.0], h: [FH, FH, FH, FH, FH, 1.61], crushed: [0.46, 0.44, 0.44, 0.42, 0.42, 0.4] },
    walls,
    slabs,
    balconies: meta.balconies ?? [],
    field: { min: [-2, -3.5, -3], n: [272, 84, 64] },      // 68 x 21 x 16 m: the house with its balconies, porches and roof
    ground: -0.96,
    footing: -2.65,
    heap: [-6, -7, 76, 24],
    scatter: [-4, -4.5, 72, 19, 700],
    brick: 'k16_brick',
    drive: [-12, -11.75, 76, -5.75],
    /** A player at this point falls with the house (the house and its balconies). */
    ride: (x, z) => x > -0.3 && x < 64.3 && z > -1.4 && z < 11.2,
    /** The street in front of the entrance next to (x, z): [x, z, yaw], the player looks at the house. */
    street: (x) => [8 + 16 * Math.min(3, Math.max(0, Math.floor(x / 16))), -9, Math.PI],
  });
}

/** The plan of house 18 (`k` = `k18` of k16_meta.json, build_k18.py `meta`). Its frame is the game frame. */
export function plan18(k) {
  const LEVELS = ['B1', 'F1', 'F2', 'F3', 'RF'];
  const names = Object.keys(k.blocks);                      // B1..B5
  const [wingZ, wingX] = k.cells.wing, rows = k.cells.rows;
  const blockAt = (x, z) => (z < wingZ && x > wingX ? 4 : z < rows[0] ? 0 : z < rows[1] ? 1 : z < rows[2] ? 2 : 3);
  const cellY = k.cells.y;                                  // level boundaries of the cells: B1 | F1 | F2 | F3 | RF
  const walls = [];
  for (const [li, lvl] of ['B1', 'F1', 'F2', 'F3'].entries()) {
    for (const w of k.levels[lvl].walls) {
      const wall = wallOf(w, k.floors[lvl], k.ceil[lvl], blockAt((w[0] + w[2]) / 2, (w[1] + w[3]) / 2) * LEVELS.length + li);
      if (wall) walls.push(wall);
    }
  }
  // floor slabs: from the ceiling below to the floor; the roof slab; the loggia slabs (14 cm, 2 cm below the floor)
  const tops = [['F1', k.floors.F1, k.ceil.B1], ['F2', k.floors.F2, k.ceil.F1], ['F3', k.floors.F3, k.ceil.F2], ['RF', k.roof, k.ceil.F3]];
  const slabs = [];
  for (const [lvl, yt, yb] of tops) {
    // the rectangles overlap: `skip` = the rectangles before this one (their liners and rods are there already)
    k.boxes.forEach(([x0, z0, x1, z1], i) => slabs.push({ x0, x1, z0, z1, yt, yb, stair: true, skip: k.boxes.slice(0, i) }));
    for (const [x0, z0, x1, z1] of k.loggias) slabs.push(lvl === 'RF' ? { x0, x1, z0, z1, yt, yb, stair: false } : { x0, x1, z0, z1, yt: yt - 0.02, yb: yt - 0.16, stair: false });
  }
  const b = boundsOf([...k.boxes, ...k.loggias]);
  const ground = k.entry - 0.3;                             // the street is 0.3 m below the entrance level (sheet AR-6)
  const min = [Math.floor(b[0]) - 3, Math.floor((k.floors.B1 - 1.1) * 4) / 4, Math.floor(b[1]) - 3];
  // 5 cm inside the rectangles of the meta: the faces of the walls round a stair hall are 2 cm inside them, and a
  // face on the edge of a rule is cut in the picture and not in the collision (or the other way)
  const stairs = k.stairs.map(([x0, z0, x1, z1]) => [x0 + 0.05, z0 + 0.05, x1 - 0.05, z1 - 0.05]);
  const y0 = [...cellY];
  const blocks = names.map((name, i) => {
    const [x0, z0, x1, z1] = k.blocks[name];
    // the row B1..B4 goes along z, the wing B5 stands before B1
    return { x0, z0, x1, z1, cx: (x0 + x1) / 2, cz: (z0 + z1) / 2, long: x1 - x0 > z1 - z0 ? 'x' : 'z', pos: i === 4 ? -1 : i };
  });
  return finish({
    key: '18',
    out: k.boxes,
    stairs,
    keeps: k.stairs.map(([x0, z0, x1, z1]) => [x0 - 0.3, z0 - 0.3, x1 + 0.3, z1 + 0.3]),
    planes: [k.floors.F1, k.floors.F2, k.floors.F3, k.roof, k.ceil.B1, k.ceil.F1, k.ceil.F2, k.ceil.F3],
    yFloor: k.floors.B1 + 0.05,
    yOut: k.entry + 0.16,
    levels: LEVELS,
    blockAt,
    levelAt: (y) => {
      let l = 0;
      for (const c of cellY) if (y >= c - 0.07) l++;
      return l;
    },
    blocks,
    storeys: { y0, h: [y0[1] - y0[0], y0[2] - y0[1], y0[3] - y0[2], k.top - y0[3]], crushed: [0.46, 0.44, 0.44, 0.3] },
    walls,
    slabs,
    balconies: [],
    field: { min, n: [Math.ceil((b[2] + 3 - min[0]) / 0.25), 56, Math.ceil((b[3] + 3 - min[2]) / 0.25)] },
    ground,
    footing: k.floors.B1 - 0.25,
    heap: [min[0] - 3, min[2] - 4, Math.ceil(b[2] - min[0]) + 9, Math.ceil(b[3] - min[2]) + 11],
    scatter: [b[0] - 4, b[1] - 4.5, b[2] - b[0] + 8, b[3] - b[1] + 9, 900],
    brick: 'k16_k18_brick',
    drive: null,
    ride: (x, z) => inRects(k.boxes, x, z, 0.3) || inRects(k.loggias, x, z, 0.1),
    // B1..B4: the street doors look to -x; the wing B5: to -z
    street: (x, z) => {
      const i = blockAt(x, z), [x0, z0, x1, z1] = k.stairs[i];
      return i === 4 ? [(x0 + x1) / 2, blocks[4].z0 - 9, Math.PI] : [blocks[i].x0 - 9, (z0 + z1) / 2, -Math.PI / 2];
    },
  });
}

const f = (v) => v.toFixed(4);
const rectsGlsl = (rects, pad) => rects.map(([x0, z0, x1, z1]) => (pad
  ? `(q.x > ${f(x0)} - pad && q.x < ${f(x1)} + pad && q.y > ${f(z0)} - pad && q.y < ${f(z1)} + pad)`
  : `(q.x > ${f(x0)} && q.x < ${f(x1)} && q.y > ${f(z0)} && q.y < ${f(z1)})`)).join('\n    || ');

/** The rules of a plan in GLSL: the twins of `inside`, `keepHorizontal`, `inStair`, `slabCuttable`. */
export function planGlsl(p) {
  return /* glsl */ `
// inside the outer wall faces of the house, 'pad' m wider
bool k16dIn(vec2 q, float pad) {
  return ${rectsGlsl(p.out, true)};
}
bool k16dKeepZone(vec2 q) {
  return ${rectsGlsl(p.keeps, false)};
}
// Horizontal surfaces cut like slabs (only deep in a hole): floors and ceilings (slab planes), the stair halls,
// everything outside the walls of the house. Sills, wall tops and lintels inside the house are cut like walls.
bool k16dKeep(vec3 p) {
  if (!k16dIn(p.xz, 0.01) || p.y < ${f(p.yFloor)}) return true;
  if (${p.planes.map((c) => `abs(p.y - ${f(c)}) < 0.03`).join(' || ')}) return true;
  return k16dKeepZone(p.xz);
}
// Inside the walls of a stair hall nothing is cut: the flights, landings and rails stay usable.
bool k16dStair(vec3 p) {
  vec2 q = p.xz;
  return ${rectsGlsl(p.stairs, false)};
}
// Slab-like faces that a deep hole cuts: not the basement floor on the ground, not the porches and pads outside.
bool k16dSlab(vec3 p) {
  return k16dIn(p.xz, 0.01) ? p.y > ${f(p.yFloor)} : p.y > ${f(p.yOut)};
}
// outside the house, 3 cm off its outer wall faces: the low faces there go where the ground changed (terrain.js)
bool k16tOutside(vec3 p) { return !k16dIn(p.xz, 0.03); }
`;
}
