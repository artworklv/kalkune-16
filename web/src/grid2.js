/** 2D cell walk and sphere helpers (x, z of the game frame). */
export const cellKey = (ix, iz) => (ix + 32768) * 65536 + (iz + 32768);

/** Adds `item` to each cell of `size` m that the square round the circle (x, z, r) touches. */
export function addToCells(grid, x, z, r, size, item) {
  for (let ix = Math.floor((x - r) / size); ix <= Math.floor((x + r) / size); ix++) {
    for (let iz = Math.floor((z - r) / size); iz <= Math.floor((z + r) / size); iz++) {
      const k = cellKey(ix, iz);
      let list = grid.get(k);
      if (!list) grid.set(k, list = []);
      list.push(item);
    }
  }
}

/** Calls visit(ix, iz) for each cell that the segment (x0, z0)–(x1, z1) passes, start to end (Amanatides–Woo). */
export function walkCells(x0, z0, x1, z1, size, visit) {
  let ix = Math.floor(x0 / size), iz = Math.floor(z0 / size);
  const dx = x1 - x0, dz = z1 - z0, sx = dx > 0 ? 1 : -1, sz = dz > 0 ? 1 : -1;
  const tdx = dx !== 0 ? size / Math.abs(dx) : Infinity, tdz = dz !== 0 ? size / Math.abs(dz) : Infinity;
  let tx = dx !== 0 ? (sx > 0 ? (ix + 1) * size - x0 : x0 - ix * size) / Math.abs(dx) : Infinity;
  let tz = dz !== 0 ? (sz > 0 ? (iz + 1) * size - z0 : z0 - iz * size) / Math.abs(dz) : Infinity;
  for (let n = 0; n < 65536; n++) {
    visit(ix, iz);
    if (tx > 1 && tz > 1) return;
    if (tx < tz) { ix += sx; tx += tdx; } else { iz += sz; tz += tdz; }
  }
}

/** Squared distance of point `p` to the segment o + d·t, t in [0, len] (d unit). */
export function segDist2(p, o, d, len) {
  const px = p.x - o.x, py = p.y - o.y, pz = p.z - o.z;
  const t = Math.min(len, Math.max(0, px * d.x + py * d.y + pz * d.z));
  const ex = px - d.x * t, ey = py - d.y * t, ez = pz - d.z * t;
  return ex * ex + ey * ey + ez * ez;
}
