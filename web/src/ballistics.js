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
