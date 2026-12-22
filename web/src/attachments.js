import * as THREE from 'three';
import { GUNS, SIGHT, MUZZLE, UNDER, SIDE, MAG, SKIN, effective, mod, isPistol } from './arsenal.js';

// The modules of the weapons (attachments.glb, blender/build_attachments.py) on a clone of a weapon model: sights with
// their base, suppressors, grips, the bipod, the laser and the light; the extended magazine and the skins are made here.
// The origin of a module model is its mount: the empties mount_sight, mount_muzzle, mount_under and mount_side of the
// weapon. All positions are in the space of the weapon root (three axes: forward -Z, up +Y, metres).

/** The node of `root` with the extra `role` (the loader makes node names unique: muzzle, muzzle_1, ...). */
export const findNode = (root, role) => {
  let hit = null;
  root.traverse((o) => { if (!hit && o.userData.role === role) hit = o; });
  return hit;
};

// skins: a paint (linear RGB) over the colour map, `cover` = how much it hides; the light and dark places of the map
// stay (a factor alone shows nothing on a black gun). Paint is not a metal; gold is a metal of its own.
const SKINS = {
  black: { paint: [0.016, 0.016, 0.018], cover: 0.85 }, sand: { paint: [0.42, 0.3, 0.17], cover: 0.85 },
  olive: { paint: [0.085, 0.1, 0.042], cover: 0.85 }, winter: { paint: [0.6, 0.64, 0.68], cover: 0.88 },
  gold: { paint: [0.95, 0.6, 0.18], cover: 0.95, metal: true },
};

// The window of a reflex sight: a faint tint and the mark. The mark lies on the bore line at infinity: its place is the
// angle of the view ray in the frame of the weapon, so it stays on the target when the eye moves. One program for all.
const WINDOW = {
  vertexShader: /* glsl */ `
    varying vec3 vRay;
    varying vec2 vUv;
    void main() {
      vUv = uv;
      vec4 mv = modelViewMatrix * vec4(position, 1.0);
      vRay = position - (inverse(modelViewMatrix) * vec4(0.0, 0.0, 0.0, 1.0)).xyz;
      gl_Position = projectionMatrix * mv;
    }`,
  fragmentShader: /* glsl */ `
    uniform int uKind;
    varying vec3 vRay;
    varying vec2 vUv;
    float disc(vec2 p, float r, float w) { return 1.0 - smoothstep(r - w, r + w, length(p)); }
    float ring(vec2 p, float r, float t, float w) { return 1.0 - smoothstep(t - w, t + w, abs(length(p) - r)); }
    float seg(vec2 p, vec2 a, vec2 b, float t, float w) {
      vec2 pa = p - a, ba = b - a;
      return 1.0 - smoothstep(t - w, t + w, length(pa - ba * clamp(dot(pa, ba) / dot(ba, ba), 0.0, 1.0)));
    }
    void main() {
      float m = 0.0;
      if (vRay.z < 0.0) {
        vec2 a = vRay.xy / -vRay.z * 1000.0;       // thousandths
        float w = max(length(fwidth(a)) * 0.6, 0.05);
        if (uKind == 0) m = max(disc(a, 0.9, w), max(seg(a, vec2(-5.0, -5.5), vec2(0.0, -1.8), 0.6, w), seg(a, vec2(5.0, -5.5), vec2(0.0, -1.8), 0.6, w)));
        else if (uKind == 1) m = max(disc(a, 1.0, w), a.y < 1.5 ? ring(a, 7.0, 0.5, w) : 0.0);
        else if (uKind == 2) {
          m = max(disc(a, 0.8, w), ring(a, 9.5, 0.55, w));
          vec2 b = abs(a);
          m = max(m, max(seg(b, vec2(9.5, 0.0), vec2(12.0, 0.0), 0.55, w), seg(b, vec2(0.0, 9.5), vec2(0.0, 12.0), 0.55, w)));
        } else m = disc(a, 1.4, w);
      }
      // the glass: a cold tint, more at its edge
      vec2 e = abs(vUv * 2.0 - 1.0);
      float edge = smoothstep(0.8, 1.0, max(e.x, e.y));
      vec3 glass = vec3(0.10, 0.16, 0.20) * (0.3 + edge);
      float alpha = max(0.10 + 0.25 * edge, m);
      gl_FragColor = vec4(mix(glass * 0.35, vec3(9.0, 0.35, 0.12), m), alpha);
    }`,
};
const KINDS = ['kobra', 'okp7', 'holo', 'rmr'];

const _box = new THREE.Box3(), _v = new THREE.Vector3();
const X = new THREE.Vector3(1, 0, 0);
/** A point of an extra (Blender axes: +Y forward, +Z up) in the space of the weapon. */
const fromBlender = ([x, y, z]) => new THREE.Vector3(x, z, -y);

/** The legs of a bipod: `t` = 0 folded along the barrel .. 1 open. */
export function setLegs(legs, t) {
  const a = legs.fold * (1 - t);
  legs.node.quaternion.setFromAxisAngle(X, a);
  legs.node.position.copy(legs.hinge).sub(_v.copy(legs.hinge).applyQuaternion(legs.node.quaternion));
}

/**
 * @param {object} gltf   attachments.glb
 * @param {object} light  lights.js (`patch`)
 */
export function createAttachments(gltf, light) {
  const models = {};
  for (const root of [...gltf.scene.children]) {
    root.removeFromParent();
    root.position.set(0, 0, 0);
    root.quaternion.identity();
    root.traverse((o) => { if (o.isMesh) { o.castShadow = false; o.receiveShadow = true; } });
    models[root.name] = root;
  }
  const model = (id) => {
    if (!models[id]) throw new Error(`attachments.glb: no ${id}`);
    return models[id].clone();
  };
  const windowMats = KINDS.map((_, i) => new THREE.ShaderMaterial({
    uniforms: { uKind: { value: i } }, ...WINDOW, transparent: true, depthWrite: false, side: THREE.DoubleSide, fog: false,
  }));

  const glassGeo = new THREE.CircleGeometry(1, 32);
  const glassMat = new THREE.MeshStandardMaterial({ color: 0x0a1420, roughness: 0.12, metalness: 0.1 });
  light.patch(glassMat);

  const skins = new Map();      // `<material uuid>|<skin>` -> the material in this skin
  function skinned(m, id) {
    const S = SKINS[id];
    if (!S) return m;
    const key = `${m.uuid}|${id}`;
    let out = skins.get(key);
    if (out) return out;
    out = m.clone();
    out.metalness = S.metal ? 1 : 0.12;
    out.roughness = S.metal ? 0.45 : 1;
    if (S.metal) out.metalnessMap = null;
    const paint = { value: new THREE.Vector4(...S.paint, S.cover) };
    out.onBeforeCompile = (s) => {
      s.uniforms.k16Paint = paint;
      s.fragmentShader = `uniform vec4 k16Paint;\n${s.fragmentShader.replace('#include <map_fragment>', `#include <map_fragment>
  float k16Shade = clamp(dot(diffuseColor.rgb, vec3(0.3, 0.6, 0.1)) * 5.0, 0.0, 1.0);
  diffuseColor.rgb = mix(diffuseColor.rgb, k16Paint.rgb * (0.7 + 0.6 * k16Shade), k16Paint.a);`)}`;
    };
    out.customProgramCacheKey = () => 'k16skin';
    light.patch(out);           // a clone loses the light of the lamps
    skins.set(key, out);
    return out;
  }

  /** The PSO-1 and the other magnifying sights have their own lens, drawn by the game. */
  const lensOf = (e, r) => ({ x: e.x, y: e.y, z: e.z, r });

  /**
   * Puts the modules `mods` on `obj`, a clone of the model of gun `w` at rest (its root has no turn). Returns the places
   * of the weapon: { x, y (the line of the sights along -Z), eye (z of the eye), sway, lens (or null), scope (the row of
   * MODS of a magnifying sight, or null), muzzle (node), beam (node of the laser or the light, or null), side
   * (`none`, `laser`, `light`), legs (or null: { node, hinge, fold }) }. `iron` = the sight line of the gun as built:
   * { x, y, eye, sway, lens }.
   */
  function fit(obj, w, mods, iron) {
    const G = GUNS[w], E = effective(w, mods);
    const sight = mod(mods, SIGHT).id, muzzleMod = mod(mods, MUZZLE).id, under = mod(mods, UNDER).id, side = mod(mods, SIDE).id;
    const at = (role) => {
      const n = findNode(obj, role);
      if (!n) throw new Error(`${G.id}: no ${role}`);
      return n.position;
    };
    const add = (id, pos, parent = obj) => {
      const m = model(id);
      m.position.copy(pos);
      parent.add(m);
      return m;
    };
    const S = { x: iron.x, y: iron.y, eye: iron.eye, sway: iron.sway, lens: null, scope: E.scope, muzzle: findNode(obj, 'muzzle'), beam: null, side, legs: null };

    // the extended magazine: the clip tracks move the group, the mesh in it is longer
    const magMesh = findNode(obj, 'mag');
    if (mods[MAG] && magMesh) {
      const g = new THREE.Group();
      g.userData.role = 'mag';
      magMesh.parent.add(g);
      g.add(magMesh);
      delete magMesh.userData.role;
      _box.makeEmpty();
      magMesh.traverse((o) => { if (o.isMesh) { if (!o.geometry.boundingBox) o.geometry.computeBoundingBox(); _box.union(o.geometry.boundingBox); } });
      const box = G.id === 'pkp' || G.id === 'm249', sy = box ? 1.2 : 1.3, sx = box ? 1.2 : 1, cx = (_box.min.x + _box.max.x) / 2;
      magMesh.scale.set(sx, sy, 1);
      magMesh.position.set(cx * (1 - sx), _box.max.y * (1 - sy), 0);
    }

    // the sight
    const own = findNode(obj, 'scope');
    if (own) own.visible = sight === G.def?.sight;
    if (own?.visible) S.lens = iron.lens;
    else if (sight === 'none') {
      const front = findNode(obj, 'sight_iron'), rear = findNode(obj, 'eye_iron');
      if (front && rear) { S.x = front.position.x; S.y = front.position.y; S.eye = rear.position.z; }
    } else {
      const handle = findNode(obj, 'handle');
      if (handle) handle.visible = false;
      // the sight of a pistol moves with its slide, that of a belt-fed gun with its feed cover
      const seat = findNode(obj, isPistol(w) ? 'bolt' : 'cover') ?? obj;
      const base = at('mount_sight');
      const m = add(`a_${sight}`, base, seat);
      if (sight !== 'rmr') m.add(model(G.rail === 'dovetail' ? 'base_dovetail' : 'base_rail'));
      const axis = findNode(m, 'sight').position;
      S.x = base.x + axis.x;
      S.y = base.y + axis.y;
      const lens = findNode(m, 'lens');
      if (lens) {
        S.lens = lensOf(_v.copy(base).add(lens.position), lens.userData.r);
        // dark glass for all who do not look through it; the picture (scope.js) lies in front of it
        const glass = new THREE.Mesh(glassGeo, glassMat);
        glass.scale.setScalar(lens.userData.r);
        glass.position.copy(lens.position).z -= 0.0008;
        glass.userData.window = true;
        m.add(glass);
        S.eye = S.lens.z + E.scope.scope.relief;
      } else {
        const win = findNode(m, 'window');
        const pane = new THREE.Mesh(paneGeo(win.userData.w, win.userData.h), windowMats[KINDS.indexOf(sight)]);
        pane.position.copy(win.position);
        pane.renderOrder = 3;
        pane.userData.window = true;
        m.add(pane);
        // the eye 17 cm behind the window; a pistol stays at the length of the arms
        S.eye = isPistol(w) ? iron.eye : base.z + win.position.z + 0.17;
      }
    }

    // the muzzle
    if (muzzleMod !== 'none') {
      const id = muzzleMod === 'comp' ? 'a_comp' : `a_supp_${G.cls === 'pistol' || G.id === 'mp5' ? 'pistol' : G.cls === 'heavy' ? 'heavy' : 'rifle'}`;
      const m = add(id, at('mount_muzzle'));
      S.muzzle.position.copy(m.position).add(findNode(m, 'tip').position);
    }

    // under the barrel
    let legs = findNode(obj, 'bipod');
    if (under !== 'none') {
      const m = add(`a_${under}`, at('mount_under'));
      if (under === 'bipod') legs = findNode(m, 'legs');
    }
    if (legs) {
      S.legs = { node: legs, hinge: fromBlender(legs.userData.hinge), fold: THREE.MathUtils.degToRad(legs.userData.fold) };
      setLegs(S.legs, 0);
    }

    if (side !== 'none') {
      const m = add(`a_${side}`, at('mount_side'));
      if (isPistol(w)) m.rotation.z = Math.PI / 2;       // under the frame, not at the left side
      S.beam = findNode(m, 'beam');
    }

    const skin = mod(mods, SKIN).id;
    if (skin !== 'stock') obj.traverse((o) => { if (o.isMesh && !o.userData.window) o.material = skinned(o.material, skin); });
    return S;
  }

  const panes = new Map();
  function paneGeo(pw, ph) {
    const key = `${pw}|${ph}`;
    if (!panes.has(key)) panes.set(key, new THREE.PlaneGeometry(pw, ph));
    return panes.get(key);
  }

  return { fit, models };
}
