import * as THREE from 'three';
import * as SkeletonUtils from 'three/addons/utils/SkeletonUtils.js';
import { asset } from './assets.js';
import { RAW, CAPS, capLevels, withIndex, setLevel, positionsOf, valuesOf, decodeLevels, lookLevelsAsync } from './lod.js';

// Characters: MPFB2 humans (CC0) in 8 looks, animated by retargeted Quaternius mocap (CC0), built by
// blender/build_chars.py (chars_m.glb, chars_f.glb, chars_meta.json). Weapons come from weapons.glb
// (blender/build_props.py).
//
// One clone of a body file per remote player (`Actor`): the look selects the visible clothes, a vertex attribute
// (`_FEATURE_ID_0`, bit = look) hides the skin under them. Hits paint wounds into a per-actor canvas that the materials blend
// over their colour map, springs on the bones make the body flinch, and a kill turns the body into a Rapier ragdoll.
// The local player sees the arms of its own look (`createFirstPerson`), drawn by a second camera on its own layer.

export const WEAPON_IDS = ['pm', 'ak74m', 'svd', 'rpg7'];
const FP_BIT = 1 << 15;
const LOOPS = ['Idle', 'Walk', 'Jog', 'Sprint', 'CrouchIdle', 'CrouchWalk', 'Jump'];
const LOWER_BONES = /^(pelvis|thigh_[lr]|calf_[lr]|foot_[lr]|ball_[lr]|Root)$/;
const SPINE = ['spine_01', 'spine_02', 'spine_03'];
const UP = new THREE.Vector3(0, 1, 0);
const FAR = 90, NEAR_ANIM = 30;
const SHADOW_NEAR = 12;     // nearer than this a character is drawn also behind the camera: its shadow is in the view
const SHADOW_LAYER = 3;     // the body that casts the shadow of the own player: only the shadow cameras see it (lights.js)
const HAIR = /^(eye|short|ponytail|bob|long|braid|afro)/;      // the meshes of the eyes and of the hair

// The triangles of `g` that the mask `hide` leaves: the fragment shader drops a triangle with a hidden vertex
// (`int(k16mask + 0.5)`: the same rounding here).
function visibleIndex(g, hide) {
  const mask = g.attributes.k16mask, index = g.index.array;
  if (!mask) return index;
  const out = new index.constructor(index.length);
  let n = 0;
  for (let i = 0; i < index.length; i += 3) {
    const a = index[i], b = index[i + 1], c = index[i + 2];
    if ((Math.round(mask.getX(a)) | Math.round(mask.getX(b)) | Math.round(mask.getX(c))) & hide) continue;
    out[n++] = a; out[n++] = b; out[n++] = c;
  }
  return n === index.length ? index : out.slice(0, n);
}

// Hit capsules: from the head of bone `a` to the head of bone `b` (or `ext` metres past it along a→b), radius `r`.
// `head` runs 0.22 m from the head bone in the direction neck → head.
const BODY = [
  { part: 'pelvis', a: 'pelvis', b: 'spine_01', r: 0.15, mass: 12 },
  { part: 'chest', a: 'spine_02', b: 'neck_01', r: 0.17, mass: 22 },
  { part: 'head', a: 'head', from: 'neck_01', len: 0.22, r: 0.10, mass: 5 },
  { part: 'upperarm_l', a: 'upperarm_l', b: 'lowerarm_l', r: 0.055, mass: 2.2 },
  { part: 'upperarm_r', a: 'upperarm_r', b: 'lowerarm_r', r: 0.055, mass: 2.2 },
  { part: 'lowerarm_l', a: 'lowerarm_l', b: 'hand_l', ext: 0.08, r: 0.045, mass: 1.6 },
  { part: 'lowerarm_r', a: 'lowerarm_r', b: 'hand_r', ext: 0.08, r: 0.045, mass: 1.6 },
  { part: 'thigh_l', a: 'thigh_l', b: 'calf_l', r: 0.085, mass: 8.5 },
  { part: 'thigh_r', a: 'thigh_r', b: 'calf_r', r: 0.085, mass: 8.5 },
  { part: 'calf_l', a: 'calf_l', b: 'foot_l', r: 0.06, mass: 4.5 },
  { part: 'calf_r', a: 'calf_r', b: 'foot_r', r: 0.06, mass: 4.5 },
];
const PART_INDEX = Object.fromEntries(BODY.map((b, i) => [b.part, i]));
// ragdoll: the body that moves each bone (fingers and toes keep their local pose)
const BONE_BODY = {
  pelvis: 'pelvis', spine_01: 'pelvis', spine_02: 'chest', spine_03: 'chest', clavicle_l: 'chest', clavicle_r: 'chest',
  neck_01: 'head', head: 'head',
  upperarm_l: 'upperarm_l', upperarm_r: 'upperarm_r', lowerarm_l: 'lowerarm_l', lowerarm_r: 'lowerarm_r', hand_l: 'lowerarm_l', hand_r: 'lowerarm_r',
  thigh_l: 'thigh_l', thigh_r: 'thigh_r', calf_l: 'calf_l', calf_r: 'calf_r', foot_l: 'calf_l', foot_r: 'calf_r', ball_l: 'calf_l', ball_r: 'calf_r',
};
// [parent body, child body, joint bone, kind, limit of each angular axis of a ball joint (rad, from the death pose)]
const JOINTS = [
  ['pelvis', 'chest', 'spine_02', 'ball', 0.5], ['chest', 'head', 'neck_01', 'ball', 0.6],
  ['chest', 'upperarm_l', 'upperarm_l', 'ball', 1.5], ['chest', 'upperarm_r', 'upperarm_r', 'ball', 1.5],
  ['pelvis', 'thigh_l', 'thigh_l', 'ball', 1.2], ['pelvis', 'thigh_r', 'thigh_r', 'ball', 1.2],
  ['upperarm_l', 'lowerarm_l', 'lowerarm_l', 'elbow'], ['upperarm_r', 'lowerarm_r', 'lowerarm_r', 'elbow'],
  ['thigh_l', 'calf_l', 'calf_l', 'knee'], ['thigh_r', 'calf_r', 'calf_r', 'knee'],
];

// Per weapon: hit flinch (rad/s), ragdoll impulse (N·s), blood scale, first-person recoil (back m, pitch rad, yaw rad)
const WEAPON_FX = {
  pm: { flinch: 3.5, push: 18, recoil: [0.03, 0.08, 0], hitWeight: 0.8 },
  ak74m: { flinch: 4.5, push: 25, recoil: [0.02, 0.04, 0.015], hitWeight: 1 },
  svd: { flinch: 9, push: 60, recoil: [0.06, 0.15, 0], hitWeight: 1 },
  rpg7: { flinch: 6, push: 40, recoil: [0.08, 0.10, 0], hitWeight: 1 },
};
// Flinch spread over the bones per hit part.
const FLINCH = {
  chest: [['spine_01', 0.3], ['spine_02', 0.4], ['spine_03', 0.3]],
  head: [['neck_01', 0.4 * 1.6], ['head', 0.6 * 1.6]],
  pelvis: [['pelvis', 0.5], ['spine_01', 0.3]],
};
const SPRING_K = 220, SPRING_C = 16;

const _v = new THREE.Vector3(), _w = new THREE.Vector3(), _a = new THREE.Vector3(), _b = new THREE.Vector3();
const _c = new THREE.Vector3(), _q = new THREE.Quaternion(), _q2 = new THREE.Quaternion(), _m = new THREE.Matrix4();
const _m2 = new THREE.Matrix4(), _s = new THREE.Vector3(), _sphere = new THREE.Sphere(), _box = new THREE.Box3();
const _e = new THREE.Euler(), _q3 = new THREE.Quaternion(), _hipPos = new THREE.Vector3();

// The sight line of each weapon, in the space of the weapon root (three axes, metres; from blender/build_props.py,
// Blender (x, y, z) mm -> three (x, z, -y)): x, y = the line through the sights along -Z; eye = z of the eye on it;
// sway = amplitude of the breath sway in the sights (rad); lens = the eye lens of the scope (z, radius);
// lift = the first-person weapon sits this much higher in the hand (m): the wrist of the aim pose is level with the
// slide and would hide the sights.
const SIGHTS = {
  pm: { x: 0, y: 0.0155, eye: 0.58, sway: 0.0045, lift: 0.04 },                         // front sight top z 15.5 mm
  ak74m: { x: 0, y: 0.038, eye: 0.15, sway: 0.003 },                                   // front post top z 38 mm
  svd: { x: -0.004, y: 0.072, eye: 0.218, sway: 0.0035, lens: { z: 0.1505, r: 0.0142 } }, // PSO-1 axis, eye relief 68 mm
  rpg7: { x: 0, y: 0.056, eye: 0.30, sway: 0.005 },                                    // folding iron sights top z 58 mm
};
const HOLD_MAX = 4, HOLD_TIRED = 3;     // s: breath held at most; s of heavier sway after it

// ---------------------------------------------------------------- materials
const ACTOR_VERTEX = `
attribute float k16mask;
uniform int k16Hide;
varying float vK16Hide;
varying vec2 vK16Uv;
`;
const ACTOR_FRAGMENT = `
uniform sampler2D k16Wound;
varying float vK16Hide;
varying vec2 vK16Uv;
`;

const clearPixel = new THREE.DataTexture(new Uint8Array([0, 0, 0, 0]), 1, 1);
clearPixel.needsUpdate = true;

const SOFT = /hair|eyebrow|eyelash|ponytail|bob0|short0|long0|braid|afro/i;      // the soft materials (hair cards)
let hairA2C = false;
function setHair(m, a2c) {
  m.alphaToCoverage = a2c;
  m.transparent = !a2c;
  m.depthWrite = a2c;
  m.alphaTest = a2c ? 0 : 0.02;
  m.needsUpdate = true;
}

/** Starts the downloads of the character and weapon files (main.js: at the start of the loading). `loader`: gltf.js. */
export function fetchActorFiles(loader) {
  return Promise.all([
    ...['chars_m.glb', 'chars_f.glb', 'weapons.glb'].map((n) => loader.loadAsync(asset(n))),
    fetch(asset('chars_meta.json')).then((r) => r.json()),
    new THREE.ImageLoader().loadAsync(asset('fx/decals.png')),
  ]);
}

/** A clone of a character material with the clothing mask and the wound overlay. */
function actorMaterial(src, hide) {
  const m = src.clone();
  const u = { k16Hide: { value: hide }, k16Wound: { value: clearPixel } };
  m.userData.k16 = u;
  // hair cards: soft strands need blending (an alpha test leaves a bald, speckled scalp); no depth write, drawn last.
  // With the 4 × MSAA of the view (option `aa`): alpha-to-coverage, no sorting (setHairCoverage).
  if (SOFT.test(src.name)) {
    m.userData.hair = true;
    m.side = THREE.DoubleSide;
    setHair(m, hairA2C);
  }
  m.onBeforeCompile = (s) => {
    Object.assign(s.uniforms, u);
    s.vertexShader = ACTOR_VERTEX + s.vertexShader.replace('#include <uv_vertex>',
      '#include <uv_vertex>\nvK16Uv = uv;\nvK16Hide = (int(k16mask + 0.5) & k16Hide) != 0 ? 1.0 : 0.0;');
    s.fragmentShader = ACTOR_FRAGMENT + s.fragmentShader
      .replace('#include <clipping_planes_fragment>', '#include <clipping_planes_fragment>\nif (vK16Hide > 0.001) discard;\nvec4 k16wd = texture2D(k16Wound, vK16Uv);')
      .replace('#include <map_fragment>', '#include <map_fragment>\ndiffuseColor.rgb = mix(diffuseColor.rgb, k16wd.rgb, k16wd.a);')
      .replace('#include <roughnessmap_fragment>', '#include <roughnessmap_fragment>\nroughnessFactor = mix(roughnessFactor, 0.3, k16wd.a * 0.8);');
  };
  m.customProgramCacheKey = () => 'k16actor';
  return m;
}

// weapons.glb marks its empties with extras `role` (the loader makes node names unique: muzzle, muzzle_1, ...)
const findNode = (root, role) => {
  let hit = null;
  root.traverse((o) => { if (!hit && o.userData.role === role) hit = o; });
  return hit;
};

// ---------------------------------------------------------------- loading
export async function loadActors({ scene, camera, physics, fx, fpLayer, scope, light, lods, onProgress, files }) {
  const [m, f, wf, meta, decals] = await files;
  // chars_m.glb and chars_f.glb contain the same vest, eye and shoe maps: one GPU texture for each content
  const texKey = (t) => {
    const d = t.mipmaps?.[0]?.data;
    if (!d) return null;
    let h = 2166136261;
    for (let i = 0; i < d.length; i++) h = Math.imul(h ^ d[i], 16777619);
    return `${t.image.width}x${t.image.height}:${d.length}:${h >>> 0}`;
  };
  const seenTex = new Map();
  for (const s of [m.scene, f.scene]) s.traverse((o) => {
    if (!o.isMesh) return;
    for (const slot of ['map', 'normalMap', 'roughnessMap', 'metalnessMap', 'aoMap', 'emissiveMap']) {
      const t = o.material[slot], k = t && texKey(t);
      if (!k) continue;
      const first = seenTex.get(k);
      if (first && first !== t) { o.material[slot] = first; t.dispose(); } else seenTex.set(k, t);
    }
  });
  const lodJobs = [];      // the levels of detail (lodWorker.js): all made before loadActors returns

  // ---- body files: shared clips (full, lower body, additive hits) and the rest pose data
  const bodies = {};
  for (const [key, gltf] of [['m', m], ['f', f]]) {
    const clips = {};
    for (const c of gltf.animations) clips[c.name] = c;
    const lower = {}, hits = {};
    for (const name of LOOPS) {
      const c = clips[name];
      if (!c) throw new Error(`chars_${key}.glb: no clip ${name}`);
      lower[name] = new THREE.AnimationClip(`${name}_lower`, c.duration, c.tracks.filter((t) => LOWER_BONES.test(t.name.split('.')[0])));
    }
    const upperNames = new Set();
    gltf.scene.getObjectByName('spine_01').traverse((o) => upperNames.add(o.name));
    for (const name of ['HitChest', 'HitHead']) {
      const c = clips[name].clone();
      c.tracks = c.tracks.filter((t) => upperNames.has(t.name.split('.')[0]) && t.name.endsWith('.quaternion'));
      hits[name] = THREE.AnimationUtils.makeClipAdditive(c);
    }
    gltf.scene.traverse((o) => {
      if (!o.isMesh) return;
      if (o.geometry.attributes._feature_id_0) o.geometry.setAttribute('k16mask', o.geometry.attributes._feature_id_0);
      // a mesh of 2 or more materials (the vest) is a group of primitives: gltfpack keeps the name of the node (the
      // group), not that of the mesh, so GLTFLoader names the primitives mesh_<n>. The part rules below use the name.
      const m = /^mesh_\d+(_\d+)?$/.exec(o.name);
      if (m && o.parent?.name && !o.parent.isBone) o.name = o.parent.name + (m[1] ?? '');
    });
    bodies[key] = { scene: gltf.scene, clips, lower, hits, eye: new THREE.Vector3().fromArray(meta.eye[key]), aim: meta.aim?.[key] ?? {} };
  }

  // ---- weapons: one root per weapon, forward -Z, with `muzzle`, `grip_r`, `grip_l` empties
  const weapons = {};
  for (const id of [...WEAPON_IDS, 'pg7v']) {
    const root = wf.scene.getObjectByName(id === 'pg7v' ? 'pg7v' : `w_${id}`);
    if (!root) throw new Error(`weapons.glb: no ${id}`);
    root.removeFromParent();
    root.position.set(0, 0, 0);
    root.quaternion.identity();
    root.updateMatrixWorld(true);
    // A clone keeps the mesh of the file until `lods.add`: the first-person weapon has the mesh of the file.
    root.traverse((o) => { if (o.isMesh) { o.castShadow = false; o.receiveShadow = true; lodJobs.push(capLevels(o.geometry, CAPS.hard)); } });
    weapons[id] = root;
  }
  const vest = m.scene.getObjectByName('vest_item');
  if (vest) {
    vest.removeFromParent();
    vest.traverse((o) => { if (o.isMesh) lodJobs.push(capLevels(o.geometry, CAPS.hard)); });
  }
  // the light of the lamps (lights.js) on the weapons and the vest; the bodies get it with their material clones
  light.patchTree(wf.scene);
  for (const w of Object.values(weapons)) light.patchTree(w);
  if (vest) light.patchTree(vest);

  // first-person muzzle flash: side flame (particles tile 6) along the barrel and the front star (tile 7)
  const particleTex = new THREE.TextureLoader().load(asset('fx/particles.png'));
  particleTex.colorSpace = THREE.SRGBColorSpace;
  const flashMats = [6, 7].map((tile) => {
    const map = particleTex.clone();
    map.repeat.set(1 / 4, 1 / 2);
    map.offset.set((tile % 4) / 4, 1 - (Math.floor(tile / 4) + 1) / 2);
    return new THREE.MeshBasicMaterial({ map, transparent: true, blending: THREE.AdditiveBlending, depthWrite: false, side: THREE.DoubleSide, toneMapped: false });
  });
  const FLASH_SIZE = { pm: 0.12, ak74m: 0.25, svd: 0.3, rpg7: 0.6 };
  function makeFlash(id) {
    const g = new THREE.Group();
    const L = FLASH_SIZE[id] ?? 0.2;
    // two crossed side planes along the barrel (-Z), and a star facing the shooter
    const plane = new THREE.PlaneGeometry(L * 0.5, L);
    const uv = plane.attributes.uv;
    for (let i = 0; i < uv.count; i++) uv.setXY(i, uv.getY(i), uv.getX(i));      // the flame of the atlas lies along u: turn it along the barrel
    plane.rotateX(-Math.PI / 2).translate(0, 0, -L / 2);
    for (const rz of [0, Math.PI / 2]) {
      const side = new THREE.Mesh(plane, flashMats[0]);
      side.rotation.z = rz;
      g.add(side);
    }
    g.add(new THREE.Mesh(new THREE.PlaneGeometry(0.15, 0.15), flashMats[1]));
    g.visible = false;
    return g;
  }

  const looks = meta.looks;
  const clipSpeed = (name, body) => meta.clips[name][body] ?? meta.clips[name].speed;
  // graphics option: the characters of the other players and their guns cast shadows (the own arms never do)
  let castShadows = false;
  const all = new Set();      // living Actor objects
  const setCast = (root, on) => root.traverse((o) => { if (o.isMesh) o.castShadow = on; });
  const lookGeo = new Map();  // mask (bit of the look, or with the bit of the first person) -> mesh of a file -> its levels (first person: its geometry)
  // The levels of the meshes of look `look` (in lodWorker.js). Level 0: without the triangles that the mask hides (the
  // fragment shader drops a triangle with a hidden vertex: no change of the picture). Levels 1 and 2: also without
  // the skin and the cloth under cloth (also under a second layer of the same mesh), then fewer triangles with a
  // fixed edge. The vest is on or off, and the hair has holes in its texture: they are not a cover, and nothing is
  // cut under them. All meshes of a body file have one frame (the same bind matrix).
  async function lookLevels(look) {
    const L = looks[look], hide = 1 << look, src = bodies[L.body].scene;
    const keep = new Set(['body', 'eyes', 'eyebrows', 'eyelashes', ...L.meshes]);
    const parts = [];
    src.traverse((o) => {
      if (!o.isMesh) return;
      const name = o.name.replace(/_\d+$/, '');
      if (!keep.has(name) && name !== 'vest') return;
      const g = o.geometry, mat = o.material, hair = HAIR.test(name), layer = !hair && name !== 'vest';
      // the cover rule on the material of actorMaterial: SOFT makes it transparent with an alpha test
      const cover = layer && name !== 'body' && !SOFT.test(mat.name) && !mat.transparent && !mat.alphaTest;
      if (!g.boundingBox) g.computeBoundingBox();
      if (!g.boundingSphere) g.computeBoundingSphere();
      parts.push({ g, msg: { key: g.uuid, p: positionsOf(g), rp: layer ? valuesOf(g.attributes.position) : null, rn: layer ? valuesOf(g.attributes.normal) : null,
        index: visibleIndex(g, hide), cover, layer, hair, caps: hair ? CAPS.hair : CAPS.body } });
    });
    const { parts: res } = await lookLevelsAsync(parts.map((x) => x.msg));
    const table = new Map();
    res.forEach((r, i) => table.set(r.key, decodeLevels(parts[i].g, parts[i].msg.index, r.levels)));
    lookGeo.set(hide, table);
  }
  let frustum = new THREE.Frustum(), camPos = new THREE.Vector3();

  /** A skinned clone of the body of `look`; `hide` = mask bits that discard vertices. */
  function build(look, hide, firstPerson) {
    const L = looks[look] ?? looks[0];
    const B = bodies[L.body];
    const root = SkeletonUtils.clone(B.scene);
    const keep = new Set(['body', 'eyes', 'eyebrows', 'eyelashes', ...L.meshes]);
    const meshes = [];
    const vestMeshes = [];
    const used = [];        // the meshes that this look can show
    root.traverse((o) => {
      if (!o.isMesh) return;
      const name = o.name.replace(/_\d+$/, '');
      const isVest = name === 'vest';
      o.visible = firstPerson ? name === 'body' || name === L.meshes[0] : keep.has(name) || isVest;
      if (isVest) { vestMeshes.push(o); o.visible = false; }
      o.material = actorMaterial(o.material, hide);
      if (firstPerson ? name === 'body' || name === L.meshes[0] : keep.has(name) || isVest) used.push({ o, name });
      light.patch(o.material);
      if (o.material.transparent) o.renderOrder = 1;
      o.castShadow = !firstPerson && castShadows;
      o.receiveShadow = true;
      o.frustumCulled = !firstPerson;      // the static sphere below is the cull volume
      // static raycast bounds in actor space: the skinned vertices stay within them in every pose
      o.boundingSphere = new THREE.Sphere(new THREE.Vector3(0, 0.9, 0), 1.6);
      o.boundingBox = null;
      o.userData.kind = isVest ? 'vest' : name === 'body' ? 'skin' : HAIR.test(name) ? 'hair' : 'cloth';
      meshes.push(o);
    });
    // One skeleton for all skinned meshes of this clone: three.js updates and uploads each skeleton in each render. The
    // meshes of a body file share the bind matrix and the joints (build_chars.py); a mesh that does not keeps its own.
    let shared = null;
    for (const o of meshes) {
      if (!o.isSkinnedMesh) continue;
      if (!shared) { shared = o; continue; }
      const a = o.skeleton, b = shared.skeleton;
      if (a === b || a.bones.length !== b.bones.length || !o.bindMatrix.equals(shared.bindMatrix)) continue;
      let same = true;
      for (let i = 0; i < a.bones.length && same; i++) same = a.bones[i] === b.bones[i] && a.boneInverses[i].equals(b.boneInverses[i]);
      if (!same) continue;
      a.dispose();
      o.bind(b, o.bindMatrix);
    }
    if (!RAW) {
      let table = lookGeo.get(hide);
      if (!table) {
        // first person: only without the triangles that the mask hides (the other looks: lookLevels at the loading)
        if (!firstPerson) throw new Error(`look ${look}: no levels`);
        table = new Map(used.map(({ o }) => [o.geometry.uuid, [withIndex(o.geometry, visibleIndex(o.geometry, hide))]]));
        lookGeo.set(hide, table);
      }
      for (const { o } of used) o.geometry = table.get(o.geometry.uuid)[0];
    }
    const bones = {};
    root.traverse((o) => { if (o.isBone) bones[o.name] = o; });
    return { root, meshes, vestMeshes, bones, B, L };
  }

  function attachWeapon(bones, B, id, target) {
    const w = weapons[id].clone();
    const hand = bones.hand_r;
    const aim = B.aim[id];
    target.updateMatrixWorld(true);
    if (aim) {
      // weapon root in actor space (aim pose) relative to the hand
      _m.compose(_a.fromArray(aim.pos), _q.fromArray(aim.quat), _s.set(1, 1, 1));
      _m2.copy(target.matrixWorld).invert().multiply(hand.matrixWorld).invert().multiply(_m);
      _m2.decompose(w.position, w.quaternion, w.scale);
    } else {
      const grip = findNode(w, 'grip_r');
      _m.copy(grip.matrix).invert();
      _m.decompose(w.position, w.quaternion, w.scale);
    }
    hand.add(w);
    return w;
  }

  // ---------------------------------------------------------------- remote player
  class Actor {
    /** `shadowOnly` = the body of the own player: no camera draws it, it only casts a shadow. */
    constructor(look, shadowOnly = false) {
      this.look = looks[look] ? look : 0;
      this.shadowOnly = shadowOnly;
      const b = build(this.look, 1 << this.look, false);
      Object.assign(this, b);
      if (shadowOnly) for (const o of this.meshes) o.layers.set(SHADOW_LAYER);
      this.group = new THREE.Group();
      this.group.add(this.root);
      this.group.visible = false;
      scene.add(this.group);
      // the shadow body of the own player: always the middle level
      if (shadowOnly) setLevel(this.group, 1);
      else lods.add(this.group, this.bones.pelvis);
      all.add(this);
      this.mixer = new THREE.AnimationMixer(this.root);
      this.base = null;
      this.baseName = '';
      this.aim = null;
      this.weapon = null;
      this.weaponObj = null;
      this.armored = false;
      this.alive = true;
      this.springs = new Map();       // bone -> { ax, w }
      this.posed = new Map();         // bone -> its animated rotation before postPose
      this.saved = new Map();         // bone -> the quaternion object that `posed` reuses
      this.wounds = new Map();        // mesh -> canvas record
      this.ragdoll = null;
      this.dropped = null;
      this.animClock = 0;
      this.offset = 0;                // pelvis turn toward a sideways move
      this.yaw = 0;
      this.pitch = 0;
      this.vel = new THREE.Vector3();
      this.setBase('Idle', 1);
      this.mixer.update(0);
    }

    setBase(name, scale) {
      const armed = !!this.weapon;
      const key = `${name}|${armed}`;
      if (key !== this.baseName) {
        const clip = armed ? this.B.lower[name] : this.B.clips[name];
        const next = this.mixer.clipAction(clip);
        next.reset().setEffectiveWeight(1).play();
        if (this.base) this.base.crossFadeTo(next, 0.2, false);
        this.base = next;
        this.baseName = key;
      }
      this.base.timeScale = scale;
    }

    setArmor(on) {
      this.armored = on;
      for (const o of this.vestMeshes) o.visible = on;
    }

    /** `w` = index into WEAPON_IDS, or anything else for empty hands. */
    setWeapon(w) {
      const id = WEAPON_IDS[w] ?? null;
      if (id === this.weapon) return;
      this.unpose();
      if (this.weaponObj) this.weaponObj.removeFromParent();
      this.weaponObj = null;
      if (this.aim) this.aim.fadeOut(0.15);
      this.aim = null;
      this.weapon = id;
      this.baseName = '';
      if (id) {
        const clip = this.B.clips[`Aim_${id}`];
        this.aim = this.mixer.clipAction(clip);
        this.aim.reset().setEffectiveWeight(1).play();
        // the hand reaches the grip in the aim pose over the first idle frame (the pose the build aimed in)
        this.mixer.stopAllAction();
        this.aim.play();
        this.mixer.clipAction(this.B.lower.Idle).reset().play();
        this.mixer.update(0);
        this.weaponObj = attachWeapon(this.bones, this.B, id, this.root);
        setCast(this.weaponObj, castShadows);
        if (this.shadowOnly) this.weaponObj.traverse((o) => o.layers.set(SHADOW_LAYER));
        this.mixer.stopAllAction();
        this.aim.play();
        this.base = null;
      }
      this.setBase('Idle', 1);
      if (!this.shadowOnly) lods.add(this.group, this.bones.pelvis);
      else if (this.weaponObj) setLevel(this.weaponObj, 1);
    }

    /** Snapshot state: `pos` = feet, `vel` estimate (m/s). */
    update(dt, st) {
      if (!this.alive) {
        this.updateRagdoll(dt);
        return;
      }
      this.group.position.copy(st.pos);
      this.yaw = st.yaw;
      this.pitch = st.pitch;
      this.vel.copy(st.vel);
      this.crouched = st.crouched;
      // visibility: sphere around the pelvis in the view, not too far
      _sphere.center.copy(st.pos);
      _sphere.center.y += 0.9;
      _sphere.radius = 1.3;
      const dist = _sphere.center.distanceTo(camPos);
      this.group.visible = this.shadowOnly || (dist < FAR && (dist < SHADOW_NEAR || frustum.intersectsSphere(_sphere)));
      // locomotion
      const s = Math.hypot(st.vel.x, st.vel.z);
      const fx = -Math.sin(st.yaw), fz = -Math.cos(st.yaw);
      const fwd = st.vel.x * fx + st.vel.z * fz;
      const side = st.vel.x * -fz + st.vel.z * fx;       // + = to the right
      let name = 'Idle', scale = 1;
      if (st.crouched) {
        if (s >= 0.3) { name = 'CrouchWalk'; scale = THREE.MathUtils.clamp(s / clipSpeed('CrouchWalk', this.L.body), 0.6, 1.6); }
        else name = 'CrouchIdle';
      } else if (Math.abs(st.vel.y) > 1.2 && !st.onFloor) name = 'Jump';
      else if (s >= 0.3) {
        name = s < 2.0 ? 'Walk' : s < 3.6 ? 'Jog' : 'Sprint';
        scale = THREE.MathUtils.clamp(s / clipSpeed(name, this.L.body), 0.6, 1.6);
      }
      if (fwd < -0.3 * s && s >= 0.3) scale = -scale;
      // sideways: the hips turn toward the move (up to 60°), the spine keeps the upper body on `yaw`
      let target = 0;
      if (s >= 0.3) {
        target = Math.atan2(side, Math.abs(fwd)) * (fwd < -0.3 * s ? -1 : 1);
        target = THREE.MathUtils.clamp(target, -Math.PI / 3, Math.PI / 3);
      }
      this.offset += (target - this.offset) * Math.min(1, dt * 8);
      this.root.rotation.y = st.yaw + Math.PI - this.offset;
      this.setBase(name, scale);
      if (!this.group.visible) return;
      // far away: the animation at 15 Hz
      this.animClock += dt;
      if (dist > NEAR_ANIM && this.animClock < 1 / 15) return;
      const step = this.animClock;
      // undo the last post-pose turns: the mixer writes a bone only when its animated value changes (a still aim
      // pose never does), so without this the turns would add up every frame
      this.unpose();
      this.mixer.update(step);
      this.animClock = 0;
      this.postPose(step);
    }

    /** Puts back the animated rotations of the bones that postPose turned. */
    unpose() {
      for (const [bone, q] of this.posed) bone.quaternion.copy(q);
      this.posed.clear();
    }

    /** Turns a bone by a world rotation after the mixer; keeps its animated rotation for the next update. */
    turn(bone, q) {
      if (!this.posed.has(bone)) {
        let s = this.saved.get(bone);
        if (!s) this.saved.set(bone, s = new THREE.Quaternion());
        this.posed.set(bone, s.copy(bone.quaternion));
      }
      rotateBoneWorld(bone, q);
    }

    /** After the mixer: hip/spine turn, look pitch and the hit springs. */
    postPose(dt) {
      const bones = this.bones;
      // the right axis of the actor (faces +Z locally: right = -X)
      const right = _w.set(-1, 0, 0).applyQuaternion(worldQuat(this.root, _q2));
      // the yaw turn, then the pitch turn of each spine bone: one world turn qPitch · qYaw
      for (const name of SPINE) this.turn(bones[name], _q.setFromAxisAngle(right, this.pitch / 3).multiply(_qy.setFromAxisAngle(UP, this.offset / 3)));
      this.turn(bones.head, _q.setFromAxisAngle(right, this.pitch * 0.3));
      const n = Math.ceil(dt * 120), h = dt / n;
      for (const [bone, sp] of this.springs) {
        for (let i = 0; i < n; i++) {
          sp.w.addScaledVector(sp.ax, -SPRING_K * h).addScaledVector(sp.w, -SPRING_C * h);
          sp.ax.addScaledVector(sp.w, h);
        }
        if (sp.ax.lengthSq() < 1e-7 && sp.w.lengthSq() < 1e-5) { this.springs.delete(bone); continue; }
        const ang = sp.ax.length();
        this.turn(bone, _q.setFromAxisAngle(_v.copy(sp.ax).divideScalar(ang), ang));
      }
      this.group.updateMatrixWorld(true);      // the only update: the capsules, the muzzle and the name tag read the bones
    }

    // ---- hits
    /** Nearest hit capsule on the ray: { dist, part, point } or null. */
    raycast(ray, far) {
      if (!this.alive) return null;
      // coarse: the pelvis is within 0.5 m of feet + 0.9 m in each pose, the capsules within 1.2 m of the pelvis
      _sphere.center.copy(this.group.position);
      _sphere.center.y += 0.9;
      _sphere.radius = 1.7;
      if (!ray.intersectsSphere(_sphere)) return null;
      this.group.updateMatrixWorld(true);       // the group too: its position changed in this frame
      const pelvis = this.bones.pelvis.getWorldPosition(_c);
      _sphere.set(pelvis, 1.2);
      if (!ray.intersectsSphere(_sphere)) return null;
      let best = null;
      for (const p of BODY) {
        this.capsule(p, _a, _b);
        const t = rayCapsule(ray, _a, _b, p.r);
        if (t >= 0 && t <= far && (!best || t < best.dist)) best = { dist: t, part: p.part, point: ray.at(t, new THREE.Vector3()) };
      }
      return best;
    }

    /** The body part nearest to a point (a hit the ray test missed by lag): { dist, part, point }. */
    nearestPart(p) {
      this.root.updateMatrixWorld(true);
      let best = null;
      const line = new THREE.Line3();
      for (const b of BODY) {
        this.capsule(b, line.start, line.end);
        const q = line.closestPointToPoint(p, true, new THREE.Vector3());
        const d = q.distanceTo(p) - b.r;
        if (!best || d < best.d) best = { d, part: b.part, point: q.add(_v.subVectors(p, q).setLength(b.r)) };
      }
      return { dist: 0, part: best.part, point: best.point };
    }

    /** Capsule ends of a body part in world space. */
    capsule(p, a, b) {
      const bones = this.bones;
      bones[p.a].getWorldPosition(a);
      if (p.from) {
        bones[p.from].getWorldPosition(b);
        b.subVectors(a, b).normalize().multiplyScalar(p.len).add(a);
      } else {
        bones[p.b].getWorldPosition(b);
        if (p.ext) b.add(_v.subVectors(b, a).normalize().multiplyScalar(p.ext));
      }
    }

    /** The visible skinned surface on the ray: { mesh, uv, face, point, kind } or null. */
    refine(ray, far) {
      const rc = new THREE.Raycaster(ray.origin, ray.direction, 0, far);
      const hits = rc.intersectObjects(this.meshes.filter((o) => o.visible && o.userData.kind !== 'hair'), false);
      const h = hits.find((x) => x.uv);
      return h ? { mesh: h.object, uv: h.uv, face: h.face, point: h.point, kind: h.object.userData.kind, distance: h.distance } : null;
    }

    /** Paints a wound (or a scuff on the vest) at a refined hit. */
    wound(hit) {
      const rec = this.woundCanvas(hit.mesh);
      const mpu = metresPerUv(hit.mesh, hit.face);
      const px = (m) => (m / mpu) * rec.size;
      const kind = hit.kind;
      // tiled UVs (vest webbing) repeat the canvas
      const frac = (x) => x - Math.floor(x);
      const w = { u: frac(hit.uv.x) * rec.size, v: frac(hit.uv.y) * rec.size, rot: Math.random() * Math.PI * 2, t0: performance.now() / 1000, kind, px };
      w.hole = px(kind === 'skin' ? 0.01 : kind === 'vest' ? 0.03 : 0.012);
      w.r0 = px(kind === 'skin' ? 0.025 : 0.03);
      w.r1 = px(kind === 'skin' ? 0.03 : kind === 'vest' ? 0.03 : 0.07);
      rec.list.push(w);
      if (rec.list.length > 24) rec.list.shift();
      this.lastWoundUv = [+hit.uv.x.toFixed(4), +hit.uv.y.toFixed(4)];
      rec.growing = 4;
      rec.next = 0;
      paintWounds(rec, decals);
    }

    woundCanvas(mesh) {
      let rec = this.wounds.get(mesh);
      if (!rec) {
        const size = 512;
        const canvas = document.createElement('canvas');
        canvas.width = canvas.height = size;
        const tex = new THREE.CanvasTexture(canvas);
        tex.flipY = false;
        tex.wrapS = tex.wrapT = THREE.RepeatWrapping;
        tex.colorSpace = THREE.SRGBColorSpace;
        rec = { canvas, g: canvas.getContext('2d'), tex, size, list: [], growing: 0, next: 0 };
        mesh.material.userData.k16.k16Wound.value = tex;
        this.wounds.set(mesh, rec);
      }
      return rec;
    }

    updateWounds() {
      const now = performance.now() / 1000;
      for (const rec of this.wounds.values()) {
        if (!rec.growing) continue;
        const age = now - rec.list[rec.list.length - 1].t0;
        if (age < rec.next) continue;
        rec.next = Math.floor(age) + 1;
        if (age > 4) rec.growing = 0;
        paintWounds(rec, decals);
      }
    }

    clearWounds() {
      for (const [mesh, rec] of this.wounds) {
        mesh.material.userData.k16.k16Wound.value = clearPixel;
        rec.tex.dispose();
      }
      this.wounds.clear();
    }

    /** Flinch: springs on the bones of the hit part and an additive hit clip. */
    hitReact(part, dir, w) {
      const W = WEAPON_FX[w] ?? WEAPON_FX.pm;
      const axis = _a.crossVectors(UP, dir);
      if (axis.lengthSq() < 1e-6) axis.set(1, 0, 0);
      axis.normalize();
      const spread = FLINCH[part] ?? (part.startsWith('upperarm') || part.startsWith('lowerarm') ? [[part, 1]]
        : part.startsWith('thigh') || part.startsWith('calf') ? [[`calf_${part.slice(-1)}`, 0.6], [`thigh_${part.slice(-1)}`, 0.4]] : [['spine_02', 1]]);
      for (const [name, k] of spread) {
        const bone = this.bones[name];
        if (!bone) continue;
        let sp = this.springs.get(bone);
        if (!sp) this.springs.set(bone, sp = { ax: new THREE.Vector3(), w: new THREE.Vector3() });
        sp.w.addScaledVector(axis, W.flinch * k);
      }
      const clip = this.B.hits[part === 'head' ? 'HitHead' : 'HitChest'];
      const a = this.mixer.clipAction(clip);
      a.setLoop(THREE.LoopOnce, 1);
      a.blendMode = THREE.AdditiveAnimationBlendMode;
      a.reset().setEffectiveWeight(W.hitWeight).play();
    }

    /** Recoil of a shot of a remote player. */
    fireAnim(w) {
      const W = WEAPON_FX[w] ?? WEAPON_FX.pm;
      const right = _w.set(-1, 0, 0).applyQuaternion(this.root.getWorldQuaternion(_q2));
      for (const [name, k] of [['spine_03', 2], ['upperarm_r', 1.5]]) {
        const bone = this.bones[name];
        let sp = this.springs.get(bone);
        if (!sp) this.springs.set(bone, sp = { ax: new THREE.Vector3(), w: new THREE.Vector3() });
        sp.w.addScaledVector(right, k * (W.recoil[1] / 0.08));
      }
      if (this.weaponObj && this.group.visible) fx?.muzzle(this.muzzleWorld(new THREE.Vector3()), this.muzzleDir(new THREE.Vector3()), w);
    }

    muzzleWorld(out) {
      const m = this.weaponObj && findNode(this.weaponObj, 'muzzle');
      if (!m) return this.bones.head.getWorldPosition(out);
      this.root.updateMatrixWorld(true);
      return m.getWorldPosition(out);
    }

    muzzleDir(out) {
      if (!this.weaponObj) return out.set(-Math.sin(this.yaw), 0, -Math.cos(this.yaw));
      return out.set(0, 0, -1).transformDirection(this.weaponObj.matrixWorld);
    }

    /** Point above the head for the name tag. */
    tagPos(out) {
      this.bones.head.getWorldPosition(out);
      out.y += 0.32;
      return out;
    }

    // ---- death
    /**
     * Ragdoll. `hit` = { part, point, dir, w } of the killing shot, or { blast: Vector3 } of a rocket or C4,
     * or nothing (a small push along the facing).
     */
    die(hit = {}) {
      if (!this.alive) return;
      this.alive = false;
      this.springs.clear();
      this.mixer.stopAllAction();
      this.group.visible = true;
      for (const o of this.meshes) o.frustumCulled = false;      // the ragdoll moves the bones away from the cull sphere
      if (!physics) return;
      this.group.updateMatrixWorld(true);
      physics.ensureStatic(this.bones.pelvis.getWorldPosition(_c), 4);
      this.ragdoll = makeRagdoll(this, physics, hit);
      live.push(this);
      while (live.filter((a) => a.ragdoll && !a.ragdoll.frozen).length > 8) live.find((a) => a.ragdoll && !a.ragdoll.frozen).freezeRagdoll();
      // the gun falls out of the hand
      if (this.weaponObj) {
        const obj = this.weaponObj;
        obj.updateMatrixWorld(true);
        obj.matrixWorld.decompose(_a, _q, _s);
        obj.removeFromParent();
        scene.add(obj);
        obj.position.copy(_a);
        obj.quaternion.copy(_q);
        obj.scale.set(1, 1, 1);
        if (!this.shadowOnly) {
          lods.add(this.group, this.bones.pelvis);
          lods.add(obj);
        }
        _box.setFromObject(obj);
        const R = physics.RAPIER;
        const body = physics.world.createRigidBody(R.RigidBodyDesc.dynamic().setTranslation(_a.x, _a.y, _a.z)
          .setRotation(_q).setCcdEnabled(true).setLinvel(this.vel.x, this.vel.y + 1, this.vel.z));
        const size = _box.getSize(_v);
        const local = _box.getCenter(_w).sub(_a).applyQuaternion(_q2.copy(_q).invert());
        size.applyQuaternion(_q2);
        physics.world.createCollider(R.ColliderDesc.cuboid(Math.max(0.01, Math.abs(size.x) / 2), Math.max(0.01, Math.abs(size.y) / 2), Math.max(0.01, Math.abs(size.z) / 2))
          .setTranslation(local.x, local.y, local.z).setDensity(800).setFriction(0.7).setCollisionGroups(0x00020001), body);
        physics.track(body);
        this.dropped = { obj, body, t: 0 };
        this.weaponObj = null;
        this.weapon = null;
      }
    }

    updateRagdoll(dt) {
      const r = this.ragdoll;
      if (r && !r.frozen) {
        r.t += dt;
        stepRagdoll(this, r, dt);
        if (r.t > 15 || (r.t > 1.5 && r.bodies.every((b) => b.isSleeping()))) this.freezeRagdoll();
      }
      const d = this.dropped;
      if (d?.body) {
        d.t += dt;
        physics.pose(d.body, d.obj.position, d.obj.quaternion);
        if (d.t > 15 || (d.t > 1 && d.body.isSleeping())) {
          physics.remove(d.body);
          d.body = null;
        }
      }
      this.updateWounds();
    }

    freezeRagdoll() {
      const r = this.ragdoll;
      if (!r || r.frozen) return;
      for (const b of r.bodies) physics.remove(b);
      r.frozen = true;
    }

    respawn() {
      this.freezeRagdoll();
      this.ragdoll = null;
      for (const o of this.meshes) o.frustumCulled = true;
      if (this.dropped) {
        if (this.dropped.body) physics.remove(this.dropped.body);
        scene.remove(this.dropped.obj);
        this.dropped = null;
      }
      const i = live.indexOf(this);
      if (i >= 0) live.splice(i, 1);
      this.clearWounds();
      this.alive = true;
      this.springs.clear();
      this.unpose();
      this.weapon = null;
      if (this.weaponObj) this.weaponObj.removeFromParent();
      this.weaponObj = null;
      this.aim = null;
      this.base = null;
      this.baseName = '';
      this.mixer.stopAllAction();
      this.setBase('Idle', 1);
      this.mixer.update(0);
    }

    dispose() {
      this.respawn();
      all.delete(this);
      scene.remove(this.group);
      for (const o of this.meshes) o.material.dispose();
    }
  }
  const live = [];
  const lensGeo = new THREE.CircleGeometry(1, 48);

  // ---------------------------------------------------------------- first person
  class FirstPerson {
    constructor(look) {
      this.look = looks[look] ? look : 0;
      const b = build(this.look, (1 << this.look) | FP_BIT, true);
      Object.assign(this, b);
      this.holder = new THREE.Group();     // recoil, bob, sway
      this.holder.add(this.root);
      this.root.rotation.y = Math.PI;
      // the eye of the aim pose at the camera
      this.root.position.set(this.B.eye.x, -this.B.eye.y, this.B.eye.z);
      camera.add(this.holder);
      this.holder.traverse((o) => o.layers.set(fpLayer));
      this.mixer = new THREE.AnimationMixer(this.root);
      this.weapon = null;
      this.weaponObj = null;
      this.flash = null;
      this.bob = 0;
      this.sway = { x: 0, y: 0, vx: 0, vy: 0 };
      this.kick = { z: 0, vz: 0, p: 0, vp: 0, yw: 0, vyw: 0 };
      this.holder.visible = false;
      // the holder pose with the sights on the view axis (setWeapon), the breath sway and the held breath
      this.adsPos = new THREE.Vector3();
      this.adsQuat = new THREE.Quaternion();
      this.t = 0;
      this.hold = 1;
      this.held = 0;
      this.tired = 0;
      this.e = 0;
      /** Breath sway of the weapon in the sights (rad): the bullet follows it. */
      this.aimOff = { pitch: 0, yaw: 0 };
      this.lens = null;
      /** Reload, 0 = at rest .. 1 = the weapon down and turned to change the magazine (game.js sets it). */
      this.reload = 0;
    }

    setWeapon(w) {
      const id = WEAPON_IDS[w] ?? null;
      if (id === this.weapon) return;
      this.weapon = id;
      if (this.weaponObj) this.weaponObj.removeFromParent();
      this.weaponObj = null;
      this.mixer.stopAllAction();
      this.lens = null;
      if (scope) scope.lens = null;
      if (!id) { this.holder.visible = false; return; }
      // a still pose: the aim over the first idle frame, as the build placed the eye and the grips
      this.mixer.clipAction(this.B.clips[`Aim_${id}`]).reset().play();
      this.mixer.clipAction(this.B.lower.Idle).reset().play();
      this.mixer.update(0);
      this.weaponObj = attachWeapon(this.bones, this.B, id, this.root);
      const S = SIGHTS[id];
      if (S.lift) this.weaponObj.position.add(_a.set(0, S.lift, 0).applyQuaternion(this.weaponObj.quaternion));
      this.weaponObj.traverse((o) => o.layers.set(fpLayer));
      this.flash = makeFlash(id);
      (findNode(this.weaponObj, 'muzzle') ?? this.weaponObj).add(this.flash);
      this.flash.traverse((o) => o.layers.set(fpLayer));
      // ADS: the holder pose H that puts the sight line on the view axis, the eye `eye` behind the weapon root:
      // H · W = translation(-x, -y, -eye), W = the weapon in holder space
      this.holder.position.set(0, 0, 0);
      this.holder.quaternion.identity();
      this.holder.updateMatrixWorld(true);
      _m.copy(this.holder.matrixWorld).invert().multiply(this.weaponObj.matrixWorld);
      _m2.makeTranslation(-S.x, -S.y, -S.eye).multiply(_m.invert());
      _m2.decompose(this.adsPos, this.adsQuat, _s);
      if (S.lens && scope) {
        this.lens = new THREE.Mesh(lensGeo, scope.material);
        this.lens.scale.setScalar(S.lens.r);
        this.lens.position.set(S.x, S.y, S.lens.z);
        this.lens.layers.set(fpLayer);
        this.lens.renderOrder = 3;
        this.lens.visible = false;
        this.weaponObj.add(this.lens);
      }
      if (scope) scope.lens = this.lens;
    }

    setVisible(on) { this.holder.visible = on && !!this.weapon; }

    /**
     * `move` = { speed (m/s), onFloor, crouched, breath (key held), dx, dy (mouse delta, rad) };
     * `e` = aim down the sights, eased (0 = hip, 1 = at the eye).
     */
    update(dt, move, e = 0) {
      this.e = e;
      if (scope) {
        scope.active = !!this.lens && this.holder.visible && e > 0.01;
        if (this.lens) this.lens.visible = scope.active;
      }
      if (!this.holder.visible) {
        this.aimOff.pitch = this.aimOff.yaw = 0;
        return;
      }
      // walking bob at the step frequency
      if (move.onFloor && move.speed > 0.3) this.bob += dt * Math.PI * 2 * (move.speed / 1.4) * 0.5;
      const amp = move.onFloor ? Math.min(1, move.speed / 3) : 0;
      const by = Math.abs(Math.sin(this.bob)) * 0.012 * amp, bx = Math.sin(this.bob) * 0.008 * amp;
      // sway: the weapon lags behind the mouse
      const s = this.sway;
      const n = Math.ceil(dt * 120), h = dt / n;
      for (let i = 0; i < n; i++) {
        s.vx += (-move.dx * 3 / dt - s.x * 60 - s.vx * 12) * h;
        s.vy += (-move.dy * 3 / dt - s.y * 60 - s.vy * 12) * h;
        s.x = THREE.MathUtils.clamp(s.x + s.vx * h, -0.03, 0.03);
        s.y = THREE.MathUtils.clamp(s.y + s.vy * h, -0.03, 0.03);
      }
      // recoil: critically damped springs back to rest (exact step, stable for any dt)
      const k = this.kick, om = 20, decay = Math.exp(-om * dt);
      for (const [x, v] of [['z', 'vz'], ['p', 'vp'], ['yw', 'vyw']]) {
        const c = k[v] + om * k[x];
        k[x] = (k[x] + c * dt) * decay;
        k[v] = (k[v] - om * c * dt) * decay;
      }
      // breath sway in the sights; Shift holds the breath for up to HOLD_MAX s, then the sway is heavier for a time
      this.t += dt;
      let hold = 1;
      if (this.tired > 0) {
        this.tired -= dt;
        this.held = 0;
        hold = 2.5;
      } else if (e > 0.9 && move.breath) {
        this.held += dt;
        hold = 0.15;
        if (this.held > HOLD_MAX) {
          this.tired = HOLD_TIRED;
          this.held = 0;
        }
      } else this.held = 0;
      this.hold += (hold - this.hold) * Math.min(1, dt * 5);
      const S = SIGHTS[this.weapon];
      const A = S.sway * (move.crouched ? 0.6 : 1) * (1 + move.speed / 1.5) * this.hold;
      const t = this.t;
      const breathYaw = A * (0.6 * Math.sin(1.3 * t) + 0.4 * Math.sin(0.7 * t + 1));
      const breathPitch = 0.8 * A * (0.6 * Math.sin(1.9 * t + 0.5) + 0.4 * Math.sin(0.9 * t));
      // reload: the weapon goes down, the muzzle up and the gun rolls to show the magazine well
      const r = this.reload;
      _hipPos.set(bx + 0.03 * r, -by - 0.11 * r, k.z + 0.04 * r);
      const hipPitch = s.y + k.p + 0.32 * r, hipYaw = s.x + k.yw + 0.12 * r, hipRoll = 0.55 * r;
      if (e > 0) {
        // the ADS pose turns about the eye
        const qOff = _q2.setFromEuler(_e.set(breathPitch + 0.3 * s.y + k.p, breathYaw + 0.3 * s.x + k.yw, 0));
        _a.copy(this.adsPos).applyQuaternion(qOff).add(_b.set(0.15 * bx, -0.15 * by, 0.6 * k.z));
        _q3.copy(qOff).multiply(this.adsQuat);
        _q.setFromEuler(_e.set(hipPitch, hipYaw, hipRoll));
        this.holder.position.lerpVectors(_hipPos, _a, e);
        this.holder.quaternion.slerpQuaternions(_q, _q3, e);
      } else {
        this.holder.position.copy(_hipPos);
        this.holder.rotation.set(hipPitch, hipYaw, hipRoll);
      }
      this.aimOff.pitch = breathPitch * e;
      this.aimOff.yaw = breathYaw * e;
      if (this.flash) {
        this.flashT = Math.max(0, (this.flashT ?? 0) - dt);
        this.flash.visible = this.flashT > 0;
      }
    }

    fire() {
      const W = WEAPON_FX[this.weapon] ?? WEAPON_FX.pm;
      this.kick.vz += W.recoil[0] * 25;
      this.kick.vp += W.recoil[1] * 25;
      this.kick.vyw += (Math.random() * 2 - 1) * W.recoil[2] * 25;
      if (this.flash) {
        this.flashT = 0.05;
        this.flash.rotation.z = Math.random() * Math.PI * 2;
      }
    }

    dispose() {
      camera.remove(this.holder);
      for (const o of this.meshes) o.material.dispose();
      if (scope && scope.lens === this.lens) scope.lens = null;
    }

    /** Screen position [x, y] (NDC) of a point 1 m ahead on the sight line, or null without a weapon. */
    sightNdc() {
      if (!this.weaponObj || !this.holder.visible) return null;
      const S = SIGHTS[this.weapon];
      camera.updateMatrixWorld(true);
      const p = this.weaponObj.localToWorld(new THREE.Vector3(S.x, S.y, -1)).project(camera);
      return [+p.x.toFixed(4), +p.y.toFixed(4)];
    }

    /** World position of the muzzle (tracer start). */
    muzzleWorld(out) {
      const m = this.weaponObj && findNode(this.weaponObj, 'muzzle');
      if (!m || !this.holder.visible) return null;
      camera.updateMatrixWorld(true);
      return m.getWorldPosition(out);
    }
  }

  // the levels of all looks and of the weapons and the vest (?rawmesh: the meshes of the files, no levels of the looks)
  if (!RAW) lodJobs.push(...looks.map((_, i) => lookLevels(i)));
  await Promise.all(lodJobs);
  onProgress?.(1);

  return {
    looks,
    meta,
    create: (look) => new Actor(look),
    /** The body that casts the shadow of the own player. Feed it the own state with `update`. */
    createShadow: (look) => new Actor(look, true),
    createFirstPerson: (look) => new FirstPerson(look),
    weaponModel: (w) => weapons[WEAPON_IDS[w] ?? w].clone(),
    vestItem: () => vest?.clone() ?? null,
    pg7v: () => weapons.pg7v.clone(),
    /** Once per frame before the actors update: view frustum for their culling. */
    beginFrame(cam) {
      cam.updateMatrixWorld();
      _m.multiplyMatrices(cam.projectionMatrix, cam.matrixWorldInverse);
      frustum.setFromProjectionMatrix(_m);
      camPos.setFromMatrixPosition(cam.matrixWorld);
    },
    stats: () => ({ ragdolls: live.filter((a) => a.ragdoll && !a.ragdoll.frozen).length, actors: all.size,
      skeletons: new Set([...all].flatMap((a) => a.meshes.filter((o) => o.isSkinnedMesh).map((o) => o.skeleton))).size }),
    /** Graphics option `aa`: hair cards with alpha-to-coverage (4 × MSAA of the view) in place of blending. */
    setHairCoverage(on) {
      hairA2C = !!on;
      for (const a of all) for (const o of a.meshes) if (o.material.userData.hair) setHair(o.material, hairA2C);
    },
    /** Graphics option: the other players and their guns cast shadows. */
    setShadows(on) {
      castShadows = on;
      for (const a of all) {
        for (const o of a.meshes) o.castShadow = on;
        if (a.weaponObj) setCast(a.weaponObj, on);
      }
    },
  };
}

// ---------------------------------------------------------------- helpers

const _wq = new THREE.Quaternion(), _wqi = new THREE.Quaternion(), _qy = new THREE.Quaternion();
/** World rotation of `o` from the quaternions of its ancestors (no matrix update; no non-uniform scale in an actor). */
function worldQuat(o, out) {
  out.identity();
  for (let n = o; n; n = n.parent) out.premultiply(n.quaternion);
  return out;
}
/** Turns a bone by a world-space rotation `q` (local' = parentW⁻¹ · q · parentW · local). The caller updates the matrices. */
function rotateBoneWorld(bone, q) {
  worldQuat(bone.parent, _wq);
  _wqi.copy(_wq).invert();
  bone.quaternion.premultiply(_wq).premultiply(q).premultiply(_wqi);
}

/** Distance along the ray to a capsule (segment a-b, radius r), or -1. */
function rayCapsule(ray, a, b, r) {
  // closest approach between the ray and the segment, then a sphere test there
  const ba = _v.subVectors(b, a), oa = _w.subVectors(ray.origin, a);
  const d = ray.direction;
  const baba = ba.dot(ba), bard = ba.dot(d), baoa = ba.dot(oa), rdoa = d.dot(oa), oaoa = oa.dot(oa);
  const A = baba - bard * bard;
  let B = baba * rdoa - baoa * bard;
  let C = baba * oaoa - baoa * baoa - r * r * baba;
  let h = B * B - A * C;
  if (A > 1e-9 && h >= 0) {
    const t = (-B - Math.sqrt(h)) / A;
    const y = baoa + t * bard;
    if (y > 0 && y < baba) return t >= 0 ? t : -1;
  }
  // caps
  for (const end of [a, b]) {
    const oc = oa.subVectors(ray.origin, end);
    B = d.dot(oc);
    C = oc.dot(oc) - r * r;
    h = B * B - C;
    if (h >= 0) {
      const t = -B - Math.sqrt(h);
      if (t >= 0) return t;
    }
  }
  return -1;
}

/** Metres per UV unit at a face of a skinned mesh (current pose). */
function metresPerUv(mesh, face) {
  const uv = mesh.geometry.attributes.uv;
  const p = [face.a, face.b, face.c].map((i) => mesh.getVertexPosition(i, new THREE.Vector3()).applyMatrix4(mesh.matrixWorld));
  const area = _v.subVectors(p[1], p[0]).cross(_w.subVectors(p[2], p[0])).length() / 2;
  const t = [face.a, face.b, face.c].map((i) => [uv.getX(i), uv.getY(i)]);
  const uvArea = Math.abs((t[1][0] - t[0][0]) * (t[2][1] - t[0][1]) - (t[2][0] - t[0][0]) * (t[1][1] - t[0][1])) / 2;
  return uvArea > 1e-12 ? Math.sqrt(area / uvArea) : 1;
}

/** Repaints all wounds of one canvas: tile 13 (cloth), 14 (skin), 15 (vest scuff) of fx/decals.png. */
function paintWounds(rec, decals) {
  const g = rec.g, now = performance.now() / 1000;
  g.clearRect(0, 0, rec.size, rec.size);
  const T = decals.width / 4;
  for (const w of rec.list) {
    const tile = w.kind === 'skin' ? 14 : w.kind === 'vest' ? 15 : 13;
    const grow = Math.min(1, (now - w.t0) / 4);
    const r = w.r0 + (w.r1 - w.r0) * grow;
    g.save();
    g.translate(w.u, w.v);
    g.rotate(w.rot);
    g.drawImage(decals, (tile % 4) * T, Math.floor(tile / 4) * T, T, T, -r, -r, 2 * r, 2 * r);
    if (w.kind !== 'vest') {
      // the hole itself
      const grad = g.createRadialGradient(0, 0, 0, 0, 0, w.hole);
      grad.addColorStop(0, 'rgba(12,2,2,1)');
      grad.addColorStop(0.7, 'rgba(40,4,4,0.95)');
      grad.addColorStop(1, 'rgba(60,6,6,0)');
      g.fillStyle = grad;
      g.beginPath();
      g.arc(0, 0, w.hole, 0, Math.PI * 2);
      g.fill();
    }
    g.restore();
  }
  rec.tex.needsUpdate = true;
}

// ---------------------------------------------------------------- ragdoll
const MUSCLE_S = 1.0;

function makeRagdoll(actor, physics, hit) {
  const R = physics.RAPIER, world = physics.world;
  const bodies = [], parts = {};
  const groups = 0x00020001;      // membership: ragdoll, filter: static world
  for (const p of BODY) {
    actor.capsule(p, _a, _b);
    const center = new THREE.Vector3().addVectors(_a, _b).multiplyScalar(0.5);
    const axis = new THREE.Vector3().subVectors(_b, _a);
    const len = axis.length();
    axis.divideScalar(len || 1);
    const rot = new THREE.Quaternion().setFromUnitVectors(UP, axis);
    // body frames start aligned with the world: joint frames given in world axes stay consistent for both bodies
    const body = world.createRigidBody(R.RigidBodyDesc.dynamic().setTranslation(center.x, center.y, center.z)
      .setLinvel(actor.vel.x, actor.vel.y, actor.vel.z).setAngularDamping(1.5).setLinearDamping(0.05).setCcdEnabled(true));
    const half = Math.max(0.01, len / 2 - p.r * 0.5);
    world.createCollider(R.ColliderDesc.capsule(half, p.r).setRotation(rot).setMass(p.mass)
      .setFriction(0.9).setRestitution(0.05).setCollisionGroups(groups), body);
    physics.track(body);
    bodies.push(body);
    parts[p.part] = { body, center, rest: new THREE.Quaternion() };
  }
  // joints at the death pose
  const joints = [];
  for (const [pa, pb, boneName, kind, lim] of JOINTS) {
    const A = parts[pa], B = parts[pb];
    const at = actor.bones[boneName].getWorldPosition(new THREE.Vector3());
    const a1 = at.clone().sub(A.center), a2 = at.clone().sub(B.center);
    let data;
    if (kind === 'ball') data = R.JointData.spherical(a1, a2);
    else {
      // hinge axis: across the bend of the limb; straight limb: across the facing
      const parentP = BODY[PART_INDEX[pa]], childP = BODY[PART_INDEX[pb]];
      actor.capsule(parentP, _a, _b);
      const u1 = new THREE.Vector3().subVectors(_b, _a).normalize();
      actor.capsule(childP, _a, _b);
      const u2 = new THREE.Vector3().subVectors(_b, _a).normalize();
      const facing = new THREE.Vector3(-Math.sin(actor.yaw), 0, -Math.cos(actor.yaw));
      let ax = new THREE.Vector3().crossVectors(u1, u2);
      let bend = Math.acos(THREE.MathUtils.clamp(u1.dot(u2), -1, 1));
      if (ax.lengthSq() < 0.03) {
        // the elbow folds the forearm forward, the knee folds the shin back
        ax = new THREE.Vector3().crossVectors(u1, kind === 'elbow' ? facing : facing.clone().negate());
        bend = 0;
      }
      ax.normalize();
      data = R.JointData.revolute(a1, a2, ax);
      data.limitsEnabled = true;
      data.limits = [-bend, 2.6 - bend];
    }
    const j = world.createImpulseJoint(data, A.body, B.body, true);
    j.setContactsEnabled(false);
    // a ball joint without limits lets the head or a limb turn round: limit each angular axis
    if (kind === 'ball') for (const ax of [R.JointAxis.AngX, R.JointAxis.AngY, R.JointAxis.AngZ]) j.rawSet.jointSetLimits(j.handle, ax, -lim, lim);
    joints.push({ j, A, B, kind });
  }
  // the killing push
  const pushAt = (part, impulse, point) => {
    const b = parts[part]?.body ?? parts.chest.body;
    b.applyImpulseAtPoint(impulse, point, true);
  };
  if (hit.blast) {
    for (const p of BODY) {
      const c = parts[p.part].center;
      const d = c.distanceTo(hit.blast);
      if (d > 5) continue;
      const dir = _v.subVectors(c, hit.blast).normalize();
      const k = (1 - d / 5) * p.mass / 22;
      parts[p.part].body.applyImpulse({ x: (120 * dir.x) * k, y: (120 * dir.y + 40) * k, z: (120 * dir.z) * k }, true);
    }
  } else if (hit.part) {
    const W = WEAPON_FX[hit.w] ?? WEAPON_FX.pm;
    pushAt(hit.part, _v.copy(hit.dir).normalize().multiplyScalar(W.push), hit.point);
  } else {
    const c = parts.chest;
    c.body.applyImpulse({ x: -Math.sin(actor.yaw) * 8, y: 0, z: -Math.cos(actor.yaw) * 8 }, true);
  }
  // bone offsets: bone world = body world · offset
  const order = [];
  actor.root.traverse((o) => { if (o.isBone && BONE_BODY[o.name]) order.push(o); });
  const offsets = order.map((bone) => {
    const part = parts[BONE_BODY[bone.name]];
    const bodyM = new THREE.Matrix4().makeTranslation(part.center.x, part.center.y, part.center.z);
    return { bone, part, offset: bodyM.invert().multiply(bone.matrixWorld.clone()) };
  });
  for (const p of Object.values(parts)) p.rest.identity();
  return { bodies, parts, joints, offsets, t: 0, frozen: false };
}

const _bm = new THREE.Matrix4(), _pq = new THREE.Quaternion(), _pp = new THREE.Vector3(), _rq = new THREE.Quaternion();
function stepRagdoll(actor, r, dt) {
  // muscle tone: the death pose holds for a moment, then the body goes limp
  const k = Math.max(0, 1 - r.t / MUSCLE_S);
  if (k > 0) {
    for (const { A, B, kind } of r.joints) {
      if (kind !== 'ball') continue;
      const qa = A.body.rotation(), qb = B.body.rotation();
      // relative rotation error (both started at identity)
      _q.set(qa.x, qa.y, qa.z, qa.w).invert().multiply(_q2.set(qb.x, qb.y, qb.z, qb.w));
      if (_q.w < 0) _q.set(-_q.x, -_q.y, -_q.z, -_q.w);
      const err = _v.set(_q.x, _q.y, _q.z).multiplyScalar(2).applyQuaternion(_q2.set(qa.x, qa.y, qa.z, qa.w));
      const wa = A.body.angvel(), wb = B.body.angvel();
      const stiff = (A === r.parts.pelvis && B === r.parts.chest ? 80 : 40) * k;
      const torque = _w.copy(err).multiplyScalar(-stiff).addScaledVector(_a.set(wb.x - wa.x, wb.y - wa.y, wb.z - wa.z), -4 * k).multiplyScalar(dt);
      B.body.applyTorqueImpulse(torque, true);
      A.body.applyTorqueImpulse(torque.negate(), true);
    }
  }
  // bones follow the bodies, parents first
  for (const { bone, part, offset } of r.offsets) {
    physics.pose(part.body, _pp, _pq);      // interpolated (the muscle torques above keep the raw rotation)
    _bm.compose(_pp, _pq, _s.set(1, 1, 1)).multiply(offset);
    // local = parentWorld^-1 · world
    bone.parent.updateWorldMatrix(false, false);
    _m.copy(bone.parent.matrixWorld).invert().multiply(_bm);
    _m.decompose(bone.position, bone.quaternion, _s);
    bone.updateMatrixWorld(true);
  }
}
