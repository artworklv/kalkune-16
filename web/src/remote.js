// The other players on a time line. A snapshot of the server has the time of its tick; the page shows each player
// BUFFER seconds behind the newest snapshot, between two poses of the server. Thus the rhythm of the network (a late
// frame, 2 frames at once) does not show as a stop and a jump.
import * as THREE from 'three';

export const BUFFER = 0.1;       // s: the delay of the other players behind the newest snapshot
const HOLD_GAP = 0.15;           // s without a new pose: the player stood all this time (a snapshot has changes only)
const STEP = 1 / 30;             // s: the tick of the server
const MAX = 32;                  // poses of one track
const DRIFT = 0.0005;            // s for each snapshot: how fast the clock offset forgets its best link delay
const TWO_PI = 2 * Math.PI;

/** The poses of one player, by server time. */
export class Track {
  s = [];                        // { t, x, y, z, yaw }, t rising
  rest = new THREE.Vector3();    // the velocity of a track with one pose (a test dummy that walks on the spot)
  free = [];                     // pose records to reuse (no garbage per snapshot)

  take(t, x, y, z, yaw) {
    const e = this.free.pop() ?? {};
    e.t = t; e.x = x; e.y = y; e.z = z; e.yaw = yaw;
    return e;
  }

  /** One pose that holds at each time: a spawn, a jump, a dummy. */
  reset(x, y, z, yaw, vx = 0, vy = 0, vz = 0) {
    const s = this.s;
    while (s.length) this.free.push(s.pop());
    s.push(this.take(-Infinity, x, y, z, yaw));
    this.rest.set(vx, vy, vz);
  }

  /** The pose that the server got at its time `t`. */
  push(t, x, y, z, yaw) {
    const s = this.s, last = s[s.length - 1];
    if (!last) {
      s.push(this.take(t, x, y, z, yaw));
      return;
    }
    if ((x - last.x) ** 2 + (y - last.y) ** 2 + (z - last.z) ** 2 > 25) {
      this.reset(x, y, z, yaw);       // farther than 5 m: no walk, a jump
      return;
    }
    if (t <= last.t + 0.002) {        // the same pose again (a key frame), or 2 poses of one moment
      last.x = x;
      last.y = y;
      last.z = z;
      last.yaw = yaw;
      return;
    }
    // no pose for some time = the player stood: the move starts one tick before the new pose
    if (t - last.t > HOLD_GAP) s.push(this.take(t - STEP, last.x, last.y, last.z, last.yaw));
    s.push(this.take(t, x, y, z, yaw));
    while (s.length > MAX) this.free.push(s.shift());
  }

  /** Writes the place at the server time `rt` to `pos` and the velocity to `vel`. Returns the yaw. */
  sample(rt, pos, vel) {
    const s = this.s;
    while (s.length > 2 && s[1].t <= rt) this.free.push(s.shift());
    const a = s[0], b = s[1];
    // after the last pose the player stands: no guess of the way ahead
    const hold = !b || rt <= a.t ? a : rt >= b.t ? b : a.t === -Infinity ? a : null;
    if (hold) {
      pos.set(hold.x, hold.y, hold.z);
      if (b) vel.set(0, 0, 0);
      else vel.copy(this.rest);
      return hold.yaw;
    }
    const span = b.t - a.t, k = (rt - a.t) / span, turn = b.yaw - a.yaw;
    pos.set(a.x + (b.x - a.x) * k, a.y + (b.y - a.y) * k, a.z + (b.z - a.z) * k);
    vel.set((b.x - a.x) / span, (b.y - a.y) / span, (b.z - a.z) / span);
    return a.yaw + (turn - TWO_PI * Math.round(turn / TWO_PI)) * k;
  }
}

/**
 * The poses of one car, by server time (the type-7 frames): position, rotation, velocity and the 34 bytes of the
 * frame (rpm, lamps, gear, steer, suspension), which `sample` gives back from the newer pose.
 */
export class PoseTrack {
  s = [];                        // { t, x, y, z, qx, qy, qz, qw, vx, vy, vz, bytes }, t rising
  free = [];
  _qa = new THREE.Quaternion();
  _qb = new THREE.Quaternion();

  take(t, x, y, z, q, v, bytes) {
    const e = this.free.pop() ?? { bytes: new Uint8Array(34) };
    e.t = t; e.x = x; e.y = y; e.z = z;
    e.qx = q.x; e.qy = q.y; e.qz = q.z; e.qw = q.w;
    e.vx = v.x; e.vy = v.y; e.vz = v.z;
    if (bytes) e.bytes.set(bytes);
    return e;
  }

  /** One pose that holds at each time (a spawn, the start). */
  reset(x, y, z, q, v, bytes) {
    const s = this.s;
    while (s.length) this.free.push(s.pop());
    s.push(this.take(-Infinity, x, y, z, q, v, bytes));
  }

  /** The pose of the server time `t`; `q` and `v` have x, y, z (w). `bytes` = the 34 body bytes or null. */
  push(t, x, y, z, q, v, bytes) {
    const s = this.s, last = s[s.length - 1];
    if (!last) { s.push(this.take(t, x, y, z, q, v, bytes)); return; }
    if ((x - last.x) ** 2 + (y - last.y) ** 2 + (z - last.z) ** 2 > 100) { this.reset(x, y, z, q, v, bytes); return; }
    if (t <= last.t + 0.002) {        // the same pose again (a key frame), or 2 frames of one moment
      last.x = x; last.y = y; last.z = z;
      last.qx = q.x; last.qy = q.y; last.qz = q.z; last.qw = q.w;
      last.vx = v.x; last.vy = v.y; last.vz = v.z;
      if (bytes) last.bytes.set(bytes);
      return;
    }
    if (t - last.t > HOLD_GAP) {
      const hold = this.take(t - STEP, last.x, last.y, last.z, { x: last.qx, y: last.qy, z: last.qz, w: last.qw }, { x: 0, y: 0, z: 0 }, last.bytes);
      s.push(hold);
    }
    s.push(this.take(t, x, y, z, q, v, bytes));
    while (s.length > MAX) this.free.push(s.shift());
  }

  /** Writes the pose at the server time `rt` to `pos`, `quat`, `vel`; returns the bytes of the newer pose. */
  sample(rt, pos, quat, vel) {
    const s = this.s;
    while (s.length > 2 && s[1].t <= rt) this.free.push(s.shift());
    const a = s[0], b = s[1];
    if (!a) return null;
    const hold = !b || rt <= a.t ? a : rt >= b.t ? b : a.t === -Infinity ? a : null;
    if (hold) {
      pos.set(hold.x, hold.y, hold.z);
      quat.set(hold.qx, hold.qy, hold.qz, hold.qw);
      if (b) vel.set(0, 0, 0); else vel.set(hold.vx, hold.vy, hold.vz);
      return hold.bytes;
    }
    const k = (rt - a.t) / (b.t - a.t);
    pos.set(a.x + (b.x - a.x) * k, a.y + (b.y - a.y) * k, a.z + (b.z - a.z) * k);
    vel.set(a.vx + (b.vx - a.vx) * k, a.vy + (b.vy - a.vy) * k, a.vz + (b.vz - a.vz) * k);
    quat.copy(this._qa.set(a.qx, a.qy, a.qz, a.qw)).slerp(this._qb.set(b.qx, b.qy, b.qz, b.qw), k);
    return b.bytes;
  }
}

/**
 * The clock of the time line: server time − page time, from the snapshots that had the shortest way (`best`). The
 * time line follows it slowly, so that one early or late snapshot does not move the players.
 */
export function createPlayout() {
  let best = null, off = null;
  return {
    /** A snapshot of the server time `t` came at the page time `now`. */
    arrive(t, now) {
      const d = t - now;
      best = best === null ? d : Math.max(best - DRIFT, d);
      if (off === null || Math.abs(best - off) > 0.5) off = best;
    },
    /** The server time to show at the page time `now`; Infinity = no snapshot yet (each track shows its last pose). */
    time(now, dt) {
      if (off === null) return Infinity;
      off += (best - off) * Math.min(1, 4 * dt);
      return now + off - BUFFER;
    },
    /** The server time to show at `now`, without a step of the clock offset (a second reader in the same frame). */
    peek(now) { return off === null ? Infinity : now + off - BUFFER; },
    reset() { best = off = null; },
  };
}
