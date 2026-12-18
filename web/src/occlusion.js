import * as THREE from 'three';

// Occlusion culling of the main view.
//
// The static building is in cells (one section or block x one level), and each instance of a batch belongs to one
// cell (`batch.userData.cells`: the occluder of each instance id, -1 = never hidden). The plants of one entrance are
// an occluder too (props.js). Each occluder has a box round all its instances; each house has a box round all its
// occluders. A box is drawn without colour and without depth write after the opaque world, in a WebGL query that
// tells if a sample of the box passed the depth test. The answer comes 1 or 2 frames later. A box without a passed
// sample in `HIDE_AFTER` answers in a row is hidden: its instances are not drawn in the main view, and lights.js does
// not draw the fixtures of its cell. A house whose box is hidden has no other boxes in the view.
//
// What keeps the picture right:
// - An answer tells only about the part of a box that was in the view of its frame. If all instances of the box were
//   in that view (`whole`), the answer is true for each view direction from that place: a turn of the camera does
//   not change what a wall hides. Else it is true only for the directions of that view: the box stays hidden only
//   while its part in the view of this frame is inside the view of the answer (`covered`). Thus no cell is missing
//   at the edge of the picture after a turn, a step to the side or a zoom out.
// - A box outside the view gets no answer that counts: its cell is drawn again at once.
// - A hidden box is asked in each frame: its cell comes back 1 or 2 frames after the first sample of the box shows
//   (the box is `PAD` larger than its instances, and larger for a box far away).
// - The camera in a box (or `NEAR` m from it): the cell is drawn.
// - A fast move, a jump of the camera, a new wall hole, a door or a drape that moves near the camera: all is drawn
//   for `HOLD_S` seconds (`hold`). A house that falls or is a ruin is always drawn.
// - The other cameras (shadow maps, the picture in the scope) draw all instances: the batches show their hidden
//   instances for these passes.
//
// The visibility flags of the instances (`setVisibleAt`) of a batch with `userData.cells` belong to this module.

export const OCC_LAYER = 27;        // the boxes: only the main camera has this layer
const PAD = 0.25;                   // a box is this much larger than its instances (m)
const FAR_PAD = 0.02;               // and a box far away by this for each metre to it (1.1°): a far cell that comes out
                                    // from behind a near wall edge shows about 1 frame later than its box
const NEAR = 0.6;                   // the camera nearer to a box than this: the cell is drawn (the near plane cuts the box)
const HIDE_AFTER = 2;               // answers "no sample" in a row before a box is hidden
const STALE = 4;                    // frames: an older answer hides nothing
const VISIBLE_EVERY = 4;            // a box that is not hidden is asked each 4th frame
const HOLD_S = 0.3;                 // seconds without hidden cells after a hold
const FAST = 12;                    // m/s: a camera faster than this holds
const VIEWS = 16;                   // the views of the last frames that are kept (more than STALE + the wait for an answer)
const EDGE = 1e-4;                  // tangent of an angle (0.006°): a view that is this much smaller covers still

/**
 * @param {object} o
 * @param {THREE.WebGLRenderer} o.renderer
 * @param {THREE.PerspectiveCamera} o.camera   the main camera (a child of the scene: its place is a game point)
 * @param {object[]} o.houses               houses.js
 * @param {object} o.destruction            destruction.js (`house(h)`: `holes`, `collapsing`, `ruined`)
 * @param {object} o.lights                 lights.js (`occlude`)
 * @param {THREE.BatchedMesh[]} o.batches   the batches with `userData.cells`, children of the group of their house
 * @returns {{ update(dt: number): void, hold(): void, reset(): void, state(): object, enabled: boolean, debug: boolean }}
 */
export function setupOcclusion({ renderer, camera, houses, destruction, lights, batches }) {
  const gl = /** @type {WebGL2RenderingContext} */ (renderer.getContext());
  const QUERY = gl.ANY_SAMPLES_PASSED_CONSERVATIVE;
  camera.layers.enable(OCC_LAYER);
  // transparent with the order -1: after all opaque objects, before the tulle (order 1, it writes depth) and the glass
  const MAT = new THREE.MeshBasicMaterial({ colorWrite: false, depthWrite: false, transparent: true, fog: false });
  const UNIT = new THREE.BoxGeometry(1, 1, 1);
  const all = [];                  // all occluders
  let frame = 0, gen = 0, holdT = 0, enabled = false, queries = 0, unhides = 0, lastHoles = 0;
  const lens = camera.projectionMatrix.elements;

  // ---------------------------------------------------------------- the views of the last frames
  // `eye`, `turn` = the place and the turn of the camera; `tx`, `ty` = the tangents of half its field of view.
  // `quad`, `slab`, `ok` = this view against the view of the frame `seen` (see `relate`).
  const views = Array.from({ length: VIEWS }, () => ({
    frame: -1, eye: new THREE.Vector3(), turn: new THREE.Quaternion(), tx: 1, ty: 1, seen: -1, ok: false, quad: new Float64Array(8), slab: new Float64Array(4),
  }));
  let now = views[0];
  const _q = new THREE.Quaternion(), _d = new THREE.Vector3(), _view = new THREE.Matrix4(), _one = new THREE.Vector3(1, 1, 1);
  // The old view `v` in the view of this frame: `quad` = its 4 corners (bottom left, bottom right, top right, top
  // left) as x / depth and y / depth of this camera; `slab` = how far the step of the eye since then moved each side
  // plane of `v` outward (bottom, right, top, left; m): the points in such a slab were not in the view `v`.
  // false = the old view is not in front of this camera (a turn of about 90° or more).
  function relate(v) {
    if (v.seen === frame) return v.ok;
    v.seen = frame;
    v.ok = false;
    _q.copy(now.turn).invert();
    for (let i = 0; i < 4; i++) {
      _d.set(i === 1 || i === 2 ? v.tx : -v.tx, i >= 2 ? v.ty : -v.ty, -1).applyQuaternion(v.turn).applyQuaternion(_q);
      if (_d.z > -0.05) return false;
      v.quad[2 * i] = -_d.x / _d.z;
      v.quad[2 * i + 1] = -_d.y / _d.z;
    }
    _d.copy(now.eye).sub(v.eye).applyQuaternion(_q.copy(v.turn).invert());
    const hx = Math.hypot(1, v.tx), hy = Math.hypot(1, v.ty);
    v.slab[0] = Math.max(0, (_d.z * v.ty - _d.y) / hy);
    v.slab[1] = Math.max(0, (_d.z * v.tx + _d.x) / hx);
    v.slab[2] = Math.max(0, (_d.z * v.ty + _d.y) / hy);
    v.slab[3] = Math.max(0, (_d.z * v.tx - _d.x) / hx);
    return v.ok = true;
  }
  // The part of the instances of `o` that is in the view of this frame was in the view of its last answer.
  // The part in the view: the rectangle round the corners of the box (and of its cut with the near plane) on the
  // screen. It must be in the quad of the old view, and off each edge of it by the angle of the slab of that edge at
  // the distance of the box.
  const _c = new Float64Array(24);
  function covered(o, site) {
    const v = views[o.at % VIEWS];
    if (v.frame !== o.at || !relate(v)) return false;
    const { min, max } = o.inner, cam = site.cam.elements, zn = -camera.near;
    let x0 = Infinity, x1 = -Infinity, y0 = Infinity, y1 = -Infinity;
    const add = (x, y, z) => {
      const u = -x / z, w = -y / z;
      if (u < x0) x0 = u;
      if (u > x1) x1 = u;
      if (w < y0) y0 = w;
      if (w > y1) y1 = w;
    };
    for (let i = 0; i < 8; i++) {
      const x = i & 1 ? max.x : min.x, y = i & 2 ? max.y : min.y, z = i & 4 ? max.z : min.z;
      _c[3 * i] = cam[0] * x + cam[4] * y + cam[8] * z + cam[12];
      _c[3 * i + 1] = cam[1] * x + cam[5] * y + cam[9] * z + cam[13];
      _c[3 * i + 2] = cam[2] * x + cam[6] * y + cam[10] * z + cam[14];
    }
    for (let i = 0; i < 8; i++) {
      const zi = _c[3 * i + 2];
      if (zi < zn) add(_c[3 * i], _c[3 * i + 1], zi);
      for (let bit = 1; bit < 8; bit <<= 1) {
        const j = i | bit;
        if (j === i) continue;
        const zj = _c[3 * j + 2];
        if ((zi < zn) === (zj < zn)) continue;
        const t = (zn - zi) / (zj - zi);
        add(_c[3 * i] + t * (_c[3 * j] - _c[3 * i]), _c[3 * i + 1] + t * (_c[3 * j + 1] - _c[3 * i + 1]), zn);
      }
    }
    x0 = Math.max(x0, -now.tx); x1 = Math.min(x1, now.tx);
    y0 = Math.max(y0, -now.ty); y1 = Math.min(y1, now.ty);
    if (x0 > x1 || y0 > y1) return true;        // no part of it is in the view
    // an angle `a` at the edge of the view is at most a * (1 + tx² + ty²) on the screen (x / depth)
    const k = 1.1 * (1 + now.tx * now.tx + now.ty * now.ty) / Math.max(0.3, o.inner.distanceToPoint(site.eye));
    const quad = v.quad;
    for (let i = 0; i < 4; i++) {
      const j = (i + 1) & 3, ax = quad[2 * i], ay = quad[2 * i + 1], ex = quad[2 * j] - ax, ey = quad[2 * j + 1] - ay;
      const off = (v.slab[i] * k - EDGE) * Math.hypot(ex, ey);
      // the corner of the rectangle that is the farthest out at this edge
      const px = ey > 0 ? x1 : x0, py = ex > 0 ? y0 : y1;
      if (ex * (py - ay) - ey * (px - ax) < off) return false;
    }
    return true;
  }

  // All corners of `box` (frame of `group`) are in the view of `cam`.
  const _clip = new THREE.Matrix4(), _v = new THREE.Vector4();
  function inView(box, group, cam) {
    _clip.multiplyMatrices(cam.projectionMatrix, cam.matrixWorldInverse).multiply(group.matrixWorld);
    for (let i = 0; i < 8; i++) {
      _v.set(i & 1 ? box.max.x : box.min.x, i & 2 ? box.max.y : box.min.y, i & 4 ? box.max.z : box.min.z, 1).applyMatrix4(_clip);
      if (Math.abs(_v.x) > _v.w || Math.abs(_v.y) > _v.w || Math.abs(_v.z) > _v.w) return false;
    }
    return true;
  }

  // ---------------------------------------------------------------- occluders
  function occluder(group, inner, index) {
    const box = inner.clone().expandByScalar(PAD);
    const mesh = new THREE.Mesh(UNIT, MAT);
    // `inner` = the box of the instances, `box` = the box that is drawn. The last answer: `zero` = answers "no sample"
    // in a row, `last` = its frame, `at` = the frame of its query, `whole` = all instances were in the view then.
    // (`askAt`, `askWhole`: of the query that has no answer yet.)
    const o = { inner, box, mesh, size: inner.getSize(new THREE.Vector3()), q: gl.createQuery(), pending: false, open: false, gen: 0, zero: 0, last: -99, at: -1, whole: false, askAt: -1, askWhole: false, hidden: false, index };
    inner.getCenter(mesh.position);
    mesh.matrixAutoUpdate = false;
    mesh.layers.set(OCC_LAYER);
    mesh.renderOrder = -1;
    mesh.visible = false;
    mesh.onBeforeRender = (_r, _scene, cam) => {
      if (cam !== camera || o.pending) return;
      gl.beginQuery(QUERY, o.q);
      o.open = true;
      o.askAt = frame;
      o.askWhole = inView(inner, group, cam);
    };
    mesh.onAfterRender = () => {
      if (!o.open) return;
      gl.endQuery(QUERY);
      o.open = false;
      o.pending = true;
      o.gen = gen;
      queries++;
    };
    group.add(mesh);
    all.push(o);
    return o;
  }

  // The hidden instances of a batch for one pass of another camera: shown, then hidden again.
  function flip(rec, on) {
    const { batch, hid } = rec;
    for (let i = 0; i < hid.length; i++) if (hid[i]) batch.setVisibleAt(i, on);
    if (on) unhides++;
  }
  const proto = THREE.BatchedMesh.prototype;
  function track(batch) {
    const cells = batch.userData.cells;
    const rec = { batch, cells, hid: new Uint8Array(cells.length), count: 0 };
    // `BatchedMesh.onBeforeShadow` does not call `onBeforeRender`: 2 wrappers
    batch.onBeforeShadow = function (...a) {
      if (rec.count) flip(rec, true);
      proto.onBeforeShadow.apply(this, a);
      if (rec.count) flip(rec, false);
    };
    batch.onBeforeRender = function (r, scene, cam, ...rest) {
      const others = rec.count > 0 && cam !== camera;
      if (others) flip(rec, true);
      proto.onBeforeRender.call(this, r, scene, cam, ...rest);
      if (others) flip(rec, false);
    };
    return rec;
  }

  // each house: `occ[i]` = the occluder i (a cell, or the plants of an entrance), `body` = the box of the whole house;
  // `eye` = the camera in the frame of the house, `cam` = frame of the house -> frame of the camera (this frame)
  const _box = new THREE.Box3(), _m = new THREE.Matrix4();
  const sites = houses.map((house, h) => {
    const recs = [], boxes = [];
    for (const batch of batches) {
      if ((batch.material.userData.house ?? 0) !== h) continue;
      const rec = track(batch);
      recs.push(rec);
      for (let i = 0; i < rec.cells.length; i++) {
        const c = rec.cells[i];
        if (c < 0) continue;
        batch.getBoundingBoxAt(batch.getGeometryIdAt(i), _box).applyMatrix4(batch.getMatrixAt(i, _m));
        (boxes[c] ??= new THREE.Box3()).union(_box);
      }
    }
    const whole = new THREE.Box3();
    for (const b of boxes) if (b) whole.union(b);
    const occ = boxes.map((b, i) => occluder(house.group, b, i));      // a hole in `boxes` stays a hole
    return { house, h, recs, occ, body: whole.isEmpty() ? null : occluder(house.group, whole, h), off: true, eye: new THREE.Vector3(), cam: new THREE.Matrix4() };
  });

  // the instances and the fixtures of a house follow `hidden` of its occluders
  function apply(site) {
    const occ = site.occ;
    for (const rec of site.recs) {
      const { batch, cells, hid } = rec;
      for (let i = 0; i < cells.length; i++) {
        const c = cells[i], want = c >= 0 && occ[c].hidden ? 1 : 0;
        if (want === hid[i]) continue;
        hid[i] = want;
        rec.count += want ? 1 : -1;
        batch.setVisibleAt(i, !want);
      }
    }
    lights.occlude(site.h, (cell) => !!occ[cell]?.hidden);
  }
  function showAll() {
    for (const site of sites) {
      let changed = false;
      for (const o of site.occ) {
        if (!o) continue;
        changed ||= o.hidden;
        o.hidden = false;
        o.mesh.visible = false;
      }
      if (site.body) {
        site.body.hidden = false;
        site.body.mesh.visible = false;
      }
      if (changed) apply(site);
    }
  }
  /** Nothing is hidden for `HOLD_S` seconds; the answers before this call do not count. */
  function hold(seconds = HOLD_S) {
    holdT = seconds;
    gen++;
    for (const o of all) o.zero = 0;
  }

  const inside = (o, p) => {
    const a = o.box.min, b = o.box.max;
    return p.x > a.x - NEAR && p.x < b.x + NEAR && p.y > a.y - NEAR && p.y < b.y + NEAR && p.z > a.z - NEAR && p.z < b.z + NEAR;
  };
  const hides = (o, site) => o.zero >= HIDE_AFTER && frame - o.last <= STALE && (o.whole || covered(o, site));
  // a hidden box and a box with its first answer "no sample" are asked in each frame, the others each 4th frame
  const ask = (o, n) => o.hidden || (o.zero > 0 && o.zero < HIDE_AFTER) || (frame + n) % VISIBLE_EVERY === 0;
  // The box of `o` is drawn in this frame or not; `p` = the camera in the frame of its house.
  function draw(o, on, p) {
    o.mesh.visible = on;
    if (!on) return;
    const pad = 2 * Math.max(PAD, FAR_PAD * o.inner.distanceToPoint(p));
    o.mesh.scale.set(o.size.x + pad, o.size.y + pad, o.size.z + pad);
    o.mesh.updateMatrix();
  }

  /** Each frame, when the camera has its place, its turn and its field of view of this frame, before the frame is drawn. */
  function update(dt) {
    frame++;
    queries = 0;
    if (!enabled) return;
    const eye = camera.position, was = now;
    now = views[frame % VIEWS];
    now.frame = frame;
    now.eye.copy(eye);
    now.turn.copy(camera.quaternion);
    now.tx = 1 / lens[0];
    now.ty = 1 / lens[5];
    let holes = 0;
    for (const site of sites) holes += destruction.house(site.h).holes.length;
    if (eye.distanceTo(was.eye) > FAST * dt || holes !== lastHoles) hold();
    lastHoles = holes;
    for (const o of all) {
      if (!o.pending || !gl.getQueryParameter(o.q, gl.QUERY_RESULT_AVAILABLE)) continue;
      o.pending = false;
      if (o.gen !== gen) continue;
      o.last = frame;
      o.zero = gl.getQueryParameter(o.q, gl.QUERY_RESULT) ? 0 : o.zero + 1;
      o.at = o.askAt;
      o.whole = o.askWhole;
    }
    _view.compose(eye, camera.quaternion, _one).invert();
    for (const site of sites) {
      const A = site.body;
      if (!A) continue;
      const D = destruction.house(site.h), house = site.house;
      const off = site.off = holdT > 0 || D.collapsing || D.ruined;
      const [x, z] = house.local(eye.x, eye.z), p = site.eye.set(x, eye.y - house.y, z);
      site.cam.multiplyMatrices(_view, house.group.matrixWorld);
      const out = !off && !inside(A, p);
      A.hidden = out && hides(A, site);
      draw(A, out && ask(A, site.h), p);
      let changed = false;
      for (const o of site.occ) {
        if (!o) continue;
        const far = !off && !inside(o, p);
        const hidden = !off && (A.hidden || (far && hides(o, site)));
        changed ||= hidden !== o.hidden;
        o.hidden = hidden;
        draw(o, far && !A.hidden && ask(o, o.index), p);
      }
      if (changed) apply(site);
    }
    holdT -= dt;
  }

  return {
    update,
    hold: () => hold(),
    /** All is drawn now; the boxes are asked again from the next frame. */
    reset() {
      hold(0);
      showAll();
    },
    /** `false` = no box is drawn and nothing is hidden (it starts so: main.js switches it on after the warm-up). */
    get enabled() { return enabled; },
    set enabled(on) {
      enabled = !!on;
      hold(0);
      showAll();
      now.eye.copy(camera.position);
    },
    /** The boxes that are asked as wire frames (the answers are then those of the lines). */
    get debug() { return MAT.wireframe; },
    set debug(on) { MAT.colorWrite = MAT.wireframe = !!on; },
    /**
     * `hold` = nothing is hidden now; `queries` = the boxes drawn in the last frame; `unhides` = passes of other
     * cameras that showed the hidden instances of a batch; for each house `off` (it falls, is a ruin, or a hold),
     * `hidden` (the whole house), `cells` and `hiddenCells` (its occluders).
     */
    state: () => ({
      enabled, hold: holdT > 0, queries, unhides,
      houses: sites.map((s) => ({ off: s.off, hidden: !!s.body?.hidden, cells: s.occ.reduce((n, o) => n + !!o, 0), hiddenCells: s.occ.reduce((n, o) => n + !!o?.hidden, 0) })),
    }),
  };
}
