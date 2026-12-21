import * as THREE from 'three';
import { asset } from './assets.js';

// Sound effects. tools/fetch_sounds.py makes the files in public/sfx/ and the list of them (index.json).
// A sound with a position is heard from that place (PannerNode). A sound without a position is a sound of the
// own player: it has no direction.

// Surface class of each building material that does not sound like a wall.
const SURFACES = {
  wood: ['door_planks', 'bench_wood', 'parquet', 'boards', 'door_white', 'door_apartment', 'handrail', 'frame', 'sash', 'k18_door', 'k14_door', 'furn_veneer', 'furn_laminate', 'door_leather', 'pond_bark', 'pond_cut'],
  metal: ['galvanized', 'grate', 'drip', 'metal_dark', 'flashing', 'vent', 'sign', 'k18_gutter', 'wt_tank', 'wt_tank_low', 'wt_rust', 'wt_booth', 'wt_roof', 'wt_door', 'wt_mesh', 'wt_red', 'wt_white', 'wt_rru', 'wt_dish', 'wt_louvre', 'wt_rack', 'wt_beacon', 'furn_enamel', 'furn_metal', 'door_brass'],
  soft: ['linoleum', 'mat', 'furn_fabric', 'furn_bedding', 'furn_carpet'],
  glass: ['glass', 'stair_glass', 'basement_glass', 'furn_dark'],
  grass: ['grass', 'dirt', 'soil', 'leaf', 'petal', 'pond_mud', 'pond_willow'],
};
const SURFACE_OF = new Map();
for (const [s, names] of Object.entries(SURFACES)) for (const n of names) SURFACE_OF.set(n, s);

/** Surface class of a building material: wood, metal, soft, glass, grass or plaster (each hard wall and floor). */
export function surfaceOf(materialName = '') {
  return SURFACE_OF.get(materialName.replace(/^k16_/, '')) ?? 'plaster';
}

// Sound of a bullet on a surface, and of a foot on a floor. A surface that is not here is a wall or concrete.
const IMPACT = { flesh: 'hit_flesh', armor: 'hit_armor', wood: 'hit_wood', glass: 'hit_glass', metal: 'hit_metal' };
const STEP = { wood: 'step_wood', soft: 'step_wood', grass: 'step_grass', metal: 'step_ladder' };
const SHOT = ['pistol', 'ak', 'rifle', 'rocket_launch'];     // weapon index of game.js

// name: [volume, distance with the full volume (m), distance where the sound is not played (m)]
const MIX = {
  pistol: [0.9, 12, 160], ak: [0.9, 14, 180], rifle: [1, 16, 220],
  rocket_launch: [0.9, 10, 120], rocket_fly_loop: [0.5, 4, 60], explosion: [1, 25, 300],
  c4_blast: [1, 40, 400], c4_beep: [0.35, 1.5, 25], collapse: [1, 40, 500],
  dry_fire: [0.5, 1, 10], shell: [0.2, 1, 8], weapon_pickup: [0.6, 2, 15], weapon_switch: [0.45, 1.5, 12], armor_pickup: [0.6, 2, 15],
  hit_flesh: [0.8, 3, 40], hit_armor: [0.8, 3, 40], hit_wall: [0.7, 3, 50], wall_debris: [0.4, 2, 25], hit_wood: [0.7, 3, 50],
  hit_glass: [0.7, 3, 50], glass_break: [0.9, 5, 70], glass_shards: [0.6, 3, 40], glass_crunch: [0.4, 1.5, 12],
  hit_metal: [0.7, 4, 60], ricochet: [0.55, 4, 70], bullet_whiz: [0.8, 1, 12], bullet_crack: [0.9, 1.5, 40],
  rocket_glance: [1, 8, 150], scrape: [0.7, 4, 60],
  step_concrete: [0.35, 1.5, 22], step_wood: [0.35, 1.5, 22], step_grass: [0.35, 1.5, 22], step_wet: [0.35, 1.5, 22], step_ladder: [0.4, 1.5, 22],
  jump: [0.3, 1.5, 15], land: [0.6, 2, 25], cloth: [0.3, 1, 8], punch: [0.8, 2, 25],
  hurt: [0.7, 2.5, 30], death: [0.8, 3, 40], body_fall: [0.6, 2, 25],
  door_open: [0.5, 2, 30], door_close: [0.6, 2.5, 35], door_creak: [0.3, 2, 25], switch: [0.5, 1, 12], spark: [0.6, 2, 35],
  rain_loop: [0.25, 0, 0], ui_hit: [0.5, 0, 0], ui_kill: [0.5, 0, 0], ui_click: [0.4, 0, 0],
};
const HRTF_RANGE = 40;      // m; a sound farther than this uses the cheap panner
const SOUND_SPEED = 343;    // m/s; a faster bullet cracks
const FLYBY_CRACK = 12;     // m; the crack of a bullet that passes the ears nearer than this
const FLYBY_WHIZ = 4;       // m; the whiz of a bullet that passes nearer than this
const FLYBY_SWEEP = 3;      // m; the whiz moves this far before and after the nearest point
const RICO_SWEEP = 15;      // m; the whine of a ricochet moves this far along the new path
const RAIN_INDOORS = 0.3;   // part of the rain volume that comes through the walls

/**
 * @param {object} o
 * @param {THREE.Camera} o.camera   the ears
 * @param {Array} o.doors           doors of main.js (`node`, `angle`, `kind`)
 */
export function setupAudio({ camera, doors }) {
  let ctx = null, master = null, rainGain = null, rainFilter = null;
  let quiet = false;      // the warm-up of the loading (game.warmStart): its blasts make no sound
  let rainLevel = 0, wetness = 0, rainMix = -1, rainInside = false;      // the weather of autumn.js: `weather(rain, wet)`
  const buffers = new Map();     // name -> AudioBuffer of each take
  const lastTake = new Map();
  const played = {};             // name -> number of sounds started
  const floors = [];             // floor finishes: { tri, y, x0, x1, z0, z1, surface }
  let house = null;              // destruction.js: `world` (collision, triangles carry `surface`)
  let water = null;              // pond.js `wading`: a foot in the water of the pond
  let doorAngles = new Float32Array(0);

  const _ray = new THREE.Ray(new THREE.Vector3(), new THREE.Vector3(0, -1, 0)), _below = { tri: null };
  const _v = new THREE.Vector3(), _w = new THREE.Vector3(), _tri = new THREE.Triangle();
  const _x = new THREE.Vector3(), _y = new THREE.Vector3();

  // A browser starts the sound only after an action of the user.
  const wake = () => { if (ctx?.state === 'suspended') ctx.resume(); };
  addEventListener('pointerdown', wake);
  addEventListener('keydown', wake);

  async function load() {
    ctx = new AudioContext({ latencyHint: 'interactive' });
    // many shots at one time must not clip
    const limiter = new DynamicsCompressorNode(ctx, { threshold: -10, knee: 6, ratio: 8, attack: 0.002, release: 0.15 });
    master = new GainNode(ctx, { gain: 0.8 });
    master.connect(limiter).connect(ctx.destination);
    const index = await (await fetch(asset('sfx/index.json'))).json();      // name -> number of takes
    await Promise.all(Object.entries(index).map(async ([name, count]) => {
      buffers.set(name, await Promise.all(Array.from({ length: count }, async (_, i) => {
        const file = await fetch(asset(`sfx/${name}${count > 1 ? `_${i + 1}` : ''}.ogg`));
        return ctx.decodeAudioData(await file.arrayBuffer());
      })));
    }));
    rainFilter = new BiquadFilterNode(ctx, { type: 'lowpass' });
    rainGain = new GainNode(ctx, { gain: 0 });
    const rain = new AudioBufferSourceNode(ctx, { buffer: buffers.get('rain_loop')[0], loop: true });
    rain.connect(rainFilter).connect(rainGain).connect(master);
    rain.start();
  }

  function panner(at, ref, far) {
    const near = at.distanceToSquared(camera.position) < HRTF_RANGE * HRTF_RANGE;
    return new PannerNode(ctx, {
      panningModel: near ? 'HRTF' : 'equalpower', distanceModel: 'inverse', refDistance: ref, maxDistance: far,
      positionX: at.x, positionY: at.y, positionZ: at.z,
    });
  }

  /**
   * Plays one take of the sound `name`. `at` (Vector3) = the place; null = a sound of the own player.
   * `delay` in seconds. With `to` (Vector3) the sound moves from `at` to `to` while the take plays.
   * Does nothing before the sounds are loaded, and for a place that is too far.
   */
  function play(name, at = null, volume = 1, delay = 0, to = null) {
    const takes = buffers.get(name);
    if (!takes || quiet || ctx.state !== 'running') return;
    const [gain, ref, far] = MIX[name];
    if (at && at.distanceToSquared(camera.position) > far * far) return;
    let i = Math.floor(Math.random() * takes.length);
    if (i === lastTake.get(name)) i = (i + 1) % takes.length;      // not the same take two times in sequence
    lastTake.set(name, i);
    const source = new AudioBufferSourceNode(ctx, { buffer: takes[i], playbackRate: 0.95 + Math.random() * 0.1 });
    const out = source.connect(new GainNode(ctx, { gain: gain * volume }));
    const pan = at && panner(at, ref, far);
    (pan ? out.connect(pan) : out).connect(master);
    const t0 = ctx.currentTime + delay;
    if (pan && to) {
      const t1 = t0 + takes[i].duration / source.playbackRate.value;
      for (const [param, a, b] of [[pan.positionX, at.x, to.x], [pan.positionY, at.y, to.y], [pan.positionZ, at.z, to.z]]) {
        param.setValueAtTime(a, t0);
        param.linearRampToValueAtTime(b, t1);
      }
    }
    source.start(t0);
    played[name] = (played[name] ?? 0) + 1;
  }

  /** Starts a loop at `at`. Returns { move(at), stop() }, or null before the sounds are loaded. */
  function loop(name, at) {
    const takes = buffers.get(name);
    if (!takes) return null;
    const [gain, ref, far] = MIX[name];
    const source = new AudioBufferSourceNode(ctx, { buffer: takes[0], loop: true });
    const pan = panner(at, ref, far);
    source.connect(new GainNode(ctx, { gain })).connect(pan).connect(master);
    source.start();
    return {
      move(p) {
        pan.positionX.value = p.x;
        pan.positionY.value = p.y;
        pan.positionZ.value = p.z;
      },
      stop() { source.stop(); },
    };
  }

  /** A shot of weapon `w` (0..3). `at` = the muzzle of another player; null = the own shot. */
  function shot(w, at = null) {
    play(SHOT[w], at);
    if (!at && w < 3) play('shell', null, 1, 0.35 + Math.random() * 0.2);      // the case falls on the floor
  }

  /** A bullet hits `surface` (a class of surfaceOf, 'flesh' or 'armor') at `at`; null = the own body. */
  function impact(surface, at) {
    play(IMPACT[surface] ?? 'hit_wall', at, surface === 'soft' || surface === 'grass' ? 0.5 : 1);
    if (!at || surface === 'soft' || surface === 'grass' || surface in IMPACT) return;
    if (Math.random() < 0.3) play('wall_debris', at, 1, 0.1);
  }

  /**
   * A bullet flies the straight step from `a` along unit `d` for `len` m at `speed` m/s; `from` = the start of its leg
   * (the muzzle or the last ricochet). Within `skip` m of `from` the shot or the ricochet itself is heard. A step that
   * passes the ears: the crack of a supersonic bullet (within FLYBY_CRACK m) and the whiz (within FLYBY_WHIZ m),
   * which moves along the path past the ears: HRTF gives the side.
   */
  function flyby(a, d, len, speed, from, skip) {
    const t = _w.subVectors(camera.position, a).dot(d);
    if (t < 0 || t > len || from.distanceToSquared(camera.position) < skip * skip) return;
    _v.copy(a).addScaledVector(d, t);
    const miss = _v.distanceTo(camera.position);
    const sonic = speed > SOUND_SPEED;
    if (sonic && miss < FLYBY_CRACK) play('bullet_crack', _v, THREE.MathUtils.clamp(1.5 / (miss + 0.5), 0.2, 1));
    if (miss < FLYBY_WHIZ) {
      play('bullet_whiz', _x.copy(_v).addScaledVector(d, -FLYBY_SWEEP), (1 - miss / FLYBY_WHIZ) ** 0.7 * (sonic ? 0.6 : 1), 0,
        _y.copy(_v).addScaledVector(d, FLYBY_SWEEP));
    }
  }

  /** A bullet glanced off `surface` at `at` and flies on along `out`: the hit and the whine that flies away. */
  function ricochet(surface, at, out) {
    play(IMPACT[surface] ?? 'hit_wall', at, surface === 'soft' || surface === 'grass' ? 0.4 : 0.7);
    play('ricochet', at, 1, 0, _x.copy(at).addScaledVector(out, RICO_SWEEP));
  }

  /** A rocket glanced off a surface at `at` along `out`: a clang and a scrape. */
  function glance(at, out) {
    play('rocket_glance', at);
    play('scrape', at, 0.8, 0.03, _x.copy(at).addScaledVector(out, 3));
  }

  // ---------------------------------------------------------------- floors
  /**
   * Reads the floor finishes (parquet, linoleum, tile, asphalt, grating) from the `deco__` cells of the loaded model.
   * They are not in the collision model. Call it before the cells go into the batches. `destruction` gives the
   * collision model and tells when the house is down.
   */
  function scan(root, destruction) {
    house = destruction;
    root.updateWorldMatrix(true, true);
    // the cell nodes, at the root or below the group of a house; not their meshes (a cell of several materials has
    // meshes with the name of the cell and a number)
    root.traverse((node) => {
      if (!node.name.startsWith('deco__') || node.parent.name.startsWith('deco__')) return;
      node.traverse((o) => {
        // furniture tops are no floors (the rug is: it sounds soft)
        if (!o.isMesh || /^k16_furn_(?!carpet)/.test(o.material.name)) return;
        const pos = o.geometry.attributes.position, index = o.geometry.index;
        const surface = surfaceOf(o.material.name);
        for (let i = 0, n = index ? index.count : pos.count; i < n; i += 3) {
          _tri.a.fromBufferAttribute(pos, index ? index.getX(i) : i).applyMatrix4(o.matrixWorld);
          _tri.b.fromBufferAttribute(pos, index ? index.getX(i + 1) : i + 1).applyMatrix4(o.matrixWorld);
          _tri.c.fromBufferAttribute(pos, index ? index.getX(i + 2) : i + 2).applyMatrix4(o.matrixWorld);
          if (_tri.getNormal(_v).y < 0.9) continue;
          const { a, b, c } = _tri;
          floors.push({
            tri: _tri.clone(), y: (a.y + b.y + c.y) / 3, surface,
            x0: Math.min(a.x, b.x, c.x), x1: Math.max(a.x, b.x, c.x), z0: Math.min(a.z, b.z, c.z), z1: Math.max(a.z, b.z, c.z),
          });
        }
      });
    });
  }

  // Surface class of the floor below the feet: the floor finish, else the collision model.
  function floorAt(feet) {
    for (const f of floors) {
      if (feet.x < f.x0 || feet.x > f.x1 || feet.z < f.z0 || feet.z > f.z1 || Math.abs(feet.y - f.y) > 0.25) continue;
      if (f.tri.containsPoint(_v.set(feet.x, f.y, feet.z))) return f.surface;
    }
    _ray.origin.set(feet.x, feet.y + 0.3, feet.z);
    house.world.rayDistance(_ray, 0.8, null, _below);
    return _below.tri?.surface ?? 'plaster';
  }

  // Inside the walls of house 16 or 20, or of house 18, 14 or 22 below its roof (`k18`, `k14` and `k22` of
  // k16_meta.json and the frame of house 20, given by `shelter`).
  let k18 = null, k20 = null, k14 = null, k22 = null;
  const inRects = (rects, p) => rects.some(([x0, z0, x1, z1]) => p.x > x0 && p.x < x1 && p.z > z0 && p.z < z1);
  const indoors = (p) => (p.x > 0 && p.x < 64 && p.z > 0 && p.z < 9.8) || (!!k18 && p.y < k18.roof - 0.3 && inRects(k18.boxes, p))
    || (!!k20 && k20.inside(p.x, p.z)) || (!!k14 && p.y < k14.roof - 0.3 && inRects(k14.boxes, p))
    || (!!k22 && p.y < k22.roof - 0.3 && inRects(k22.boxes, p));
  // The floor of a loggia of house 18 is under the roof too: it stays dry.
  const onLoggia = (p) => !!k18 && p.y > k18.floors.F1 - 0.5 && p.y < k18.roof - 0.3 && inRects(k18.loggias, p);

  /**
   * Steps of one player. Returns the function to call in each frame with the feet position:
   * move(feet, dt, crouched, onFloor, onLadder). `own` = the own player: the sounds have no direction, and a jump
   * and a landing have a sound. For another player `onFloor` is not known: omit it.
   */
  function walker(own) {
    const prev = new THREE.Vector3(Infinity, 0, 0);
    let walked = 0, climbed = 0, air = false, fall = 0, low = false;
    return (feet, dt, crouched, onFloor = null, onLadder = false) => {
      if (dt <= 0) return;
      const run = Math.hypot(feet.x - prev.x, feet.z - prev.z), vy = (feet.y - prev.y) / dt;
      prev.copy(feet);
      if (!(run < 1)) {          // the first frame, a new place after a death
        walked = 0;
        air = false;
        low = crouched;
        return;
      }
      const at = own ? null : feet;
      if (low !== crouched) {
        low = crouched;
        play('cloth', at);
      }
      if (onLadder) {
        air = false;
        climbed += Math.abs(vy) * dt;
        if (climbed > 0.3) {     // one rung
          climbed = 0;
          play('step_ladder', at);
        }
        return;
      }
      const floor = onFloor ?? Math.abs(vy) < 3.5;
      if (own && !air && !floor && vy > 2) play('jump');
      if (own && air && floor && fall < -3) play('land', null, Math.min(1, -fall / 8));
      air = !floor;
      if (!floor) {
        fall = vy;
        return;
      }
      walked += run;
      const speed = run / dt;
      if (walked < 0.7 + 0.16 * speed) return;      // the stride becomes longer with the speed
      walked = 0;
      const surface = floorAt(feet);
      const wet = water?.(feet) || (wetness > 0.5 && !indoors(feet) && !onLoggia(feet) && surface !== 'wood' && surface !== 'grass');
      play(wet ? 'step_wet' : STEP[surface] ?? 'step_concrete', at, THREE.MathUtils.clamp(speed / 5, 0.3, 1) * (crouched ? 0.5 : 1));
    };
  }

  // ---------------------------------------------------------------- each frame
  function doorSounds() {
    if (doorAngles.length !== doors.length) {
      doorAngles = Float32Array.from(doors, (d) => d.angle);
      return;
    }
    for (let i = 0; i < doors.length; i++) {
      const d = doors[i];
      if (d.angle === doorAngles[i]) continue;
      // the latch at the start of the opening and at the end of the closing
      if (doorAngles[i] === 0 || d.angle === 0) {
        const heavy = d.kind === 'entrance' || d.kind === 'basement' ? 1 : 0.7;
        _w.copy(d.at).y += 1;
        if (d.angle === 0) play('door_close', _w, heavy);
        else {
          play('door_open', _w, heavy);
          if (Math.random() < 0.4) play('door_creak', _w, heavy, 0.1);
        }
      }
      doorAngles[i] = d.angle;
    }
  }

  /** Moves the ears to the camera, and plays the doors and the rain. Call it in each frame. */
  function update() {
    if (!rainGain) return;
    const now = ctx.currentTime, l = ctx.listener, p = camera.position;
    _v.set(0, 0, -1).applyQuaternion(camera.quaternion);
    _w.set(0, 1, 0).applyQuaternion(camera.quaternion);
    if (l.positionX) {
      l.positionX.value = p.x;
      l.positionY.value = p.y;
      l.positionZ.value = p.z;
      l.forwardX.value = _v.x;
      l.forwardY.value = _v.y;
      l.forwardZ.value = _v.z;
      l.upX.value = _w.x;
      l.upY.value = _w.y;
      l.upZ.value = _w.z;
    } else {                     // Firefox
      l.setPosition(p.x, p.y, p.z);
      l.setOrientation(_v.x, _v.y, _v.z, _w.x, _w.y, _w.z);
    }
    const inside = indoors(p);
    const mix = rainLevel > 0 ? (0.65 + rainLevel) * (inside ? RAIN_INDOORS : 1) : 0;
    if (Math.abs(mix - rainMix) > 0.01 || inside !== rainInside) {
      rainMix = mix;
      rainInside = inside;
      rainGain.gain.setTargetAtTime(mix * MIX.rain_loop[0], now, 0.4);
      rainFilter.frequency.setTargetAtTime(inside ? 700 : 20000, now, 0.4);
    }
    doorSounds();
  }

  return {
    load, scan, update, play, loop, shot, impact, flyby, ricochet, glance, walker,
    /**
     * House 18 (`k18` of k16_meta.json): `boxes`, `loggias`, `roof`, `floors`. House 20: its frame (house20.js).
     * House 14 (`k14` of k16_meta.json): `boxes`, `roof`.
     */
    shelter(house18, frame20, house14, house22) {
      k18 = house18;
      k20 = frame20;
      k14 = house14;
      k22 = house22;
    },
    /** `fn(feet)`: a foot (game point) in the water of the pond (pond.js `wading`): the step sounds wet. */
    water(fn) {
      water = fn;
    },
    /** The weather: `rain` 0..1 sets the volume of the rain, `wet` above 0.5 makes the steps on the street wet. */
    weather(rain, wet) {
      rainLevel = rain;
      wetness = wet;
    },
    state: () => ({ context: ctx?.state ?? 'none', sounds: buffers.size, floors: floors.length, raining: rainLevel > 0, played: { ...played } }),
    /** `on` = `play` makes no sound (the warm-up of the loading). */
    silent(on) { quiet = on; },
  };
}
