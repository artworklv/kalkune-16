// The deformation of a car body by a crash (vehicles.js). Pure functions of the dent and the point: each client bends
// the same car in the same way.
//
// A dent is [px, py, pz, dx, dy, dz, w, v] (`Dent` of the server): the contact point (car frame, m), the unit direction
// of the push on the car, the half width of the contact (m), the impact speed (m/s). The body moves along the push, by
// the depth D at the contact and less over the crumple zone L behind it: no point overtakes the point before it.

const FREE_SPEED = 4;             // m/s: no dent up to this speed
const DEPTH = 0.032;              // m for each m/s above it
const MIN_DEPTH = 0.05, FRONT_DEPTH = 0.70, SIDE_DEPTH = 0.32;
const ZONE = 2.2;                 // the length of the crumple zone / the depth
const MIN_ZONE = 0.7, FRONT_ZONE = 1.4, SIDE_ZONE = 0.8;
const EDGE = 0.45;                // m: the dent fades beside the contact
const FLAT_Y = 0.35;              // m above and below the contact that go in as deep as the contact
const FOLD = 0.1, MAX_FOLD = 0.02;  // the height of the sheet metal folds: a part of the depth, at most 2 cm
const NORMAL_STEP = 0.005;

const clamp = (x, a, b) => (x < a ? a : x > b ? b : x);
const smoothstep = (a, b, x) => {
  const t = clamp((x - a) / (b - a), 0, 1);
  return t * t * (3 - 2 * t);
};

/** Writes the point (x, y, z) of the car frame after `dent` to `out` {x, y, z}; returns how far it went in (m). */
export function bend(dent, x, y, z, out) {
  const [px, py, pz, dx, , dz, w, v] = dent;
  out.x = x;
  out.y = y;
  out.z = z;
  const len = Math.hypot(dx, dz);
  if (len < 1e-3) return 0;
  const side = Math.abs(dx) > Math.abs(dz);
  const D = clamp(DEPTH * (v - FREE_SPEED), MIN_DEPTH, side ? SIDE_DEPTH : FRONT_DEPTH);
  const L = clamp(ZONE * D, MIN_ZONE, side ? SIDE_ZONE : FRONT_ZONE);
  const ux = dx / len, uz = dz / len;
  const ex = x - px, ey = y - py, ez = z - pz;
  const s = ex * ux + ez * uz;                   // along the push: 0 at the contact, + = behind it
  if (s >= L) return 0;
  const across = Math.max(0, Math.abs(ex * -uz + ez * ux) - w);
  const rho = Math.hypot(across, 0.6 * Math.max(0, Math.abs(ey) - FLAT_Y));
  if (rho >= EDGE) return 0;
  const m = D * (1 - smoothstep(0, EDGE, rho)) * (s <= 0 ? 1 : 1 - smoothstep(0, L, s));
  const a = Math.min(MAX_FOLD, FOLD * m);
  const across2 = a * Math.sin(19 * y + 0.6) * Math.sin(23 * x + 21 * z);
  // up × push = (uz, 0, −ux)
  out.x = x + ux * m + uz * across2;
  out.y = y + a * Math.sin(23 * x + 1.7) * Math.sin(21 * z + 2.9);
  out.z = z + uz * m - ux * across2;
  return m;
}

const _r = { x: 0, y: 0, z: 0 }, _r1 = { x: 0, y: 0, z: 0 }, _r2 = { x: 0, y: 0, z: 0 };

/**
 * Bends the vertices of a mesh in place. `pos`, `nor` = 3 numbers for each vertex (`nor` or null) in the frame of the
 * mesh; `matrix` = 16 elements, mesh → car frame (a rotation and a translation), or null. Returns true when a vertex
 * moved.
 */
export function bendArrays(dent, pos, nor, matrix = null) {
  const e = matrix;
  let moved = false;
  for (let i = 0; i < pos.length; i += 3) {
    let x = pos[i], y = pos[i + 1], z = pos[i + 2];
    if (e) {
      const a = x, b = y, c = z;
      x = e[0] * a + e[4] * b + e[8] * c + e[12];
      y = e[1] * a + e[5] * b + e[9] * c + e[13];
      z = e[2] * a + e[6] * b + e[10] * c + e[14];
    }
    if (!bend(dent, x, y, z, _r)) continue;
    moved = true;
    if (nor) {
      let nx = nor[i], ny = nor[i + 1], nz = nor[i + 2];
      if (e) {
        const a = nx, b = ny, c = nz;
        nx = e[0] * a + e[4] * b + e[8] * c;
        ny = e[1] * a + e[5] * b + e[9] * c;
        nz = e[2] * a + e[6] * b + e[10] * c;
      }
      // two tangents t1, t2 = n × t1, so that t1 × t2 = n; the bent normal is the cross product of the bent tangents
      let tx, ty, tz;
      if (Math.abs(ny) < 0.9) { const l = Math.hypot(nx, nz); tx = nz / l; ty = 0; tz = -nx / l; }
      else { const l = Math.hypot(ny, nz); tx = 0; ty = -nz / l; tz = ny / l; }
      const sx = ny * tz - nz * ty, sy = nz * tx - nx * tz, sz = nx * ty - ny * tx, h = NORMAL_STEP;
      bend(dent, x + h * tx, y + h * ty, z + h * tz, _r1);
      bend(dent, x + h * sx, y + h * sy, z + h * sz, _r2);
      const ax = _r1.x - _r.x, ay = _r1.y - _r.y, az = _r1.z - _r.z;
      const bx = _r2.x - _r.x, by = _r2.y - _r.y, bz = _r2.z - _r.z;
      let mx = ay * bz - az * by, my = az * bx - ax * bz, mz = ax * by - ay * bx;
      const l = Math.hypot(mx, my, mz);
      if (l > 1e-12) {
        mx /= l;
        my /= l;
        mz /= l;
        nor[i] = e ? e[0] * mx + e[1] * my + e[2] * mz : mx;
        nor[i + 1] = e ? e[4] * mx + e[5] * my + e[6] * mz : my;
        nor[i + 2] = e ? e[8] * mx + e[9] * my + e[10] * mz : mz;
      }
    }
    const qx = _r.x, qy = _r.y, qz = _r.z;
    if (e) {
      const a = qx - e[12], b = qy - e[13], c = qz - e[14];
      pos[i] = e[0] * a + e[1] * b + e[2] * c;
      pos[i + 1] = e[4] * a + e[5] * b + e[6] * c;
      pos[i + 2] = e[8] * a + e[9] * b + e[10] * c;
    } else {
      pos[i] = qx;
      pos[i + 1] = qy;
      pos[i + 2] = qz;
    }
  }
  return moved;
}
