/**
 * The driver, the engine and the gearbox of a car (vehicles.js): pure functions on the state `D` of one car.
 *
 * D: { gear (0 = reverse, 1..4), rpm, shiftT, holdT, stopT, load, pedal, demand, foot, steer }. The gearbox is an automatic one
 * over the 4 real ratios: it shifts by the speed of the engine and by `demand` (the pedal of the last seconds: a driver
 * who taps the key to hold a speed keeps his gear), holds a gear for HOLD_S, and goes up only when the next gear can
 * carry the car (drag and slope). So it does not hunt between two gears.
 */
const TORQUE = [[800, 70], [1500, 88], [2500, 100], [3600, 108], [4500, 104], [5200, 96], [5800, 91], [6200, 80]];
export const IDLE = 800, CUTOFF = 6300;
export const GEARS = [3.39, 3.49, 2.04, 1.33, 1.00];      // index 0 = reverse
const FINAL = 4.22, EFF = 0.88, RADIUS = 0.30;
const TO_RPM = FINAL / RADIUS * 60 / (2 * Math.PI), TO_FORCE = FINAL * EFF / RADIUS;
const ENGINE_BRAKE = 25;                                  // N m
const REVERSE_MAX = 25 / 3.6;
// Per gear, [no demand, full demand]: the engine speed to go up and to go down. The speed after a change up is always
// above the limit to go down again, with each demand: UP[g] / (GEARS[g] / GEARS[g + 1]) > DOWN[g + 1].
const UP = [null, [2600, 5400], [2500, 5100], [2500, 4500]];
const DOWN = [null, null, [1200, 2000], [1350, 2300], [1400, 2400]];
const SHIFT_S = 0.3, BITE_S = 0.15, HOLD_S = 1.0, HOLD_BRAKING_S = 0.45;
const DEMAND_UP = 0.9, DEMAND_DOWN = 0.12;                // 1/s
const CLUTCH = 1700;                                      // rpm over idle that the clutch lets the engine turn at a start
const REVERSE_WAIT = 0.25;                                // s at a stop with S before the reverse gear
const WHEELBASE = 2.4;
// The steering lock (rad): 0.52 gives a circle of about 11 m, as the real car
const STEER_LOCK = 0.52;
// The part of the grip for a turn at speed: about 0.65 g, as the real car; with the whole grip it rolls over in a swerve
const TURN_GRIP = 0.55;
const STEER_S = 0.4, STEER_BACK = 1.6;                    // s from the middle to the lock; the way back is faster

const clamp = (x, a, b) => Math.min(b, Math.max(a, x));
const mix = ([a, b], t) => a + (b - a) * t;
const glide = (x, to, up, down) => x + clamp(to - x, -down, up);

export const newDrive = () => ({ gear: 1, rpm: 0, shiftT: 0, holdT: 0, stopT: 0, load: 0, pedal: 0, demand: 0, foot: 0, steer: 0 });

function torqueAt(rpm) {
  let [r0, t0] = TORQUE[0];
  if (rpm <= r0) return t0;
  for (const [r1, t1] of TORQUE) {
    if (rpm <= r1) return t0 + (t1 - t0) * (rpm - r0) / (r1 - r0);
    r0 = r1;
    t0 = t1;
  }
  return t0 * clamp((CUTOFF - rpm) / (CUTOFF - r0), 0, 1);
}
/** The force (N) at the driven wheels with the full pedal in gear `g` at `v` m/s. */
export const pull = (g, v) => torqueAt(Math.max(IDLE, v * TO_RPM * GEARS[g])) * GEARS[g] * TO_FORCE;

/**
 * One step of the pedals, the engine and the gearbox. `inp` = the keys { throttle, brake, foot } (0..1): `brake` brakes
 * and is the pedal of the reverse gear at a stop, `foot` only brakes. `vf` = the forward speed (m/s), `load` = the force
 * against the car in N (drag, slope), `on` = the engine runs, `grounded` = the driven wheels touch the ground.
 * Returns { force (N, + = forward), brake (0..1) }, the same object each time.
 */
const out = { force: 0, brake: 0 };
export function drive(D, inp, vf, load, on, grounded, dt) {
  const v = Math.abs(vf);
  // the direction: S at a stop = reverse, W in reverse at a stop = first
  D.stopT = inp.brake > 0 && !inp.throttle && !inp.foot && v < 0.5 ? D.stopT + dt : 0;
  if (D.gear !== 0 && D.stopT > REVERSE_WAIT) D.gear = 0;
  else if (D.gear === 0 && inp.throttle > 0 && vf > -1) D.gear = 1;
  const rev = D.gear === 0;
  const stop = Math.max(inp.foot, rev ? inp.throttle : inp.brake, vf < -1 ? inp.throttle : 0);
  D.foot = glide(D.foot, stop, 7 * dt, 12 * dt);
  D.pedal = glide(D.pedal, stop > 0 ? 0 : rev ? inp.brake : inp.throttle, 5 * dt, 9 * dt);
  D.demand = glide(D.demand, D.pedal, DEMAND_UP * dt, DEMAND_DOWN * dt);
  D.load += (load - D.load) * Math.min(1, 2 * dt);
  out.brake = D.foot;
  out.force = 0;
  if (!on) {
    D.rpm = 0;
    D.shiftT = 0;
    return out;
  }
  // the gearbox
  D.shiftT = Math.max(0, D.shiftT - dt);
  D.holdT = Math.max(0, D.holdT - dt);
  if (!rev && grounded && D.holdT === 0) {
    const g = D.gear, rpm = v * TO_RPM * GEARS[g];
    if (g < 4 && stop === 0 && rpm > mix(UP[g], D.demand) && pull(g + 1, v) > 1.15 * D.load) D.gear++;
    else if (g > 1 && rpm < mix(DOWN[g], D.demand)) D.gear--;
    if (D.gear !== g) {
      D.shiftT = SHIFT_S;
      D.holdT = stop > 0 ? HOLD_BRAKING_S : HOLD_S;
    }
  }
  // the engine: at the speed of the wheels, or on the clutch at a start; its flywheel makes it follow a new gear
  const locked = v * TO_RPM * GEARS[D.gear];
  const clutch = D.gear <= 1 ? IDLE + CLUTCH * D.pedal : IDLE;
  const rpm = Math.max(locked, clutch);
  D.rpm = D.rpm === 0 ? IDLE : glide(D.rpm, rpm, 8000 * dt, 6500 * dt);
  const bite = clamp((BITE_S - D.shiftT) / BITE_S, 0, 1);
  let force = torqueAt(rpm) * D.pedal * bite;
  if (rev) force *= -clamp((REVERSE_MAX - v) / 1.5, 0, 1);
  if (v > 1) force -= Math.sign(vf) * ENGINE_BRAKE * (1 - D.pedal) * bite;
  out.force = force * GEARS[D.gear] * TO_FORCE;
  return out;
}

/**
 * The steering angle (rad, + = left) for the key `key` (−1..1). The lock falls with the speed to the angle that the
 * grip `mu` can use: the front wheels do not slide over the road at speed. `slide` = the angle of the drift (rad, + = the
 * car moves to the left of its nose): the wheels can turn into it by this much more.
 */
export function steer(D, key, vf, slide, mu, dt) {
  const v = Math.max(1, Math.abs(vf));
  let lock = Math.min(STEER_LOCK, Math.atan(WHEELBASE * TURN_GRIP * mu * 9.81 / (v * v)));
  const rate = lock / STEER_S * dt;
  if (key * slide > 0) lock = Math.min(STEER_LOCK, lock + Math.abs(slide));
  const step = rate * (key * D.steer <= 0 && D.steer !== 0 ? STEER_BACK : 1);
  D.steer = glide(D.steer, key * lock, step, step);
  // a car that gets faster: its wheels must not stay at the angle of the slow turn
  D.steer -= Math.sign(D.steer) * Math.min(Math.max(0, Math.abs(D.steer) - lock), 4 * rate);
  return D.steer;
}
