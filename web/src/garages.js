import * as THREE from 'three';

// The garages north of house 14 (house 6, `gar` of k16_meta.json, blender/build_garages.py). A box has 2 leaves (or one
// that swings up: kind `lift`), a lamp, a switch and mostly a place for a car.
//
// - The leaves of a gate move together: `toggle` for the own player; each leaf is a door of its own for the server.
// - The server opens and closes the boxes that nobody sees and moves their cars (`gates`, `cspawn`): `snap` puts the
//   leaves to their place without a turn and without a sound.
// - The light of the day in a box follows its gate (`lights.setSky`).
// - Each leaf has a Rapier collider: a car does not drive through a closed gate.
// - A car in a closed box is not drawn for an eye outside the box (`hides`).

const SKY_CLOSED = 0.05, SKY_OPEN = 0.5;      // the sky factor of a box (lights.js)
const NEAR_CAR = 1.6;                         // m: a car this near to the place of a box stands in it

/**
 * @param {object} o
 * @param {object} o.meta          k16_meta.json
 * @param {object[]} o.doors       the doors of main.js, in the order of their numbers
 * @param {object} o.lights        lights.js
 * @param {object} o.physics       physics.js
 * @param {number} o.group         the collision group of the static world (physics.js GROUP_STATIC)
 * @param {THREE.Camera} o.camera
 * @param {(door: object) => void} o.turn   main.js turnDoor: the node and the batches of a leaf follow `door.angle`
 */
export function createGarages({ meta, doors, lights, physics, group, camera, turn }) {
  const { RAPIER, world } = physics;
  const boxes = meta.gar.gates.map((g, id) => {
    const [a, b, , d] = g.q, ux = b[0] - a[0], uz = b[1] - a[1], wx = d[0] - a[0], wz = d[1] - a[1];
    return { id, num: g.num, lamp: g.lamp, a, ux, uz, wx, wz, uu: ux * ux + uz * uz, ww: wx * wx + wz * wz, y: g.y, car: g.car ?? null,
      leaves: g.d.map((i, k) => ({ i, door: doors[i], open: g.a[k], collider: null })) };
  });
  const boxOf = new Map();      // door -> its box
  for (const b of boxes) for (const l of b.leaves) boxOf.set(l.door, b);

  /** The box at a game point below its ceiling, or null. */
  function at(x, y, z) {
    for (const b of boxes) {
      const px = x - b.a[0], pz = z - b.a[1];
      const u = (px * b.ux + pz * b.uz) / b.uu;
      if (u < 0 || u > 1) continue;
      const w = (px * b.wx + pz * b.wz) / b.ww;
      if (w >= 0 && w <= 1 && y > b.y[0] - 1 && y < b.y[1] + (b.y[2] - b.y[1]) * w) return b;
    }
    return null;
  }

  // the collider of a leaf: its box in the frame of its node
  const _c = new THREE.Vector3(), _s = new THREE.Vector3(), _q = new THREE.Quaternion(), _p = new THREE.Vector3();
  function place(l) {
    const n = l.door.node;
    n.updateMatrixWorld(true);      // the scene makes its matrices once a frame, after this call
    l.door.box.getCenter(_c).applyMatrix4(n.matrixWorld);
    n.matrixWorld.decompose(_p, _q, _s);
    l.collider.setTranslation(_c);
    l.collider.setRotation(_q);
  }
  for (const b of boxes) {
    for (const l of b.leaves) {
      l.door.box.getSize(_s);
      // 20 cm thick: a slow car stops in front of the thin leaf
      l.collider = world.createCollider(RAPIER.ColliderDesc.cuboid(_s.x / 2, _s.y / 2, Math.max(0.1, _s.z / 2)).setFriction(0.5).setCollisionGroups(group));
      place(l);
    }
  }

  /** A leaf turned (main.js turnDoor). */
  function moved(door) {
    const b = boxOf.get(door);
    if (!b) return;
    let open = 0;
    for (const l of b.leaves) {
      if (l.door === door) place(l);
      open += Math.min(1, Math.abs(l.door.angle / l.open)) / b.leaves.length;
    }
    lights.setSky(b.lamp, SKY_CLOSED + (SKY_OPEN - SKY_CLOSED) * open);
  }
  for (const b of boxes) lights.setSky(b.lamp, SKY_CLOSED);

  /** The own player uses a leaf: the whole gate opens (outward) or closes. Returns [[door number, angle], ...], or null for another door. */
  function toggle(door) {
    const b = boxOf.get(door);
    if (!b) return null;
    const open = b.leaves.some((l) => l.door.target !== 0);
    return b.leaves.map((l) => [l.i, l.door.target = open ? 0 : l.open]);
  }

  /** Leaves at a new place at once: `list` = [[door number, angle], ...], or null = all leaves go to their target. */
  function snap(list = null) {
    if (list) for (const [i, v] of list) if (doors[i]) doors[i].target = v;
    for (const door of list ? list.map(([i]) => doors[i]).filter(Boolean) : boxOf.keys()) {
      if (door.angle === door.target) continue;
      door.angle = door.target;
      door.silent = true;      // audio.js: no sound
      turn(door);
    }
  }

  /** The car (its place) stands in a closed box, and the camera is outside this box. */
  function hides(pos) {
    for (const b of boxes) {
      if (!b.car || Math.abs(b.car[0] - pos.x) > NEAR_CAR || Math.abs(b.car[2] - pos.z) > NEAR_CAR || Math.abs(b.car[1] - pos.y) > 1) continue;
      if (b.leaves.some((l) => l.door.angle !== 0)) return false;
      return at(camera.position.x, camera.position.y, camera.position.z) !== b;
    }
    return false;
  }

  /** The HUD text of a game point in or among the garages, else null. */
  function loc(x, z, feet) {
    const b = at(x, feet + 0.5, z);
    if (b) return b.num ? `<b>Гаражи</b> · гараж № ${b.num}` : '<b>Гаражи</b> · гараж';
    let hit = false;
    const ring = meta.gar.area;
    for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
      const [ax, az] = ring[i], [bx, bz] = ring[j];
      if (az > z !== bz > z && x < ax + (z - az) / (bz - az) * (bx - ax)) hit = !hit;
    }
    if (!hit) return null;
    return Math.hypot(x + 22.7, z + 101.5) < 8 ? '<b>Гаражи</b> · у эстакады' : '<b>Гаражи</b> · Kalkūni';
  }

  return {
    boxes, at, moved, toggle, snap, hides, loc,
    /** A game point under the roof of a box (the sound of a room, dry steps). */
    inside: (p) => !!at(p.x, p.y, p.z),
    state: () => ({
      boxes: boxes.length, open: boxes.filter((b) => b.leaves.some((l) => l.door.target !== 0)).map((b) => b.id),
      lit: boxes.filter((b) => lights.lamps[b.lamp].lit).map((b) => b.id),
    }),
  };
}
