// The plan of a house for the wall holes (destruction.js), in the frame of the house (houses.js).
// Houses 16 and 20 have the plan '16', house 18 has the plan '18', house 14 has the plan '14', the water tower has
// the plan 'WT', house 22 has the plan '22', the garages have
// the plan 'G' (turned rows with rules of their own, see `planG`). A plan gives:
//
// - `out`: the rectangles [x0, z0, x1, z1] of the outer wall faces (the footprint is their union);
// - `stairs`: the stair halls inside their walls (nothing is cut there), `keeps`: the same a little wider (the
//   horizontal faces there are cut as slabs), `planes`: the heights of the slab faces (floors and ceilings). A
//   rectangle of `stairs` or `keeps` with a 5th number ends below that height (the flight to the basement of
//   house 14: the flats above it are cut as each other room);
// - `ground`: the street level of the house (the yard round it is level there), `footing`: the lower end of its
//   basement walls. All heights of a plan are heights in the frame of the house (game height - `houses[h].y`);
// - `yFloor`: below it the horizontal faces in the house lie on the ground (never cut), `yOut`: the horizontal faces
//   outside the walls are cut only above it (not the porches and pads);
// - the cells of the static model: `levels` (names in the node names), `nBlocks` (the number of blocks), `blockAt`,
//   `levelAt`, `cellAt`;
// - `walls`, `slabs`, `balconies` for the liners, the rebar and the balconies that break off;
// - `field`: the box of the hole field (`cell` = the size of its cells, 0.25 m if not given);
// - optional: `slabCut` = how deep a hole cuts its slabs (else `SLAB_CUT` of destruction.js), `slab` = the name of the
//   material of the broken slab edges (else concrete), `rebar: false` = no rods in the walls and slabs;
// - `brick`: the name of the brick material of the liners; `brickShare` (optional, 1 if not given): the part of the
//   debris of a blast in the colour of broken brick; `drive`: the drive in front of the house (the soil under it has
//   asphalt on crushed stone).
//
// The rules `keepHorizontal`, `inStair`, `slabCuttable` and `inside` have twins in GLSL (`planGlsl`: the same numbers
// as constants in the shader). They must give the same result: else the player collides with walls that are not
// visible, or walks through walls that are visible.

const inRects = (rects, x, z, pad = 0) => {
  for (const r of rects) if (x > r[0] - pad && x < r[2] + pad && z > r[1] - pad && z < r[3] + pad) return true;
  return false;
};
// in a rectangle [x0, z0, x1, z1] or, with a top, [x0, z0, x1, z1, y1] below that height
const inHalls = (rects, x, y, z) => {
  for (const r of rects) if (x > r[0] && x < r[2] && z > r[1] && z < r[3] && (r.length < 5 || y < r[4])) return true;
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
  p.cells = p.nBlocks * p.nLevels;
  p.cellAt = (x, y, z) => p.blockAt(x, z) * p.nLevels + p.levelAt(y);
  /** Inside the outer wall faces, `pad` m wider. GLSL: k16dIn. */
  p.inside = (x, z, pad = 0) => inRects(p.out, x, z, pad);
  /** Horizontal faces that are cut like slabs (only deep in a hole), not like walls. GLSL: k16dKeep. */
  p.keepHorizontal = (x, y, z) => {
    if (!inRects(p.out, x, z, 0.01) || y < p.yFloor) return true;
    for (const c of p.planes) if (Math.abs(y - c) < 0.03) return true;
    return inHalls(p.keeps, x, y, z);
  };
  /** Inside the walls of a stair hall (flights, landings, rails): nothing is cut. GLSL: k16dStair. */
  p.inStair = (x, y, z) => inHalls(p.stairs, x, y, z);
  /** The slab-like faces that a deep hole cuts. GLSL: k16dSlab. */
  p.slabCuttable = (x, y, z) => (inRects(p.out, x, z, 0.01) ? y > p.yFloor : y > p.yOut);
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
    nBlocks: 4,
    walls,
    slabs,
    balconies: meta.balconies ?? [],
    field: { min: [-2, -3.5, -3], n: [272, 84, 64] },      // 68 x 21 x 16 m: the house with its balconies, porches and roof
    ground: -0.96,
    footing: -2.65,
    brick: 'k16_brick',
    drive: [-12, -11.75, 76, -5.75],
  });
}

/** The plan of house 18 (`k` = `k18` of k16_meta.json, build_k18.py `meta`). Its frame is the game frame. */
export function plan18(k) {
  const LEVELS = ['B1', 'F1', 'F2', 'F3', 'RF'];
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
    nBlocks: Object.keys(k.blocks).length,      // B1..B5
    walls,
    slabs,
    balconies: [],
    field: { min, n: [Math.ceil((b[2] + 3 - min[0]) / 0.25), 56, Math.ceil((b[3] + 3 - min[2]) / 0.25)] },
    ground,
    footing: k.floors.B1 - 0.25,
    brick: 'k16_k18_brick',
    drive: null,
  });
}

/**
 * The plan of house 14 (`k` = `k14` of k16_meta.json, build_k14.py `meta`). Its frame is the game frame. The house
 * has 3 sections in a row along z (blocks S1..S3, cells J1..J3), each with a stair tower in front of the entrance
 * facade (to -x), a basement, 5 floors and a cold attic under a flat roof. It has no balconies.
 */
export function plan14(k) {
  const LEVELS = k.cells.levels;                            // B1 F1 F2 F3 F4 F5 AT
  const rows = k.cells.rows, cellY = k.cells.y;             // level boundaries of the cells: B1 | F1 | ... | F5 | AT
  const blockAt = (x, z) => (z < rows[0] ? 0 : z < rows[1] ? 1 : 2);
  const body = k.boxes[0];
  const tops = [...cellY.slice(1), k.top];                  // the top of each storey above the basement
  const walls = [];
  // the walls of the body are concrete panels: no brick in a hole
  for (const [li, lvl] of LEVELS.entries()) {
    for (const w of k.levels[lvl].walls) {
      const wall = wallOf(w, k.floors[lvl], k.ceil[lvl], blockAt((w[0] + w[2]) / 2, (w[1] + w[3]) / 2) * LEVELS.length + li);
      if (wall) walls.push({ ...wall, brick: false });
    }
  }
  // The brick walls of each tower (they are not in `levels`): the front of the refuse chamber and the 2 sides. One part
  // for each level of the cells; the walls start 0.5 m below the ground (build_k14.py `build_stair`).
  k.towers.forEach((lines, i) => {
    for (const li of LEVELS.keys()) {
      for (const w of lines) walls.push({ ...wallOf(w, li ? cellY[li - 1] : k.ground - 0.5, li ? tops[li - 1] : cellY[0], i * LEVELS.length + li), brick: true });
    }
  });
  // The slabs of the body: under each floor, from the ceiling below to the floor; under the attic; the roof slab on
  // the attic walls. A tower has no slab outside its stair hall.
  const slabs = [];
  LEVELS.forEach((lvl, i) => {
    const [x0, z0, x1, z1] = body;
    slabs.push({ x0, x1, z0, z1, yt: i < LEVELS.length - 1 ? k.floors[LEVELS[i + 1]] : k.roof, yb: k.ceil[lvl], stair: true });
  });
  const b = boundsOf(k.boxes);
  const min = [Math.floor(b[0]) - 3, Math.floor((k.floors.B1 - 1.1) * 4) / 4, Math.floor(b[1]) - 3];
  // The stair halls, and the flights from the 1st floor down to the basement: these end at the ceiling of the 1st
  // floor (above them are rooms of the middle flats).
  const halls = [...k.stairs.map((r) => [...r]), ...k.wells.map((r) => [...r, k.ceil.F1])];
  return finish({
    key: '14',
    out: k.boxes,
    stairs: halls.map(([x0, z0, x1, z1, ...top]) => [x0 + 0.02, z0 + 0.02, x1 - 0.02, z1 - 0.02, ...top]),
    keeps: halls.map(([x0, z0, x1, z1, ...top]) => [x0 - 0.3, z0 - 0.3, x1 + 0.3, z1 + 0.3, ...top]),
    planes: [...LEVELS.slice(1).map((l) => k.floors[l]), k.roof, ...LEVELS.map((l) => k.ceil[l])],
    yFloor: k.floors.B1 + 0.05,
    yOut: k.ground + 0.3,
    levels: LEVELS,
    blockAt,
    levelAt: (y) => {
      let l = 0;
      for (const c of cellY) if (y >= c - 0.07) l++;
      return l;
    },
    nBlocks: Object.keys(k.blocks).length,      // S1..S3
    walls,
    slabs,
    balconies: [],
    field: { min, n: [Math.ceil((b[2] + 3 - min[0]) / 0.25), Math.ceil((k.top + 1.5 - min[1]) / 0.25), Math.ceil((b[3] + 3 - min[2]) / 0.25)] },
    ground: k.ground,
    footing: k.floors.B1 - 0.25,
    brick: 'k16_k14_brick',
    drive: k.road,
  });
}

/**
 * The quarter at Jubilejas iela and the yards at Kalkūnes iela 10-19 (`parts` of kvartal.js), in the game frame. Only the parts
 * with `cut` (blender/build_yards.py) break; their rules are those of the garages (`planG`): all faces above `cut.floor` are cut as
 * walls, also the floors between the storeys and the roofs. Nothing is cut below it and in the stair halls (`cut.keep`, with the
 * height where they end). The cell code of a vertex carries the height (`baseCode`); the vertices of the other parts have no code.
 */
export function planKV(parts) {
  // the building of a point: the nearest one (an entrance door or a fence stands outside the rectangles)
  const blockAt = (x, z) => {
    let best = 0, d = Infinity;
    parts.forEach((p, i) => {
      const [lx, lz] = p.frame.local(x, z);
      for (const r of p.rects) {
        const e = Math.hypot(Math.max(r[0] - lx, 0, lx - r[2]), Math.max(r[1] - lz, 0, lz - r[3]));
        if (e < d) { d = e; best = i; }
      }
    });
    return best;
  };
  const Y0 = Math.min(...parts.filter((p) => p.cut).map((p) => p.y + p.cut.floor)) - 0.1, PER_M = 0.2, KEEP = 0.02, REACH = 2.2;
  const baseCode = (floor) => (floor - Y0) * PER_M;
  // a rectangle of the frame of a part as a turned row: its corner with the smallest x and the largest y, t = the x axis
  const row = (p, [x0, y0, x1, y1]) => {
    const [x, z] = p.frame.world(x0, y1), tx = Math.cos(p.yaw), tz = -Math.sin(p.yaw), at = [[x0, y0], [x1, y0], [x1, y1], [x0, y1]].map((q) => p.frame.world(...q));
    return { x, z, tx, tz, L: x1 - x0, D: y1 - y0, box: [Math.min(...at.map((q) => q[0])), Math.min(...at.map((q) => q[1])), Math.max(...at.map((q) => q[0])), Math.max(...at.map((q) => q[1]))] };
  };
  const depth = (r, x, z) => {      // GLSL: k16dRow
    const dx = x - r.x, dz = z - r.z, u = dx * r.tx + dz * r.tz, w = dx * r.tz - dz * r.tx;
    return Math.min(u, r.L - u, w, r.D - w);
  };
  const cuts = [], keeps = [], walls = [], slabs = [];
  parts.forEach((p, i) => {
    if (!p.cut) return;
    const base = p.y + p.cut.floor, levels = p.levels;
    cuts.push({ ...row(p, boundsOf(p.rects)), i, base, top: p.y + Math.max(...p.rects.map((r) => r[4])) + 3 });
    for (const k of p.cut.keep) keeps.push({ ...row(p, k), top: p.y + k[4] });
    for (const [x0, y0, x1, y1, t, yb, yt, kind] of p.cut.walls) {
      const wall = wallOf([...p.frame.world(x0, y0), ...p.frame.world(x1, y1), t], p.y + yb, p.y + yt, 2 * i + (levels.length > 1 && yb > levels[1].z - 0.2 ? 1 : 0) + baseCode(base));
      if (wall) walls.push({ ...wall, brick: kind === 1, wood: kind === 2 });
    }
    const [x, z] = [p.x, p.z], tx = Math.cos(p.yaw), tz = -Math.sin(p.yaw);
    for (const [x0, y0, x1, y1, yb, yt] of p.cut.slabs) slabs.push({ x0, x1, z0: -y1, z1: -y0, yt: p.y + yt, yb: p.y + yb, stair: false, frame: { x, z, tx, tz, rise: 0 } });
  });
  const _at = { row: null, depth: 0 };
  const find = (x, z) => {
    _at.depth = -Infinity;
    for (const r of cuts) { const d = depth(r, x, z); if (d > _at.depth) { _at.depth = d; _at.row = r; } }
    return _at;
  };
  const all = [Math.min(...cuts.map((r) => r.box[0])), Math.min(...cuts.map((r) => r.box[1])), Math.max(...cuts.map((r) => r.box[2])), Math.max(...cuts.map((r) => r.box[3]))];
  const cell = 0.5, min = [all[0] - 3, Y0 - 1, all[1] - 3];      // 6 MB, made at the first hole
  const FAR = [[-60, 1000, -59, 1001]];
  const plan = finish({
    key: 'KV', out: FAR, stairs: [], keeps: [], planes: [], yFloor: -100, yOut: 1000, levels: ['L0', 'L1'], blockAt, levelAt: () => 0,
    nBlocks: parts.length, walls, slabs, balconies: [], rebar: false, slabCut: 0,
    field: { min, n: [Math.ceil((all[2] + 3 - min[0]) / cell), Math.ceil((Math.max(...cuts.map((r) => r.top)) - min[1]) / cell), Math.ceil((all[3] + 3 - min[2]) / cell)], cell },
    ground: -100, footing: -101, brick: 'k16_kv_brick_old', wood: 'k16_kv_wood_old', brickShare: 0.4, drive: null,
  });
  // the storey of the export: `cut` of its zone
  plan.cellAt = (x, y, z) => {
    const b = blockAt(x, z), p = parts[b];
    return 2 * b + (p.levels.length > 1 && y - p.y > p.levels[1].z - 0.2 ? 1 : 0);
  };
  /** The cell code of a node `solid__V<part>_L<storey>`: no code (-1) for a part that does not break. */
  plan.codeOf = (name) => {
    const m = /^(solid|deco)__V(\d\d)_L(\d)$/.exec(name);
    return m && parts[+m[2]].cut ? 2 * +m[2] + +m[3] : -1;
  };
  plan.bounds = all;
  plan.inside = (x, z, pad = 0) => find(x, z).depth > -pad;
  plan.near = (x, z, r) => find(x, z).depth > -r - REACH;
  plan.floorAt = (x, z) => { const a = find(x, z); return a.depth > -REACH ? a.row.base : 1000; };
  plan.baseCode = baseCode;
  plan.keepHorizontal = () => false;
  plan.inStair = (x, y, z) => y < plan.floorAt(x, z) + KEEP || keeps.some((r) => y < r.top && depth(r, x, z) > 0);
  plan.partly = (x0, y0, z0, x1, y1, z1) => keeps.some(({ box: b, top }) => y0 < top && x1 > b[0] && x0 < b[2] && z1 > b[1] && z0 < b[3]);
  plan.slabCuttable = () => false;
  plan.vertexHead = 'varying float vK16dBase;';
  plan.vertexCell = `vK16dBase = k16cell < 0.0 ? -1000.0 : ${Y0.toFixed(4)} + fract(k16cell) / ${PER_M.toFixed(4)};`;
  const rowGlsl = (r, q) => `k16dRow(${q} - vec2(${f(r.x)}, ${f(r.z)}), vec2(${r.tx.toFixed(6)}, ${r.tz.toFixed(6)}), vec2(${f(r.L)}, ${f(r.D)}))`;
  plan.glsl = /* glsl */ `
varying float vK16dBase;      // the height below which nothing is cut
float k16dRow(vec2 d, vec2 t, vec2 size) {
  vec2 p = vec2(dot(d, t), d.x * t.y - d.y * t.x), e = min(p, size - p);
  return min(e.x, e.y);
}
bool k16dIn(vec2 q, float pad) {
  return ${most(cuts.map((r) => rowGlsl(r, 'q')))} > -pad;
}
bool k16dKeep(vec3 p) { return false; }
bool k16dStair(vec3 p) {
  float hall = ${most(keeps.map((r) => `min(${rowGlsl(r, 'p.xz')}, ${f(r.top)} - p.y)`))};
  return max(hall, vK16dBase + ${KEEP.toFixed(2)} - p.y) > 0.0;
}
bool k16dSlab(vec3 p) { return false; }
bool k16tOutside(vec3 p) { return !k16dIn(p.xz, 0.03); }
`;
  return plan;
}

/**
 * The plan of the water tower of Randene (`k` = `wt` of k16_meta.json, build_randene.py `meta`), in its frame
 * (houses.js): 3 concrete pylons round the origin with 9 tanks between them and a platform on top (block T1), the
 * equipment booth beside them (block T2). Its heights are above the ground of the tower. A pylon is one thick wall:
 * the liners of a hole show its concrete. Nothing is cut in the shaft of the ladder (`shaft`), as in a stair hall.
 */
export function planWT(k) {
  const LEVELS = k.cells.levels, cellY = k.cells.y;     // G0 | L1 | L2 | L3 | L4
  const booth = k.blocks.T2;
  const blockAt = (x, z) => (inRects([booth], x, z, 0.05) ? 1 : 0);
  const levelAt = (y) => {
    let l = 0;
    for (const c of cellY) if (y >= c - 0.07) l++;
    return l;
  };
  // the walls of the meta in one part for each cell level that they reach
  const walls = [];
  for (const [x0, z0, x1, z1, t, yb, yt] of k.walls) {
    for (let li = 0; li < LEVELS.length; li++) {
      const lo = Math.max(yb, li ? cellY[li - 1] : -Infinity), hi = Math.min(yt, li < cellY.length ? cellY[li] : Infinity);
      if (hi - lo < 0.05) continue;
      const wall = wallOf([x0, z0, x1, z1, t], lo, hi, blockAt((x0 + x1) / 2, (z0 + z1) / 2) * LEVELS.length + li);
      if (wall) walls.push({ ...wall, brick: false });
    }
  }
  const [dx0, dz0, dx1, dz1] = k.deck_rect;
  const slabs = [{ x0: dx0, x1: dx1, z0: dz0, z1: dz1, yt: k.deck, yb: k.deck - k.deck_t, stair: false }];
  const b = boundsOf(k.boxes);
  const min = [Math.floor(b[0]) - 3, -1, Math.floor(b[1]) - 3];
  const [sx0, sz0, sx1, sz1] = k.shaft;
  return finish({
    key: 'WT',
    out: k.boxes,
    stairs: [[sx0 + 0.03, sz0 + 0.03, sx1 - 0.03, sz1 - 0.03]],
    keeps: [[sx0 - 0.25, sz0 - 0.35, sx1 + 0.25, sz1 + 0.35]],
    planes: [k.ladder.Z0, k.deck, k.deck - k.deck_t, k.step, k.floor, k.floor - 0.1],
    yFloor: 0.04,
    yOut: 0.3,
    levels: LEVELS,
    blockAt,
    levelAt,
    nBlocks: 2,      // T1 (the tower), T2 (the booth)
    walls,
    slabs,
    balconies: [],
    field: { min, n: [Math.ceil((b[2] + 3 - min[0]) / 0.25), Math.ceil((k.top + 2.5 - min[1]) / 0.25), Math.ceil((b[3] + 3 - min[2]) / 0.25)] },
    ground: 0,
    footing: -0.6,
    brick: 'k16_wt_concrete',
    brickShare: 0.2,          // the debris is concrete with some rusty steel, not brick
    drive: null,
  });
}

/**
 * The plan of house 22 (`k` = `k22` of k16_meta.json, build_k22.py `meta`). Its frame is the game frame. An L of 2
 * wings: A along x (blocks N1, N2), B along z (N3, N4), and the lower link J between the end of B and the court face
 * of A (N5). Each wing has 2 stair halls with the flight down to the basement under the 1st floor, a basement, 5
 * floors and a low attic under a flat roof. The walls of the meta are the wall boxes of the package with their own
 * heights; the brick ones are of calcium-silicate brick, the others are panels of washed stone or concrete.
 */
export function plan22(k) {
  const LEVELS = k.cells.levels;                            // B1 F1 F2 F3 F4 F5 AT
  const cellY = k.cells.y;                                  // level boundaries of the cells: B1 | F1 | ... | F5 | AT
  const [splitA, splitB, wingA] = k.cells.split;
  const J = k.blocks.N5;
  const blockAt = (x, z) => (x > J[0] && x < J[2] && z > J[1] && z < J[3] ? 4 : z > wingA ? (x > splitA ? 0 : 1) : z < splitB ? 2 : 3);
  const levelAt = (y) => {
    let l = 0;
    for (const c of cellY) if (y >= c - 0.07) l++;
    return l;
  };
  const walls = [];
  for (const [x0, z0, x1, z1, t, yb, yt, brick] of k.walls) {
    const wall = wallOf([x0, z0, x1, z1, t], yb, yt, blockAt((x0 + x1) / 2, (z0 + z1) / 2) * LEVELS.length + levelAt(yb + 0.05));
    if (wall) walls.push({ ...wall, brick: !!brick && t >= 0.14 });
  }
  // the slabs under each floor above the basement, under the attic, and the roofs (J: lower, and no slab at F1: its
  // passage is at the ground)
  const { A, B, J: L } = k.wings, T = k.slab;
  const slabs = [];
  const add = (rects, yt, yb) => rects.forEach(([x0, z0, x1, z1]) => slabs.push({ x0, x1, z0, z1, yt, yb, stair: true }));
  for (const lvl of LEVELS.slice(1)) add(lvl === 'F1' ? [A, B] : [A, B, L], k.floors[lvl], k.floors[lvl] - T);
  add([A, B], k.roof, k.roof - 0.205);
  add([L], k.link_roof, k.link_roof - 0.205);
  const b = boundsOf(k.boxes);
  const min = [Math.floor(b[0]) - 3, Math.floor((k.floors.B1 - 1.1) * 4) / 4, Math.floor(b[1]) - 3];
  const halls = [...k.stairs.map((r) => [...r]), ...k.wells.map((r) => [...r])];
  return finish({
    key: '22',
    out: k.boxes,
    stairs: halls.map(([x0, z0, x1, z1, ...top]) => [x0 + 0.02, z0 + 0.02, x1 - 0.02, z1 - 0.02, ...top]),
    keeps: halls.map(([x0, z0, x1, z1, ...top]) => [x0 - 0.3, z0 - 0.3, x1 + 0.3, z1 + 0.3, ...top]),
    planes: [...LEVELS.slice(1).map((l) => k.floors[l]), ...LEVELS.slice(1).map((l) => k.floors[l] - T), k.roof, k.roof - 0.205, k.link_roof, k.link_roof - 0.205],
    yFloor: k.floors.B1 + 0.05,
    yOut: k.ground + 0.3,
    levels: LEVELS,
    blockAt,
    levelAt,
    nBlocks: Object.keys(k.blocks).length,      // N1..N5
    walls,
    slabs,
    balconies: [],
    field: { min, n: [Math.ceil((b[2] + 3 - min[0]) / 0.25), Math.ceil((k.top + 1.5 - min[1]) / 0.25), Math.ceil((b[3] + 3 - min[2]) / 0.25)] },
    ground: k.ground,
    footing: k.floors.B1 - 0.25,
    brick: 'k16_k22_silicate',
    brickShare: 0.35,         // light silicate brick and stone panels: little of the debris has the colour of red brick
    drive: null,
  });
}

/**
 * The plan of the garages (`gar` of k16_meta.json, build_garages.py `plan`). Its frame is the game frame, but each row is
 * turned: the rules do not use the rectangles of the other plans. `inside` = the turned rectangles of the rows. All
 * faces are cut as walls, also the roofs (sheets on boards): no slab is harder. Nothing is cut below the floor of a box
 * (`inStair`): the floors lie on the ground, and the foot of a wall stays. The floors have a height each: the cell code
 * of a vertex carries it (`baseCode`, `tagCells` in destruction.js), the shader reads it back (`vK16dBase`).
 */
export function planG(gar) {
  const rows = gar.plan.map((r) => ({ x: r.a[0], z: r.a[1], tx: r.t[0], tz: r.t[1], L: r.boxes[r.boxes.length - 1].u[1], D: r.D, block: r.block - 1, eave: r.eave, boxes: r.boxes }));
  const all = rows.flatMap((r) => r.boxes);
  const Y0 = Math.min(...all.map((b) => b.floor)) - 0.1, PER_M = 0.2, KEEP = 0.02;
  // The row and the box at a game point, or the nearest: `depth` > 0 = this far inside the outer faces of the row.
  const _at = { row: rows[0], box: rows[0].boxes[0], depth: 0 };
  function find(x, z) {
    _at.depth = -Infinity;
    let u = 0;
    for (const r of rows) {
      const dx = x - r.x, dz = z - r.z, ru = dx * r.tx + dz * r.tz, w = dx * r.tz - dz * r.tx;
      const d = Math.min(ru, r.L - ru, w, r.D - w);
      if (d > _at.depth) { _at.depth = d; _at.row = r; u = ru; }
    }
    const list = _at.row.boxes;
    let i = 0;
    while (i < list.length - 1 && u > list[i].u[1]) i++;
    _at.box = list[i];
    return _at;
  }
  const baseCode = (floor) => (floor - Y0) * PER_M;
  // the walls (their middle planes) and the roofs, from the row frame
  const walls = [], slabs = [];
  const W = 0.25, BACK = 0.2;      // build_garages.py WALL, BACK
  for (const r of rows) {
    const at = (u, w) => [r.x + r.tx * u + r.tz * w, r.z + r.tz * u - r.tx * w];
    // `rise` = how much the top of the wall goes up for each metre along it
    const add = (u0, w0, u1, w1, t, yb, yt, floor, rise = 0) => {
      const wall = wallOf([...at(u0, w0), ...at(u1, w1), t], yb, yt, r.block + baseCode(floor));
      if (wall) walls.push({ ...wall, brick: true, rise });
    };
    r.boxes.forEach((b, i) => {
      const [u0, u1] = b.u, [d0, d1] = b.d, next = r.boxes[i + 1], rise = (b.top[1] - b.top[0]) / r.D;
      add(u0, W / 2, d0, W / 2, W, b.floor, b.top[0], b.floor);
      add(d1, W / 2, u1, W / 2, W, b.floor, b.top[0], b.floor);
      add(d0, W / 2, d1, W / 2, W, b.head, b.top[0], b.floor);
      add(u0, r.D - BACK / 2, u1, r.D - BACK / 2, BACK, b.floor, b.top[1], b.floor);
      const side = (u, floor, top, up) => add(u, W, u, r.D - BACK, W, floor, top + up * W, floor, up);
      if (i === 0) side(u0 + W / 2, b.floor, b.top[0], rise);
      if (!next) side(u1 - W / 2, b.floor, b.top[0], rise);
      else side(u1, Math.min(b.floor, next.floor), Math.max(b.top[0], next.top[0]), b.top[0] > next.top[0] ? rise : (next.top[1] - next.top[0]) / r.D);
      // the roof over the room, from the boards of the ceiling to the sheets
      const [x, z] = at(0, 0);
      slabs.push({ x0: u0, x1: u1, z0: W, z1: r.D - BACK, yt: b.top[0] + 0.05, yb: b.top[0] - 0.12, stair: false, frame: { x, z, tx: r.tx, tz: r.tz, rise } });
    });
  }
  const corners = rows.flatMap((r) => [[0, 0], [r.L, 0], [0, r.D], [r.L, r.D]].map(([u, w]) => [r.x + r.tx * u + r.tz * w, r.z + r.tz * u - r.tx * w]));
  const xs = corners.map((c) => c[0]), zs = corners.map((c) => c[1]);
  const bounds = [Math.min(...xs), Math.min(...zs), Math.max(...xs), Math.max(...zs)];
  // The field has coarser cells than those of the houses: it covers all rows (4 MB). A cell of 0.4 m moves the edge of
  // a rocket hole by at most 3 cm.
  const cell = 0.4, top = Math.max(...all.flatMap((b) => b.top));
  const min = [bounds[0] - 1.5, Y0 - 1, bounds[1] - 1.5];
  const plan = finish({
    key: 'G',
    // terrain.js and the rule of the nearest house (`nearest`) see no garage: a footprint far away
    out: [[-60, 1000, -59, 1001]],
    stairs: [], keeps: [], planes: [], yFloor: -100, yOut: 1000,
    levels: ['site'],
    blockAt: (x, z) => find(x, z).row.block,
    levelAt: () => 0,
    nBlocks: Math.max(...rows.map((r) => r.block)) + 1,      // Q1..Q8 (Q9 = the yard: never cut)
    walls,
    slabs,
    balconies: [],
    rebar: false,             // brick walls, roofs of boards
    slabCut: 0,
    field: { min, n: [Math.ceil((bounds[2] + 1.5 - min[0]) / cell), Math.ceil((top + 1 - min[1]) / cell), Math.ceil((bounds[3] + 1.5 - min[2]) / cell)], cell },
    ground: -100,
    footing: -101,
    brick: 'k16_gar_brick',
    slab: 'k16_gar_ceil',
    brickShare: 0.3,          // calcium-silicate brick: little of the debris has the colour of red brick
    drive: null,
  });
  plan.bounds = bounds;
  plan.inside = (x, z, pad = 0) => find(x, z).depth > -pad;
  plan.floorAt = (x, z) => find(x, z).box.floor;
  plan.baseCode = baseCode;
  plan.keepHorizontal = () => false;
  plan.inStair = (x, y, z) => y < plan.floorAt(x, z) + KEEP;
  plan.slabCuttable = () => false;
  plan.vertexHead = 'varying float vK16dBase;';
  plan.vertexCell = `vK16dBase = k16cell < 0.0 ? -1000.0 : ${Y0.toFixed(4)} + fract(k16cell) / ${PER_M.toFixed(4)};`;
  plan.glsl = /* glsl */ `
varying float vK16dBase;      // the floor of the box
float k16dRow(vec2 d, vec2 t, vec2 size) {
  vec2 p = vec2(dot(d, t), d.x * t.y - d.y * t.x), e = min(p, size - p);
  return min(e.x, e.y);
}
bool k16dIn(vec2 q, float pad) {
  return ${most(rows.map((r) => `k16dRow(q - vec2(${f(r.x)}, ${f(r.z)}), vec2(${r.tx.toFixed(6)}, ${r.tz.toFixed(6)}), vec2(${f(r.L)}, ${f(r.D)}))`))} > -pad;
}
bool k16dKeep(vec3 p) { return false; }
bool k16dStair(vec3 p) { return p.y < vK16dBase + ${KEEP.toFixed(2)}; }
bool k16dSlab(vec3 p) { return false; }
bool k16tOutside(vec3 p) { return !k16dIn(p.xz, 0.03); }
`;
  return plan;
}

const f = (v) => v.toFixed(4);
// The rectangle tests have no `&&` and `||`: their branches in front of the `discard` of the hole cut (destruction.js)
// made the Metal compiler 10 times slower (seconds for each building material, at its first draw).
// > 0 inside the rectangles: the smallest distance to an edge of a rectangle, the largest one of all rectangles
const least = (a) => a.reduce((u, v) => `min(${u}, ${v})`), most = (a) => a.reduce((u, v) => `max(${u},\n    ${v})`);
// the twin of `inHalls`: `p` = the point
const hallsGlsl = (rects) => most(rects.map(([x0, z0, x1, z1, y1]) => least([`p.x - ${f(x0)}`, `${f(x1)} - p.x`, `p.z - ${f(z0)}`, `${f(z1)} - p.z`, ...(y1 === undefined ? [] : [`${f(y1)} - p.y`])])));
// the twin of `inRects`: `q` = (x, z), `pad`
const rectsGlsl = (rects) => most(rects.map(([x0, z0, x1, z1]) => least([`q.x - (${f(x0)} - pad)`, `${f(x1)} + pad - q.x`, `q.y - (${f(z0)} - pad)`, `${f(z1)} + pad - q.y`])));

/** The rules of a plan in GLSL: the twins of `inside`, `keepHorizontal`, `inStair`, `slabCuttable`. */
export function planGlsl(p) {
  if (p.glsl) return p.glsl;
  return /* glsl */ `
// inside the outer wall faces of the house, 'pad' m wider
bool k16dIn(vec2 q, float pad) {
  return ${rectsGlsl(p.out)} > 0.0;
}
// Horizontal surfaces cut like slabs (only deep in a hole): floors and ceilings (slab planes), the stair halls,
// everything outside the walls of the house. Sills, wall tops and lintels inside the house are cut like walls.
bool k16dKeep(vec3 p) {
  float plane = ${least(p.planes.map((c) => `abs(p.y - ${f(c)})`))};
  float zone = ${hallsGlsl(p.keeps)};
  return any(bvec4(!k16dIn(p.xz, 0.01), p.y < ${f(p.yFloor)}, plane < 0.03, zone > 0.0));
}
// Inside the walls of a stair hall nothing is cut: the flights, landings and rails stay usable.
bool k16dStair(vec3 p) {
  return ${hallsGlsl(p.stairs)} > 0.0;
}
// Slab-like faces that a deep hole cuts: not the basement floor on the ground, not the porches and pads outside.
bool k16dSlab(vec3 p) {
  return p.y > (k16dIn(p.xz, 0.01) ? ${f(p.yFloor)} : ${f(p.yOut)});
}
// outside the house, 3 cm off its outer wall faces: the low faces there go where the ground changed (terrain.js)
bool k16tOutside(vec3 p) { return !k16dIn(p.xz, 0.03); }
`;
}
