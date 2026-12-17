import RAPIER from '@dimforge/rapier3d-compat';
import * as THREE from 'three';

// Rigid-body physics (Rapier) for glass shards, ragdolls and dropped weapons.
// The static world comes from the collision octree, in 4 m cubic cells that are built on demand around a new body
// (ensureStatic) and dropped 30 s after their last use. Collision groups: 0x0001 static world, 0x0002 ragdoll parts,
// 0x0004 glass shards; each dynamic group collides with the static world only.

const CELL = 4;
const STEP = 1 / 60;
const MAX_SUBSTEPS = 3;
const CELL_TTL = 30;
export const GROUP_STATIC = 0x0001ffff;

/** @param {import('three/addons/math/Octree.js').Octree} octree */
export async function createPhysics(octree) {
  await RAPIER.init();
  const world = new RAPIER.World({ x: 0, y: -9.81, z: 0 });
  world.timestep = STEP;
  const cells = new Map();      // "ix,iy,iz" -> { collider, used }
  const box = new THREE.Box3();
  let acc = 0, clock = 0, sweep = 0;

  // triangles of the octree leaves that touch `b`, each once
  function boxTriangles(tree, b, out) {
    for (const sub of tree.subTrees) {
      if (!b.intersectsBox(sub.box)) continue;
      if (sub.triangles.length) for (const t of sub.triangles) out.add(t);
      else boxTriangles(sub, b, out);
    }
  }

  function buildCell(ix, iy, iz) {
    box.min.set(ix * CELL, iy * CELL, iz * CELL);
    box.max.set(box.min.x + CELL, box.min.y + CELL, box.min.z + CELL);
    const tris = new Set();
    boxTriangles(octree, box, tris);
    const keep = [...tris].filter((t) => box.intersectsTriangle(t));
    if (!keep.length) return null;
    const v = new Float32Array(keep.length * 9);
    const idx = new Uint32Array(keep.length * 3);
    keep.forEach((t, i) => {
      t.a.toArray(v, i * 9);
      t.b.toArray(v, i * 9 + 3);
      t.c.toArray(v, i * 9 + 6);
      idx[i * 3] = i * 3;
      idx[i * 3 + 1] = i * 3 + 1;
      idx[i * 3 + 2] = i * 3 + 2;
    });
    const desc = RAPIER.ColliderDesc.trimesh(v, idx)
      .setFriction(0.9)
      .setRestitution(0.05)
      .setCollisionGroups(GROUP_STATIC);
    return world.createCollider(desc);
  }

  return {
    RAPIER,
    world,
    /** Makes sure the static world exists in every cell that the sphere (center, radius) touches. */
    ensureStatic(center, radius) {
      const x0 = Math.floor((center.x - radius) / CELL), x1 = Math.floor((center.x + radius) / CELL);
      const y0 = Math.floor((center.y - radius) / CELL), y1 = Math.floor((center.y + radius) / CELL);
      const z0 = Math.floor((center.z - radius) / CELL), z1 = Math.floor((center.z + radius) / CELL);
      for (let ix = x0; ix <= x1; ix++) {
        for (let iy = y0; iy <= y1; iy++) {
          for (let iz = z0; iz <= z1; iz++) {
            const key = `${ix},${iy},${iz}`;
            let c = cells.get(key);
            if (!c) cells.set(key, c = { collider: buildCell(ix, iy, iz), used: clock });
            c.used = clock;
          }
        }
      }
    },
    /** Fixed 1/60 s steps; no step while no dynamic body exists. */
    step(dt) {
      clock += dt;
      sweep -= dt;
      if (sweep <= 0) {
        sweep = 1;
        for (const [key, c] of cells) {
          if (clock - c.used < CELL_TTL) continue;
          if (c.collider) world.removeCollider(c.collider, false);
          cells.delete(key);
        }
      }
      if (!world.bodies.len()) { acc = 0; return; }
      acc = Math.min(acc + dt, STEP * MAX_SUBSTEPS);
      while (acc >= STEP) {
        world.step();
        acc -= STEP;
      }
    },
    stats: () => ({ bodies: world.bodies.len(), staticCells: cells.size }),
  };
}
