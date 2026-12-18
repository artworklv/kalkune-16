// Bullet flight: gravity and quadratic air drag (dv/dx = -k·v).
// Rounds: 9×18 57-Н181С (pistol), 5.45×39 7Н6 (assault rifle), 7.62×54R 7Н1 (rifle).
// v0 = muzzle speed (m/s), k = drag (1/m), zero = the distance (m) where the bullet crosses the line of sight again.
export const BULLETS = [
  { v0: 315, k: 0.0016, zero: 25 },
  { v0: 900, k: 0.0009, zero: 100 },
  { v0: 830, k: 0.0006, zero: 100 },
];

// The game stops a bullet after this flight time (s).
export const MAX_FLIGHT = 1.5;

const G = 9.81;
const H = 0.002;

// Moves the bullet for dt seconds. Mutates p and v (objects with x, y, z, e.g. THREE.Vector3).
export function stepBullet(p, v, k, dt) {
  let left = dt;
  while (left > 1e-9) {
    const h = Math.min(H, left);
    left -= h;
    const f = 1 / (1 + k * Math.hypot(v.x, v.y, v.z) * h);
    v.x *= f;
    v.y = v.y * f - G * h;
    v.z *= f;
    p.x += v.x * h;
    p.y += v.y * h;
    p.z += v.z * h;
  }
}

const DEG = Math.PI / 180;

// Surfaces a bullet can glance off (classes of fx.js surfaceOf): the largest graze angle (deg) and the part of the
// speed that stays at a graze of 0. Glass is not here: a pane breaks (glass.js).
export const RICOCHET = {
  metal: [30, 0.8],
  tile: [22, 0.7],
  asphalt: [20, 0.65],
  plaster: [18, 0.6],
  brick: [16, 0.55],
  soft: [12, 0.5],
  grass: [10, 0.4],
  wood: [8, 0.45],
};
export const MAX_RICOCHETS = 2; // MAX_RICO of the server
export const RICOCHET_DRAG = 3; // a bullet tumbles after a ricochet: its drag k is this many times larger
export const MIN_RICOCHET_SPEED = 80; // m/s
// A PG-7V below `sure` deg of graze always glances off (the fuze does not fire); up to `max` deg with a falling chance.
// It keeps `keep` of its speed; at most `count` glances (MAX_DEFLECT of the server).
export const ROCKET_GLANCE = { sure: 8, max: 18, keep: 0.7, count: 2 };

// Graze angle (rad) between the way d and the surface with the normal n (against d).
const graze = (d, n) => Math.asin(Math.min(1, Math.max(0, -(d.x * n.x + d.y * n.y + d.z * n.z))));

// The way out of a glance at graze `a` (rad): flatter than the way in (0.2..0.7 of a, at least 0.5 deg) and turned to
// the side by up to ±(4 deg + a/2) about n. d = unit way in, n = unit normal against d. Writes the unit way out to
// `out`; false when d is along n.
export function glanceDir(d, n, a, rnd, out) {
  const dn = d.x * n.x + d.y * n.y + d.z * n.z;
  let tx = d.x - n.x * dn;
  let ty = d.y - n.y * dn;
  let tz = d.z - n.z * dn;
  const tl = Math.hypot(tx, ty, tz);
  if (tl < 1e-6) return false;
  tx /= tl;
  ty /= tl;
  tz /= tl;
  const phi = (2 * rnd() - 1) * (4 * DEG + 0.5 * a);
  const c = Math.cos(phi);
  const s = Math.sin(phi);
  // t' = t cos φ + (n × t) sin φ
  const ux = tx * c + (n.y * tz - n.z * ty) * s;
  const uy = ty * c + (n.z * tx - n.x * tz) * s;
  const uz = tz * c + (n.x * ty - n.y * tx) * s;
  const b = Math.max(0.5 * DEG, a * (0.2 + 0.5 * rnd()));
  const cb = Math.cos(b);
  const sb = Math.sin(b);
  out.x = ux * cb + n.x * sb;
  out.y = uy * cb + n.y * sb;
  out.z = uz * cb + n.z * sb;
  return true;
}

// A bullet along unit d meets the class `surface` with unit normal n (against d). Returns the part of the speed that
// stays (0 = it stops in the surface) and writes the way out to `out`. Chance = 1 − (a/crit)².
export function bulletRicochet(d, n, surface, rnd, out) {
  const r = RICOCHET[surface];
  if (!r) return 0;
  const a = graze(d, n);
  const crit = r[0] * DEG;
  if (a >= crit || rnd() > 1 - (a / crit) ** 2 || !glanceDir(d, n, a, rnd, out)) return 0;
  return r[1] * (1 - (0.5 * a) / crit) * (0.9 + 0.1 * rnd());
}

// A rocket along d meets a surface with the normal n: true and the way out in `out` when it glances off.
export function rocketGlance(d, n, rnd, out) {
  const g = graze(d, n) / DEG;
  const { sure, max } = ROCKET_GLANCE;
  if (g >= max) return false;
  if (g > sure && rnd() > (max - g) / (max - sure)) return false;
  return glanceDir(d, n, g * DEG, rnd, out);
}

// Height (m) of the path above the line of sight at distance x, for a launch at elevation a (rad).
function heightAt(b, a, x) {
  const p = { x: 0, y: 0, z: 0 };
  const v = { x: b.v0 * Math.cos(a), y: b.v0 * Math.sin(a), z: 0 };
  let px = 0;
  let py = 0;
  for (let t = 0; t < MAX_FLIGHT * 2; t += H) {
    px = p.x;
    py = p.y;
    stepBullet(p, v, b.k, H);
    if (p.x >= x) return py + ((p.y - py) * (x - px)) / (p.x - px);
  }
  return -Infinity;
}

function zeroAngle(b) {
  let lo = 0;
  let hi = 0.02;
  for (let i = 0; i < 40; i++) {
    const mid = (lo + hi) / 2;
    if (heightAt(b, mid, b.zero) < 0) lo = mid;
    else hi = mid;
  }
  return (lo + hi) / 2;
}

// Elevation (rad) above the line of sight for each round, so that the path crosses it again at `zero`.
export const ZERO = BULLETS.map(zeroAngle);
