// House 20 (Kalkūnes iela 20) has the project of house 16. k16.glb has it as a copy of the objects of house 16 at
// another place of the site, turned about the vertical axis (blender/build_site.py; `k20` of k16_meta.json).
// A point of house 16 is at the game point (x, z) of `k20` + the same vector turned by `yaw` (three.js rotation.y),
// `y` higher (the 1st floor of house 20 is at game y `y`: the ground of the laser scan, blender/build_site.py).
// With `local` and `y`, each rule of house 16 (rooms, levels, ladders, roof) works for house 20.

/** The rectangle of house 16 inside its outer walls, [x0, z0, x1, z1]. */
export const BOX16 = [0, 0, 64, 9.8];

/** @param {{ name: string, x: number, y: number, z: number, yaw: number }} k `k20` of k16_meta.json */
export function house20(k) {
  const cos = Math.cos(k.yaw), sin = Math.sin(k.yaw);
  return {
    name: k.name, x: k.x, y: k.y, z: k.z, yaw: k.yaw, cos, sin,
    /** Game point -> the point of house 16, [x, z]. */
    local: (x, z) => [(x - k.x) * cos - (z - k.z) * sin, (x - k.x) * sin + (z - k.z) * cos],
    /** Point of house 16 -> game point, [x, z]. */
    world: (x, z) => [k.x + x * cos + z * sin, k.z - x * sin + z * cos],
    /** A game point inside the outer walls of house 20 (`pad` m wider). */
    inside(x, z, pad = 0) {
      const dx = x - k.x, dz = z - k.z;
      const lx = dx * cos - dz * sin, lz = dx * sin + dz * cos;
      return lx > BOX16[0] - pad && lx < BOX16[2] + pad && lz > BOX16[1] - pad && lz < BOX16[3] + pad;
    },
  };
}
