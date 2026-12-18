import * as THREE from 'three';

// Cached shadow maps.
//
// three.js draws all casters into the shadow map of a light each time the map changes. Here the casters are of 2
// kinds. The static casters (the houses, the doors, the plants: all below an object with `userData.k16static`) go
// into a second map of the light, the cache, only when the scene or the light changed. The moving casters (players,
// bodies, items, debris: all other objects that cast) are drawn in each frame in which they moved: the cache is copied
// into the map of the light (a copy of the depth, no draw call), then only the moving casters are drawn on top.
// Thus a frame in which a player moves has some draw calls for the shadows, not all doors and walls of 3 houses.
//
// The cache of a light is right only for the shadow camera that made it. The sun moves in each frame, its cache is
// made each 0.4° (autumn.js): between two caches the shadow camera of the sun stays as it was for the cache (`pose`).
// Else the shadows of the houses would slide over the ground and jump back.
//
// The rule for the other modules stays:
// - the scene changed (a door moves, a wall breaks, a curtain moves): `renderer.shadowMap.needsUpdate = true`, or
//   `light.shadow.needsUpdate = true` for one light. The static casters of the light are drawn again.
// - only bodies moved: `moved(light)`.
//
// The kind of a caster is a layer: `STATIC_CAST` or `MOVING_CAST`. No camera of the game has these layers; the shadow
// camera gets one of them for one pass (three.js takes the layers of a shadow camera that has more than layer 0).

export const STATIC_CAST = 29, MOVING_CAST = 30;
const STATIC_BIT = 1 << STATIC_CAST, MOVING_BIT = 1 << MOVING_CAST;
const CASTERS = 1 | (1 << 3);      // the layers of the casters before: 0, and 3 (the shadow body of the own player)

/**
 * @param {THREE.WebGLRenderer} renderer
 * @returns {{ moved(light: THREE.Light): void, cached: boolean, state(): object }}
 */
export function setupShadows(renderer) {
  const gl = renderer.getContext(), state = renderer.state, map = renderer.shadowMap;
  const draw = map.render, clear = renderer.clear;
  const caches = new Map();        // light -> the render target with its static casters
  const moving = new Set();        // the lights whose moving casters changed
  const poses = new Map();         // light (not a lamp: its cube does not turn) -> the projection of its shadow camera in the cache
  const stats = { still: 0, moved: 0, casters: [0, 0] };
  let swept = -Infinity, cached = true;

  // The kind of each new caster. A caster keeps its kind. `now` = a cache is made in this frame: a caster that is new
  // must be in it (the cache of a lamp is not made again for a long time). Else twice in a second is enough.
  function sweep(scene, now) {
    const t = performance.now();
    if (!now && t - swept < 500) return;
    swept = t;
    scene.traverse((o) => {
      if (!o.castShadow || !o.isMesh || (o.layers.mask & (STATIC_BIT | MOVING_BIT)) || !(o.layers.mask & CASTERS)) return;
      let fixed = false;
      for (let n = o; n && !fixed; n = n.parent) fixed = n.userData.k16static === true;
      o.layers.enable(fixed ? STATIC_CAST : MOVING_CAST);
      stats.casters[fixed ? 0 : 1]++;
    });
  }

  // One pass of three.js for one light, with the casters of the layers `mask`. `pose` = the shadow camera stays as
  // it was in the pass for the cache: three.js does not aim it at the light again, and it has its projection of then.
  function pass(light, scene, camera, mask, pose = null) {
    const shadow = light.shadow, cam = shadow.camera, was = cam.layers.mask;
    cam.layers.mask = mask;
    map.needsUpdate = true;
    shadow.needsUpdate = true;
    if (pose) {
      _proj.copy(cam.projectionMatrix);
      _inv.copy(cam.projectionMatrixInverse);
      cam.projectionMatrix.copy(pose.proj);
      cam.projectionMatrixInverse.copy(pose.inv);
      shadow.updateMatrices = nothing;
    }
    draw.call(map, [light], scene, camera);
    if (pose) {
      delete shadow.updateMatrices;
      cam.projectionMatrix.copy(_proj);
      cam.projectionMatrixInverse.copy(_inv);
    }
    cam.layers.mask = was;
  }
  const _proj = new THREE.Matrix4(), _inv = new THREE.Matrix4();

  // A target for the static casters of a light with a flat map: the same depth, a small colour (three.js makes its
  // own target with 4 bytes of colour for each texel: 64 MB for the map of the sun). The cube of a lamp is small:
  // three.js makes it.
  function makeCache(live) {
    if (live.isWebGLCubeRenderTarget) return null;
    const target = new THREE.WebGLRenderTarget(live.width, live.height, {
      format: THREE.RedFormat, type: THREE.UnsignedByteType, minFilter: THREE.NearestFilter, magFilter: THREE.NearestFilter, generateMipmaps: false,
    });
    target.depthTexture = new THREE.DepthTexture(live.width, live.height, live.depthTexture.type);
    target.depthTexture.format = live.depthTexture.format;
    target.depthTexture.minFilter = target.depthTexture.magFilter = THREE.NearestFilter;
    return target;
  }

  // The depth of `from` into `to` (the same size and depth format).
  function copy(from, to) {
    const a = renderer.properties.get(from).__webglFramebuffer, b = renderer.properties.get(to).__webglFramebuffer;
    state.setScissorTest(false);
    for (let i = 0, n = Array.isArray(a) ? a.length : 1; i < n; i++) {
      state.bindFramebuffer(gl.READ_FRAMEBUFFER, n > 1 ? a[i] : a);
      state.bindFramebuffer(gl.DRAW_FRAMEBUFFER, n > 1 ? b[i] : b);
      gl.blitFramebuffer(0, 0, from.width, from.height, 0, 0, from.width, from.height, gl.DEPTH_BUFFER_BIT, gl.NEAREST);
    }
    // three.js knows the bound framebuffers only through `state`
    state.bindFramebuffer(gl.READ_FRAMEBUFFER, null);
    state.bindFramebuffer(gl.DRAW_FRAMEBUFFER, null);
  }

  // In place of the shadow pass of three.js: it runs at the start of each `renderer.render`, with the lights that
  // cast. It has work only in the first render of a frame.
  map.render = function (lights, scene, camera) {
    if (!map.enabled || !lights.length) return;
    const late = map.needsUpdate;      // set after `lights.update` of this frame, or before the lamps exist
    map.needsUpdate = false;
    let work = late;
    for (const light of lights) work ||= light.shadow.needsUpdate || moving.has(light);
    if (!work) return;
    if (!cached) {
      // as three.js does it: all casters of each light whose map changed
      for (const light of lights) {
        if (light.shadow.needsUpdate || moving.has(light) || late) pass(light, scene, camera, light.shadow.camera.layers.mask);
      }
      moving.clear();
      return;
    }
    let fresh = late;      // a cache is made in this frame
    for (const light of lights) fresh ||= light.shadow.needsUpdate || (moving.has(light) && !caches.has(light));
    sweep(scene, fresh);
    for (const light of lights) {
      const shadow = light.shadow;
      const still = shadow.needsUpdate || late || !caches.has(light);
      if (!still && !moving.has(light)) continue;
      if (!shadow.map) pass(light, scene, camera, MOVING_BIT);      // three.js makes the map of the light
      if (still) {
        const live = shadow.map;
        shadow.map = caches.get(light) ?? makeCache(live);
        pass(light, scene, camera, STATIC_BIT);
        caches.set(light, shadow.map);
        shadow.map = live;
        if (!light.isPointLight) {
          const pose = poses.get(light) ?? { proj: new THREE.Matrix4(), inv: new THREE.Matrix4() };
          pose.proj.copy(shadow.camera.projectionMatrix);
          pose.inv.copy(shadow.camera.projectionMatrixInverse);
          poses.set(light, pose);
        }
        stats.still++;
      } else stats.moved++;
      copy(caches.get(light), shadow.map);
      renderer.clear = nothing;       // the pass of three.js clears the map first: here it draws on the copy
      pass(light, scene, camera, MOVING_BIT, poses.get(light));
      renderer.clear = clear;
    }
    moving.clear();
  };

  return {
    /** The moving casters in the reach of `light` changed: its map is made again from its cache in the next frame. */
    moved(light) { moving.add(light); },
    /** `false` = all casters are drawn each time, as three.js does it (to compare). */
    get cached() { return cached; },
    set cached(on) {
      cached = on;
      for (const target of caches.values()) {
        target.depthTexture?.dispose();
        target.dispose();
      }
      caches.clear();
      poses.clear();
      map.needsUpdate = true;
    },
    /** Passes since the start: `still` = with the static casters, `moved` = only the moving casters; the casters of each kind. */
    state: () => ({ cached, still: stats.still, moved: stats.moved, casters: [...stats.casters], caches: caches.size }),
  };
}

function nothing() {}
