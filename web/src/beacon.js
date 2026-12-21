import * as THREE from 'three';

// The red obstruction light on the mast of the water tower of Randene (AGENTS.md, section 2g; `wt.beacon` of
// k16_meta.json). It is on from dusk to dawn (the common clock of autumn.js), off by day, and off when the tower falls
// or a wall hole takes it. Its glass (material k16_wt_beacon) glows; a halo shows it from far away, as the eye sees a
// small red lamp at night. It lights nothing: a low-intensity obstruction light, no lamp of lights.js.

const RED = new THREE.Color(1.0, 0.08, 0.04);

function haloTexture() {
  const size = 64, c = document.createElement('canvas');
  c.width = c.height = size;
  const g = c.getContext('2d');
  const grad = g.createRadialGradient(size / 2, size / 2, 0, size / 2, size / 2, size / 2);
  grad.addColorStop(0, 'rgba(255,255,255,1)');
  grad.addColorStop(0.12, 'rgba(255,120,100,0.9)');
  grad.addColorStop(0.4, 'rgba(255,40,20,0.25)');
  grad.addColorStop(1, 'rgba(255,0,0,0)');
  g.fillStyle = grad;
  g.fillRect(0, 0, size, size);
  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  return tex;
}

/**
 * @param {object} o
 * @param {THREE.Scene} o.scene
 * @param {THREE.Camera} o.camera
 * @param {object} o.meta           k16_meta.json
 * @param {object} o.house          houses.js: the water tower (its frame)
 * @param {object} o.destruction    destruction.js: `house(id)` (collapse), `world.sdf` (wall holes)
 */
export function setupBeacon({ scene, camera, meta, house, destruction }) {
  const [bx, by, bz] = meta.wt.beacon;
  const [x, z] = house.world(bx, bz);
  const at = new THREE.Vector3(x, house.y + by, z);
  // the glass of the lamp in the batches of the tower
  const glass = [];
  scene.traverse((o) => {
    const m = o.material;
    if (o.isMesh && m && !Array.isArray(m) && m.name === 'k16_wt_beacon' && !glass.includes(m)) glass.push(m);
  });
  for (const m of glass) m.emissive = RED.clone();
  const halo = new THREE.Sprite(new THREE.SpriteMaterial({ map: haloTexture(), color: RED, blending: THREE.AdditiveBlending, depthWrite: false, transparent: true }));
  halo.position.copy(at);
  halo.renderOrder = 3;
  scene.add(halo);
  let level = 0;
  const _v = new THREE.Vector3();
  return {
    /** `day` = 1 by day, 0 by night (autumn.js `state().day`). */
    update(dt, day) {
      const H = destruction.house(house.id);
      const whole = !H.collapsing && !H.ruined && destruction.world.sdf(at.x, at.y, at.z) > 0.05;
      const want = whole ? THREE.MathUtils.clamp((0.55 - day) / 0.35, 0, 1) : 0;
      // the lamp needs a second to come on, and goes off at once
      level = want < level ? want : Math.min(want, level + dt);
      for (const m of glass) m.emissiveIntensity = 2.5 * level;
      halo.visible = level > 0.01;
      if (!halo.visible) return;
      const d = _v.copy(at).sub(camera.position).length();
      halo.scale.setScalar(THREE.MathUtils.clamp(d * 0.02, 0.4, 8));
      halo.material.opacity = level;
    },
    state: () => ({ level, at: at.toArray(), glass: glass.length }),
  };
}
