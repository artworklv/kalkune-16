// The plan of a house for the wall holes and the collapse (destruction.js), in the frame of the house (houses.js).
// Houses 16 and 20 have the plan '16', house 18 has the plan '18', house 14 has the plan '14', the water tower has
// the plan 'WT', house 22 has the plan '22'. A plan gives:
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
// - the cells of the static model: `levels` (names in the node names), `blockAt`, `levelAt`, `cellAt`;
// - the collapse: `blocks` (rectangle, middle, long axis, place in the row), `storeys` (rest bottom, height, crushed
//   height of each storey above the basement);
// - `walls`, `slabs`, `balconies` for the liners, the rebar and the balconies that break off;
// - `field`: the box of the hole field (0.25 m cells);
// - `heap`: the rectangle [x0, z0, width, depth] of the rubble heap mesh, `scatter`: [x0, z0, width, depth, count] of
//   the chunks on it; `brick`: the name of the brick material of the liners; `brickShare` (optional, 1 if not given):
//   the part of the heap in the colour of broken brick; `drive`: the drive in front of the house (the soil under it has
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
  p.cells = p.blocks.length * p.nLevels;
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

/**
 * The plan of house 14 (`k` = `k14` of k16_meta.json, build_k14.py `meta`). Its frame is the game frame. The house
 * has 3 sections in a row along z (blocks S1..S3, cells J1..J3), each with a stair tower in front of the entrance
 * facade (to -x), a basement, 5 floors and a cold attic under a flat roof. It has no balconies.
 */
export function plan14(k) {
  const LEVELS = k.cells.levels;                            // B1 F1 F2 F3 F4 F5 AT
  const rows = k.cells.rows, cellY = k.cells.y;             // level boundaries of the cells: B1 | F1 | ... | F5 | AT
  const blockAt = (x, z) => (z < rows[0] ? 0 : z < rows[1] ? 1 : 2);
  const [body, ...towers] = k.boxes;
  const tops = [...cellY.slice(1), k.top];                  // the top of each storey above the basement
  const walls = [];
  // the walls of the body are concrete panels: no brick in a hole
  for (const [li, lvl] of LEVELS.entries()) {
    for (const w of k.levels[lvl].walls) {
      const wall = wallOf(w, k.floors[lvl], k.ceil[lvl], blockAt((w[0] + w[2]) / 2, (w[1] + w[3]) / 2) * LEVELS.length + li);
      if (wall) walls.push({ ...wall, brick: false });
    }
  }
  // The brick walls of each tower (they are not in `levels`): the front and the 2 sides, between the outer faces of
  // the tower and the stair hall in it. One part for each level of the cells; the walls start 0.5 m below the ground
  // (build_k14.py `build_stair`).
  towers.forEach(([x0, z0, x1, z1], i) => {
    const [sx0, sz0, , sz1] = k.stairs[i];
    const lines = [[(x0 + sx0) / 2, z0, (x0 + sx0) / 2, z1, sx0 - x0], [sx0, (z0 + sz0) / 2, x1, (z0 + sz0) / 2, sz0 - z0], [sx0, (sz1 + z1) / 2, x1, (sz1 + z1) / 2, z1 - sz1]];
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
  const blocks = Object.values(k.blocks).map(([x0, z0, x1, z1], i) => ({ x0, z0, x1, z1, cx: (x0 + x1) / 2, cz: (z0 + z1) / 2, long: 'z', pos: i }));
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
    blocks,
    storeys: { y0: [...cellY], h: cellY.map((y, i) => tops[i] - y), crushed: [0.46, 0.44, 0.44, 0.42, 0.42, 0.4] },
    walls,
    slabs,
    balconies: [],
    field: { min, n: [Math.ceil((b[2] + 3 - min[0]) / 0.25), Math.ceil((k.top + 1.5 - min[1]) / 0.25), Math.ceil((b[3] + 3 - min[2]) / 0.25)] },
    ground: k.ground,
    footing: k.floors.B1 - 0.25,
    heap: [min[0] - 3, min[2] - 4, Math.ceil(b[2] - min[0]) + 9, Math.ceil(b[3] - min[2]) + 11],
    scatter: [b[0] - 4, b[1] - 4.5, b[2] - b[0] + 8, b[3] - b[1] + 9, 800],
    brick: 'k16_k14_brick',
    drive: k.road,
    ride: (x, z) => inRects(k.boxes, x, z, 0.3),
    // the street doors look to -x
    street: (x, z) => {
      const i = blockAt(x, z), [, z0, , z1] = k.stairs[i];
      return [blocks[i].x0 - 9, (z0 + z1) / 2, -Math.PI / 2];
    },
  });
}

/**
 * The plan of the water tower of Randene (`k` = `wt` of k16_meta.json, build_randene.py `meta`), in its frame
 * (houses.js): 3 concrete pylons round the origin with 9 tanks between them and a platform on top (block T1), the
 * equipment booth beside them (block T2). Its heights are above the ground of the tower. The storeys are bands of the
 * tower (`storeys` of the meta); the collapse crushes them as the storeys of a house. A pylon is one thick wall: the
 * liners of a hole show its concrete. Nothing is cut in the shaft of the ladder (`shaft`), as in a stair hall.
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
  // the walls of the meta in one part for each cell level that they reach (the liners move with their cell)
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
  const rect = ([x0, z0, x1, z1]) => ({ x0, z0, x1, z1, cx: (x0 + x1) / 2, cz: (z0 + z1) / 2 });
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
    // the tower leans about its axis, not about the middle of its box
    blocks: [{ ...rect(k.blocks.T1), cx: 0, cz: 0, long: 'x', pos: 0 }, { ...rect(booth), long: 'x', pos: 1 }],
    storeys: k.storeys,
    walls,
    slabs,
    balconies: [],
    field: { min, n: [Math.ceil((b[2] + 3 - min[0]) / 0.25), Math.ceil((k.top + 2.5 - min[1]) / 0.25), Math.ceil((b[3] + 3 - min[2]) / 0.25)] },
    ground: 0,
    footing: -0.6,
    heap: [min[0] - 1, min[2] - 1, Math.ceil(b[2] - min[0]) + 5, Math.ceil(b[3] - min[2]) + 5],
    scatter: [b[0] - 2, b[1] - 2, b[2] - b[0] + 4, b[3] - b[1] + 4, 500],
    brick: 'k16_wt_concrete',
    brickShare: 0.2,          // the heap is concrete with some rusty steel, not brick
    drive: null,
    ride: (x, z) => inRects(k.boxes, x, z, 0.3),
    // outside the gate, looking at the tower
    street: () => k.street,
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
  const tops = [...cellY.slice(1), k.top];
  const blocks = Object.values(k.blocks).map(([x0, z0, x1, z1], i) => ({ x0, z0, x1, z1, cx: (x0 + x1) / 2, cz: (z0 + z1) / 2, long: i < 2 ? 'x' : 'z', pos: [0, 1, 4, 3, 2][i] }));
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
    blocks,
    storeys: { y0: [...cellY], h: cellY.map((y, i) => tops[i] - y), crushed: [0.46, 0.44, 0.44, 0.42, 0.42, 0.4] },
    walls,
    slabs,
    balconies: [],
    field: { min, n: [Math.ceil((b[2] + 3 - min[0]) / 0.25), Math.ceil((k.top + 1.5 - min[1]) / 0.25), Math.ceil((b[3] + 3 - min[2]) / 0.25)] },
    ground: k.ground,
    footing: k.floors.B1 - 0.25,
    heap: [min[0] - 3, min[2] - 4, Math.ceil(b[2] - min[0]) + 9, Math.ceil(b[3] - min[2]) + 11],
    scatter: [b[0] - 4, b[1] - 4.5, b[2] - b[0] + 8, b[3] - b[1] + 9, 1000],
    brick: 'k16_k22_silicate',
    brickShare: 0.35,         // light silicate brick and stone panels: little of the heap has the colour of red brick
    drive: null,
    ride: (x, z) => inRects(k.boxes, x, z, 0.3),
    // the nearest street door: in front of it, looking at the house
    street: (x, z) => k.streets.reduce((a, s) => (Math.hypot(s[0] - x, s[1] - z) < Math.hypot(a[0] - x, a[1] - z) ? s : a)),
  });
}

const f = (v) => v.toFixed(4);
// the twin of `inHalls`: `p` = the point
const hallsGlsl = (rects) => rects.map(([x0, z0, x1, z1, y1]) => `(p.x > ${f(x0)} && p.x < ${f(x1)} && p.z > ${f(z0)} && p.z < ${f(z1)}${y1 === undefined ? '' : ` && p.y < ${f(y1)}`})`).join('\n    || ');
const rectsGlsl = (rects) => rects.map(([x0, z0, x1, z1]) => `(q.x > ${f(x0)} - pad && q.x < ${f(x1)} + pad && q.y > ${f(z0)} - pad && q.y < ${f(z1)} + pad)`).join('\n    || ');

/** The rules of a plan in GLSL: the twins of `inside`, `keepHorizontal`, `inStair`, `slabCuttable`. */
export function planGlsl(p) {
  return /* glsl */ `
// inside the outer wall faces of the house, 'pad' m wider
bool k16dIn(vec2 q, float pad) {
  return ${rectsGlsl(p.out)};
}
bool k16dKeepZone(vec3 p) {
  return ${hallsGlsl(p.keeps)};
}
// Horizontal surfaces cut like slabs (only deep in a hole): floors and ceilings (slab planes), the stair halls,
// everything outside the walls of the house. Sills, wall tops and lintels inside the house are cut like walls.
bool k16dKeep(vec3 p) {
  if (!k16dIn(p.xz, 0.01) || p.y < ${f(p.yFloor)}) return true;
  if (${p.planes.map((c) => `abs(p.y - ${f(c)}) < 0.03`).join(' || ')}) return true;
  return k16dKeepZone(p);
}
// Inside the walls of a stair hall nothing is cut: the flights, landings and rails stay usable.
bool k16dStair(vec3 p) {
  return ${hallsGlsl(p.stairs)};
}
// Slab-like faces that a deep hole cuts: not the basement floor on the ground, not the porches and pads outside.
bool k16dSlab(vec3 p) {
  return k16dIn(p.xz, 0.01) ? p.y > ${f(p.yFloor)} : p.y > ${f(p.yOut)};
}
// outside the house, 3 cm off its outer wall faces: the low faces there go where the ground changed (terrain.js)
bool k16tOutside(vec3 p) { return !k16dIn(p.xz, 0.03); }
`;
}
