import * as THREE from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { Octree } from 'three/addons/math/Octree.js';
import { Capsule } from 'three/addons/math/Capsule.js';
import { setupAutumn } from './autumn.js';
import { setupGame } from './game.js';
import { setupDestruction } from './destruction.js';
import { setupAudio } from './audio.js';
import { createPhysics } from './physics.js';
import { createFx, surfaceOf } from './fx.js';
import { createGlass } from './glass.js';
import { loadActors } from './actors.js';

// World: three x = along the building (0..64 m, sections A..D), y = up, z = plan depth
// (0 = entrance facade axis, 9.8 = rear facade axis), as exported by blender/build_k16.py.

const GRAVITY = 20;
const RADIUS = 0.3;
const STAND_H = 1.75;
const CROUCH_H = 0.88;
const EYE_DROP = 0.12;
const COLLIDE_LAYER = 1;
const LEVEL_NAMES = { B1: 'Подвал', F1: '1-й этаж', F2: '2-й этаж', F3: '3-й этаж', F4: '4-й этаж', F5: '5-й этаж', AT: 'Технический чердак', entry: 'Входная площадка' };

const DEBUG = new URLSearchParams(location.search).has('debug');
const $ = (id) => document.getElementById(id);
const overlay = $('overlay');
const playBtn = $('play');
const specBtn = $('spectate');
const resumeBtn = $('resume');
const nameInput = $('name');
const joinBox = $('join');
const netStatus = $('netstatus');
const status = $('status');
const bar = $('bar');
const locEl = $('loc');
const hintEl = $('hint');
const mini = $('minimap').getContext('2d');
const bigCanvas = $('bigmap');
const big = bigCanvas.getContext('2d');

// ---------------------------------------------------------------- renderer, scene, light
const renderer = new THREE.WebGLRenderer({ antialias: true });
renderer.setPixelRatio(Math.min(devicePixelRatio, 1.5));
renderer.setSize(innerWidth, innerHeight);
renderer.shadowMap.enabled = true;
renderer.shadowMap.type = THREE.PCFShadowMap;
// The sun and the building do not move: the shadow map is drawn after loading and again only while a door moves.
renderer.shadowMap.autoUpdate = false;
renderer.domElement.className = 'gl';
document.body.prepend(renderer.domElement);

const scene = new THREE.Scene();
const camera = new THREE.PerspectiveCamera(72, innerWidth / innerHeight, 0.05, 600);
camera.rotation.order = 'YXZ';
scene.add(camera);      // the first-person arms and weapon are children of the camera
// The first-person arms and weapon: layer FP_LAYER, drawn by their own camera over the world (autumn.js).
const FP_LAYER = 2;
const fpCamera = new THREE.PerspectiveCamera(72, innerWidth / innerHeight, 0.01, 10);
fpCamera.layers.set(FP_LAYER);
camera.add(fpCamera);

// sky, light, weather and colour grading: late October in Latgale
const autumn = setupAutumn(renderer, scene, camera, fpCamera, FP_LAYER);

addEventListener('resize', () => {
  camera.aspect = innerWidth / innerHeight;
  camera.updateProjectionMatrix();
  fpCamera.aspect = camera.aspect;
  fpCamera.updateProjectionMatrix();
  renderer.setSize(innerWidth, innerHeight);
  autumn.resize();
});

// ---------------------------------------------------------------- input
const keys = {};
let mapOpen = false;
let game = null;        // multiplayer layer, set after the model is loaded
addEventListener('keydown', (e) => {
  // a name is being typed: its letters must not move the player, open the plan or toggle the rain
  if (e.target === nameInput) { if (e.code === 'Enter') startPlay(); return; }
  keys[e.code] = true;
  if (e.code === 'KeyG' && e.shiftKey) game?.toggleCheat();
  if (e.code === 'KeyE' && canAct() && !game?.defuse()) interact();
  if (e.code === 'KeyF') game?.detonate();
  if (e.code === 'KeyT') game?.cycleFuse();
  if (e.code.startsWith('Digit')) {
    if (game?.cheatOpen) game.cheat(+e.code[5]);
    else game?.selectWeapon(+e.code[5] - 1);
  }
  if (e.code === 'KeyM') { mapOpen = !mapOpen; bigCanvas.style.display = mapOpen ? 'block' : 'none'; }
  if (e.code === 'KeyR') toggleRain();
  if (e.code === 'Space') e.preventDefault();
});
addEventListener('keyup', (e) => { if (e.target !== nameInput) keys[e.code] = false; });
let yaw = 0, pitch = 0;
let mouseDX = 0, mouseDY = 0;     // turn since the last frame: the first-person weapon sways behind it
document.addEventListener('mousemove', (e) => {
  if (document.pointerLockElement !== document.body) return;
  yaw -= e.movementX * 0.0022;
  pitch = THREE.MathUtils.clamp(pitch - e.movementY * 0.0022, -1.5, 1.5);
  mouseDX += e.movementX * 0.0022;
  mouseDY += e.movementY * 0.0022;
});
document.addEventListener('mousedown', (e) => { if (e.button === 0 && document.pointerLockElement === document.body) game?.fire(true); });
document.addEventListener('mouseup', (e) => { if (e.button === 0) game?.fire(false); });
document.addEventListener('wheel', (e) => { if (document.pointerLockElement === document.body) game?.cycleWeapon(Math.sign(e.deltaY)); });

// A spectator and a dead player cannot open doors.
const canAct = () => !game || game.mode === 'menu' || game.alive;

// The model is loaded and the collision tree is built only after the choice in the start panel.
let enter = null;       // the chosen start; it waits for the model, and for a click if the mouse lock needs a new one
function runEnter() {
  const action = enter;
  enter = null;
  action();
}
function choose(action) {
  enter = action;
  if (game) { runEnter(); return; }
  joinBox.hidden = true;
  loadWorld();
}
function startPlay() {
  const name = nameInput.value.trim();
  if (!name) {
    netStatus.textContent = 'Введите имя';
    nameInput.focus();
    return;
  }
  localStorage.setItem('k16.name', name);
  const look = +lookSelect.value || 0;
  localStorage.setItem('k16.look', String(look));
  nameInput.blur();     // else the name field takes the game keys
  choose(() => {
    document.body.requestPointerLock();
    game.join(name, look);
  });
}
// the 8 looks of the characters (blender/build_chars.py): body and clothes, sent to the server on `join`
const lookSelect = $('look');
fetch('chars_meta.json').then((r) => r.json()).then((m) => {
  m.looks.forEach((l, i) => lookSelect.add(new Option(l.name, String(i))));
  lookSelect.value = localStorage.getItem('k16.look') ?? '0';
  if (lookSelect.selectedIndex < 0) lookSelect.value = '0';
}).catch((e) => console.error('chars_meta.json', e));
function onMode(mode, text = '') {
  const menu = mode === 'menu';
  joinBox.hidden = !menu;
  resumeBtn.hidden = menu;
  resumeBtn.textContent = 'Продолжить';
  netStatus.textContent = text;
  if (menu) document.exitPointerLock();
}
nameInput.value = localStorage.getItem('k16.name') ?? '';
playBtn.addEventListener('click', startPlay);
specBtn.addEventListener('click', () => {
  nameInput.blur();
  choose(() => {
    document.body.requestPointerLock();
    game.spectate();
    placePlayer(meta.spawn.x, 6, meta.spawn.z - 6, Math.PI);
  });
});
resumeBtn.addEventListener('click', () => {
  if (enter) runEnter();
  else document.body.requestPointerLock();
});
document.addEventListener('pointerlockchange', () => {
  const locked = document.pointerLockElement === document.body;
  overlay.classList.toggle('hidden', locked);
});

// ---------------------------------------------------------------- world
const octree = new Octree();
octree.layers.set(COLLIDE_LAYER);
const doors = [];
const doorMeshes = [];
let meta = null;
let ladders = [];
let destruction = null;     // holes, collapse, effects (destruction.js)
let world = null;           // collision with holes and ruins: capsuleIntersect, sphereIntersect, rayDistance
let c4Models = null;        // charge and detonator (c4.glb)
const audio = setupAudio({ camera, doors });
const walk = audio.walker(true);
const toggleRain = () => audio.rain(autumn.toggleRain());
let physics = null;         // Rapier world: glass shards, ragdolls (physics.js)
let fx = null;              // bullet holes, dust, sparks, blood (fx.js)
let glass = null;           // breakable panes (glass.js)
let actors = null;          // characters and weapons (actors.js)

function progress(p, text) {
  bar.style.width = `${Math.round(p * 100)}%`;
  if (text) status.textContent = text;
}

async function load() {
  audio.load();           // the game does not wait for the sounds
  meta = await (await fetch('k16_meta.json')).json();
  ladders = meta.ladders;
  const loader = new GLTFLoader();
  const c4 = loader.loadAsync('c4.glb');
  const gltf = await loader.loadAsync('k16.glb', (e) => {
    if (e.total) progress(0.9 * e.loaded / e.total, `Загрузка модели… ${(e.loaded / 1048576).toFixed(1)} МБ`);
  });
  const c4Scene = (await c4).scene;
  c4Models = { charge: c4Scene.getObjectByName('c4'), detonator: c4Scene.getObjectByName('detonator') };
  progress(0.92, 'Сборка коллизий…');
  await new Promise((r) => setTimeout(r, 30));
  const maxAniso = renderer.capabilities.getMaxAnisotropy();
  for (const node of [...gltf.scene.children]) {
    const name = node.name;
    const base = name.split('__')[0];      // static cells are exported as solid__B_F2, deco__A_site, ...
    const collide = base === 'solid' || name === 'col';
    // breakable panes (pane__<i>, also inside door nodes) collide through glass.js and cast no shadow
    node.traverse((o) => {
      if (!o.isMesh) return;
      if (collide) o.layers.enable(COLLIDE_LAYER);
      const mat = o.material;
      if (mat.map) mat.map.anisotropy = maxAniso;
      if (mat.transparent) { mat.depthWrite = false; o.renderOrder = 2; }
      const pane = base === 'pane' || paneIndex(o) >= 0;
      o.castShadow = !pane && name !== 'col';
      o.receiveShadow = !pane;
    });
    if (name === 'col') node.visible = false;
    if (name.startsWith('door_')) addDoor(node);
  }
  autumn.patch(gltf.scene);
  scene.add(gltf.scene);
  buildOctree(gltf.scene);
  physics = await createPhysics(octree);
  destruction = setupDestruction({ renderer, scene, camera, root: gltf.scene, octree, meta, doors, audio, physics });
  world = destruction.world;
  physics.setFilter(world.staticParts);
  audio.scan(gltf.scene, destruction);
  batchCells(gltf.scene);
  // door leaves: cut by holes like decoration (every face), moved by their node at a collapse
  for (const door of doors) {
    const code = 1000 + destruction.cellAt(door.node.position.x, door.node.position.y);
    door.node.traverse((o) => {
      if (!o.isMesh) return;
      o.geometry.setAttribute('k16cell', new THREE.BufferAttribute(new Float32Array(o.geometry.attributes.position.count).fill(code), 1));
      destruction.patch(o.material);
      o.customDepthMaterial = destruction.depthMaterial;
    });
  }
  fx = createFx({ scene, octree, world });
  glass = createGlass({ scene, meta, root: gltf.scene, doors, physics, fx, destruction, world });
  batches.push(...glass.batches);
  progress(0.95, 'Загрузка персонажей…');
  actors = await loadActors({ scene, camera, physics, fx, fpLayer: FP_LAYER, onProgress: (p) => progress(0.95 + 0.05 * p) });
  renderer.shadowMap.needsUpdate = true;
  progress(1, 'Готово.');
}

// Index of a breakable pane object (pane__<i>, or the mesh inside it), else -1.
function paneIndex(o) {
  const m = /^pane__(\d+)$/.exec(o.name) ?? /^pane__(\d+)$/.exec(o.parent?.name ?? '');
  return m ? +m[1] : -1;
}

// The collision octree, as Octree.fromGraphNode, with the surface class of each triangle (bullet effects, sounds of bullets and steps).
function buildOctree(root) {
  root.updateWorldMatrix(true, true);
  root.traverse((obj) => {
    if (!obj.isMesh || !octree.layers.test(obj.layers)) return;
    const geometry = obj.geometry.index !== null ? obj.geometry.toNonIndexed() : obj.geometry;
    const pos = geometry.getAttribute('position');
    const surface = surfaceOf(obj.material.name);
    for (let i = 0; i < pos.count; i += 3) {
      const tri = new THREE.Triangle(
        new THREE.Vector3().fromBufferAttribute(pos, i).applyMatrix4(obj.matrixWorld),
        new THREE.Vector3().fromBufferAttribute(pos, i + 1).applyMatrix4(obj.matrixWorld),
        new THREE.Vector3().fromBufferAttribute(pos, i + 2).applyMatrix4(obj.matrixWorld),
      );
      tri.surface = surface;
      octree.addTriangle(tri);
    }
    if (geometry !== obj.geometry) geometry.dispose();
  });
  octree.build();
}

// Frustum culling of the static building. The build exports it in cells of one section and one level
// (blender/build_k16.py, split_cells). Here all cells with one material become one BatchedMesh: each cell keeps its
// own bounds in the batch, the renderer skips the cells outside the view of each camera (also the shadow camera),
// and the visible cells of one material are drawn in one call. Collision uses the octree built before this step.
function batchCells(root) {
  root.updateMatrixWorld(true);
  const groups = new Map();
  for (const node of [...root.children]) {
    if (!/^(solid|deco)__/.test(node.name)) continue;
    const code = destruction.cellCode(node.name);
    node.traverse((o) => {
      if (!o.isMesh) return;
      // the cell of each vertex: its collapse transform and whether holes cut it (destruction.js)
      o.geometry.setAttribute('k16cell', new THREE.BufferAttribute(new Float32Array(o.geometry.attributes.position.count).fill(code), 1));
      if (!groups.has(o.material)) groups.set(o.material, []);
      groups.get(o.material).push(o);
    });
    node.removeFromParent();
  }
  for (const [material, meshes] of groups) {
    let vertices = 0, indices = 0;
    for (const m of meshes) {
      vertices += m.geometry.attributes.position.count;
      indices += m.geometry.index.count;
    }
    const batch = new THREE.BatchedMesh(meshes.length, vertices, indices, material);
    for (const m of meshes) batch.setMatrixAt(batch.addInstance(batch.addGeometry(m.geometry)), m.matrixWorld);
    batch.castShadow = meshes[0].castShadow;
    batch.receiveShadow = meshes[0].receiveShadow;
    batch.renderOrder = meshes[0].renderOrder;
    destruction.patch(material);
    batch.customDepthMaterial = destruction.depthMaterial;
    batches.push(batch);
    root.add(batch);
  }
}
// During a collapse the cells leave their rest bounds: the renderer must not cull them by those bounds.
const batches = [];
function setCulling(on) {
  for (const b of batches) {
    b.perObjectFrustumCulled = on;
    b.frustumCulled = on;
  }
}

function addDoor(node) {
  const box = new THREE.Box3();
  node.updateWorldMatrix(true, true);
  const inv = new THREE.Matrix4().copy(node.matrixWorld).invert();
  node.traverse((o) => {
    if (!o.isMesh) return;
    o.geometry.computeBoundingBox();
    const b = o.geometry.boundingBox.clone().applyMatrix4(new THREE.Matrix4().multiplyMatrices(inv, o.matrixWorld));
    box.union(b);
  });
  const door = { node, box, target: 0, angle: 0, openAngle: node.userData.open ?? Math.PI / 2, kind: node.userData.kind ?? 'door', fixed: !!node.userData.fixed };
  node.traverse((o) => {
    if (!o.isMesh) return;
    o.userData.door = door;
    const pane = paneIndex(o);
    if (pane >= 0) o.userData.pane = pane;      // glass of the leaf: shots break it (glass.js) instead of stopping
    doorMeshes.push(o);
  });
  doors.push(door);
}

// ---------------------------------------------------------------- player
const player = new Capsule(new THREE.Vector3(), new THREE.Vector3(), RADIUS);
const velocity = new THREE.Vector3();
let onFloor = false, onLadder = false, crouched = false, height = STAND_H;
// A player inside the house at the start of a collapse falls with the floor under them: { cell, feet }.
let ride = null;

function placePlayer(x, feetY, z, yawRad) {
  player.start.set(x, feetY + RADIUS + 0.02, z);
  player.end.set(x, feetY + height - RADIUS + 0.02, z);
  velocity.set(0, 0, 0);
  yaw = yawRad;
  ride = null;
}

function onCollapse(age) {
  setCulling(false);
  const x = player.start.x, z = player.start.z, feet = player.start.y - RADIUS;
  if (game.mode === 'play' && age === 0 && x > -0.3 && x < 64.3 && z > -1.4 && z < 11.2 && feet > -2.6) {
    ride = { cell: destruction.cellAt(x, feet), feet: new THREE.Vector3(x, feet, z) };
  }
}

function onRebuild() {
  setCulling(true);
  ride = null;
  fx.clear();           // a new house: no bullet holes
  for (const d of doors) d.target = d.angle = d.node.rotation.y = 0;
  // a player on the heap over the footprint would stand inside the walls of the new house: to the street
  const x = player.start.x, z = player.start.z, feet = player.start.y - RADIUS;
  if (game.mode === 'play' && game.alive && x > -0.3 && x < 64.3 && z > -1.4 && z < 11.2 && feet > -0.9) {
    placePlayer(8 + 16 * Math.min(3, Math.max(0, Math.floor(x / 16))), -0.96, -9, Math.PI);
  }
}

const _ride = new THREE.Vector3();
function rideCollapse() {
  _ride.copy(ride.feet).applyMatrix4(destruction.cellMatrix(ride.cell));
  player.start.set(_ride.x, _ride.y + RADIUS + 0.02, _ride.z);
  player.end.copy(player.start).y += height - 2 * RADIUS;
  velocity.set(0, 0, 0);
}

function setHeight(h) {
  height = h;
  player.end.copy(player.start).y += h - 2 * RADIUS;
}

function standFree() {
  // full radius plus a margin above the head, lifted off the floor so floor contact does not count
  const test = new Capsule(player.start.clone(), player.start.clone(), RADIUS);
  test.start.y += 0.05;
  test.end.y += STAND_H - 2 * RADIUS + 0.08;
  return !world.capsuleIntersect(test);
}

function collide() {
  onFloor = false;
  respond(world.capsuleIntersect(player));
  respond(glass.collide(player));       // whole window panes
  collideDoors();
}
function respond(r) {
  if (!r) return;
  if (r.normal.y > 0.35) {
    onFloor = true;
    if (velocity.y < 0) velocity.y = 0;
  } else velocity.addScaledVector(r.normal, -r.normal.dot(velocity));
  if (r.normal.y < -0.5 && onLadder && !crouched) { crouched = true; setHeight(CROUCH_H); }
  player.translate(r.normal.multiplyScalar(r.depth));
}

const _p = new THREE.Vector3(), _q = new THREE.Vector3(), _d = new THREE.Vector3(), _quat = new THREE.Quaternion();
function collideDoors() {
  for (const door of doors) {
    const n = door.node;
    if (!n.visible) continue;
    if (Math.abs(n.position.x - player.start.x) > 3 || Math.abs(n.position.z - player.start.z) > 3 || Math.abs(n.position.y - player.start.y) > 3) continue;
    for (const t of [0, 0.5, 1]) {
      _p.lerpVectors(player.start, player.end, t);
      n.worldToLocal(_p);
      _q.copy(_p).clamp(door.box.min, door.box.max);
      _d.subVectors(_p, _q);
      if (Math.abs(_d.y) > 0.01) continue;
      const dist = _d.length();
      if (dist >= RADIUS || dist === 0) continue;
      n.localToWorld(_q);
      if (world.sdf(_q.x, _q.y, _q.z) < -0.1) continue;     // this part of the leaf is blown away
      _d.multiplyScalar((RADIUS - dist) / dist).applyQuaternion(n.getWorldQuaternion(_quat));
      _d.y = 0;
      player.translate(_d);
    }
  }
}

// Ladder zones (sheet 09: hatch 0.88 x 0.94 m above the 5th floor landing, rungs on its rear edge, +z).
let ladder = null;
function ladderZone() {
  const x = player.start.x, z = player.start.z, feet = player.start.y - RADIUS;
  return ladders.find((l) => x > l.X0 - 0.1 && x < l.X1 + 0.1 && z > l.Y0 - 0.15 && z < l.Y1 + 0.1 && feet > l.Z0 - 0.2 && feet < l.Z1) || null;
}

const fwd = new THREE.Vector3(), side = new THREE.Vector3();
function controls(dt) {
  fwd.set(-Math.sin(yaw), 0, -Math.cos(yaw));
  side.set(fwd.z, 0, -fwd.x).negate();
  const accel = (onFloor || onLadder ? 1 : 0.25) * (crouched ? 9 : keys.ShiftLeft || keys.ShiftRight ? 30 : 17);
  const feet = player.start.y - RADIUS;
  const atTop = onLadder && feet > ladder.Z1 - 0.45;
  const wish = new THREE.Vector3();
  // on the ladder W/S climb; at the top W steps off forward
  if (keys.KeyW && (!onLadder || atTop)) wish.add(fwd);
  if (keys.KeyS && !onLadder) wish.sub(fwd);
  if (keys.KeyA) wish.sub(side);
  if (keys.KeyD) wish.add(side);
  if (wish.lengthSq()) velocity.addScaledVector(wish.normalize(), accel * dt);
  if (onLadder) {
    const climb = (keys.KeyW && !atTop ? 1 : 0) - (keys.KeyS ? 1 : 0);
    velocity.y = climb * 1.8;
    if (!atTop) {
      // hold the climber in the hatch opening
      velocity.x += ((ladder.X0 + ladder.X1) / 2 - player.start.x) * 8 * dt;
      velocity.z += ((ladder.Y0 + ladder.Y1) / 2 - player.start.z) * 8 * dt;
    }
  } else if (onFloor && keys.Space) {
    velocity.y = 5.2;
    onFloor = false;
  }
  const wantCrouch = keys.KeyC || keys.ControlLeft || keys.ControlRight;
  if (wantCrouch && !crouched) { crouched = true; setHeight(CROUCH_H); }
  if (!wantCrouch && crouched && standFree()) { crouched = false; setHeight(STAND_H); }
}

function step(dt) {
  const wasOnFloor = onFloor;
  ladder = ladderZone();
  // standing at the foot of the ladder: climb only when pushing W toward the rungs
  const facing = -Math.cos(yaw) > 0.3;
  onLadder = !!ladder && (player.start.y - RADIUS > ladder.Z0 + 0.15 || (keys.KeyW && facing));
  let damping = Math.exp(-6 * dt) - 1;
  if (!onFloor && !onLadder) {
    velocity.y -= GRAVITY * dt;
    damping *= 0.1;
  }
  const vy = velocity.y;
  velocity.addScaledVector(velocity, damping);
  if (!onLadder && !onFloor) velocity.y = vy;
  player.translate(_p.copy(velocity).multiplyScalar(dt));
  collide();
  // keep contact when walking down flights
  if (wasOnFloor && !onFloor && !onLadder && velocity.y <= 0) {
    const save = player.start.y;
    player.translate(_p.set(0, -0.32, 0));
    const r = world.capsuleIntersect(player);
    if (r && r.normal.y > 0.35) {
      // straight up only: a sideways push here would drag the player back at step edges
      player.translate(_p.set(0, Math.min(0.32, r.depth / r.normal.y), 0));
      onFloor = true;
      velocity.y = 0;
    } else player.translate(_p.set(0, save - player.start.y, 0));
  }
  if (player.start.y < -30) placePlayer(meta.spawn.x, meta.spawn.y, meta.spawn.z, Math.PI);
}

// Spectator: free flight through the walls.
const FLY_MIN = new THREE.Vector3(-60, -3, -60), FLY_MAX = new THREE.Vector3(124, 60, 70);
function fly(dt) {
  const cp = Math.cos(pitch);
  fwd.set(-Math.sin(yaw) * cp, Math.sin(pitch), -Math.cos(yaw) * cp);
  side.set(Math.cos(yaw), 0, -Math.sin(yaw));
  _d.set(0, (keys.Space ? 1 : 0) - (keys.KeyC || keys.ControlLeft || keys.ControlRight ? 1 : 0), 0);
  _d.addScaledVector(fwd, (keys.KeyW ? 1 : 0) - (keys.KeyS ? 1 : 0));
  _d.addScaledVector(side, (keys.KeyD ? 1 : 0) - (keys.KeyA ? 1 : 0));
  _d.multiplyScalar((keys.ShiftLeft || keys.ShiftRight ? 20 : 8) * dt);
  _p.copy(player.start).add(_d).clamp(FLY_MIN, FLY_MAX).sub(player.start);
  player.translate(_p);
  velocity.set(0, 0, 0);
}

// ---------------------------------------------------------------- doors
const ray = new THREE.Raycaster();
ray.far = 2.4;
let aimed = null;
function updateAim() {
  ray.setFromCamera({ x: 0, y: 0 }, camera);
  // a door in a hole or in the ruins is gone; one behind a wall is out of reach
  const hit = ray.intersectObjects(doorMeshes, false)
    .find((h) => h.object.userData.door.node.visible && world.sdf(h.point.x, h.point.y, h.point.z) > 0.05);
  _ray.set(ray.ray.origin, ray.ray.direction);
  aimed = hit && hit.distance <= world.rayDistance(_ray, ray.far) + 0.05 ? hit.object.userData.door : null;
  if (aimed) {
    const what = { entrance: 'дверь в подъезд', basement: 'дверь в подвал', apt_door: 'дверь квартиры', balcony: 'балконную дверь', door: 'дверь' }[aimed.kind] || 'дверь';
    hintEl.textContent = `E — ${aimed.target ? 'закрыть' : 'открыть'} ${what}`;
    hintEl.style.display = 'block';
  } else hintEl.style.display = 'none';
}
// A door opens away from the player, so the swinging leaf never sweeps through them. A door with a fixed swing
// opens into its room, as built, unless the player stands inside its sweep there (e.g. in a small toilet).
function interact() {
  if (!aimed) return;
  if (aimed.target) {
    aimed.target = 0;
    game?.onDoor(doors.indexOf(aimed), 0);
    return;
  }
  const p = aimed.node.worldToLocal(camera.position.clone());
  // leaf direction from the hinge (local x/z); a turn by +90° about y sends it to (dz, -dx)
  const dx = (aimed.box.min.x + aimed.box.max.x) / 2;
  const dz = (aimed.box.min.z + aimed.box.max.z) / 2;
  const toward = dz * p.x - dx * p.z;
  const away = Math.abs(aimed.openAngle) * (toward > 0 ? -1 : 1);
  const inSweep = Math.hypot(p.x, p.z) < 2 * Math.hypot(dx, dz) + RADIUS + 0.1;
  aimed.target = aimed.fixed && (Math.sign(aimed.openAngle) === Math.sign(away) || !inSweep) ? aimed.openAngle : away;
  game?.onDoor(doors.indexOf(aimed), aimed.target);
}
function animateDoors(dt) {
  for (const d of doors) {
    if (d.angle === d.target) continue;
    const s = Math.sign(d.target - d.angle) * dt * 2.6;
    d.angle = Math.abs(d.target - d.angle) <= Math.abs(s) ? d.target : d.angle + s;
    d.node.rotation.y = d.angle;
    renderer.shadowMap.needsUpdate = true;
  }
}

// ---------------------------------------------------------------- location HUD and plans
function levelAt(feet) {
  if (feet < -1.2) return 'B1';
  if (feet < -0.3) return 'entry';
  if (feet > 13.85) return 'AT';
  return 'F' + Math.min(5, Math.max(1, Math.floor((feet + 0.6) / 2.8) + 1));
}

function roomAt(level, x, z) {
  const lv = meta.levels[level];
  if (!lv) return null;
  let best = null;
  for (const r of lv.rooms) {
    if (x >= r.X0 && x <= r.X1 && z >= r.Y0 && z <= r.Y1) {
      if (!best || (r.X1 - r.X0) * (r.Y1 - r.Y0) < (best.X1 - best.X0) * (best.Y1 - best.Y0)) best = r;
    }
  }
  return best;
}

let lastLoc = '';
function updateHud() {
  const x = player.start.x, z = player.start.z, feet = player.start.y - RADIUS;
  const inside = x > 0 && x < 64 && z > 0 && z < 9.8;
  let html;
  if (!inside) {
    html = '<b>Двор</b> · Kalkūnes iela 16, Kalkūni';
    if (z < 0 && x > 0 && x < 64) html += ` · у подъезда ${'ABCD'[Math.floor(x / 16)]}`;
    if (z < 0 && feet > 1) html += ' · балкон';
    if (z > 9.8 && feet > 1) html += ' · балкон (обратный фасад)';
  } else {
    const level = levelAt(feet);
    const sec = 'ABCD'[Math.min(3, Math.floor(x / 16))];
    html = `<b>Подъезд ${sec}</b> · ${LEVEL_NAMES[level]}`;
    const r = roomAt(level === 'entry' ? 'F1' : level, x, z);
    if (r && level !== 'AT') {
      if (r.apt) html += ` · кв. <b>${r.apt}</b> (${meta.apartments[r.apt].rooms}-комн.)`;
      html += ` · ${r.name === 'Площадка' ? 'лестничная клетка' : r.name}`;
    }
  }
  if (onLadder) html += ' · лестница к люку';
  if (html !== lastLoc) { locEl.innerHTML = html; lastLoc = html; }
}

function drawPlan(ctx, level, cx, cz, scale, w, h, light) {
  const lv = meta.levels[level === 'entry' ? 'F1' : level];
  ctx.save();
  ctx.clearRect(0, 0, w, h);
  ctx.translate(w / 2 - cx * scale, h / 2 - cz * scale);
  for (const f of lv.fills) {
    ctx.fillStyle = f.color;
    ctx.globalAlpha = light ? 1 : 0.75;
    ctx.fillRect(f.X0 * scale, f.Y0 * scale, (f.X1 - f.X0) * scale, (f.Y1 - f.Y0) * scale);
  }
  ctx.globalAlpha = 1;
  ctx.strokeStyle = '#16303f';
  ctx.lineCap = 'butt';
  for (const [x0, y0, x1, y1, t] of lv.walls) {
    ctx.lineWidth = Math.max(1, t * scale);
    ctx.beginPath();
    ctx.moveTo(x0 * scale, y0 * scale);
    ctx.lineTo(x1 * scale, y1 * scale);
    ctx.stroke();
  }
  if (light) {
    ctx.fillStyle = '#16303f';
    ctx.font = `${Math.max(9, scale * 0.42)}px system-ui`;
    ctx.textAlign = 'center';
    const named = new Set();
    for (const r of lv.rooms) {
      const w = (r.X1 - r.X0) * scale;
      const label = r.name === 'Туалет' ? 'WC' : r.name;
      if (w < ctx.measureText(label).width * 0.8) continue;   // too narrow for its name (corridor legs)
      ctx.fillText(label, (r.X0 + r.X1) / 2 * scale, (r.Y0 + r.Y1) / 2 * scale);
      if (r.apt && !named.has(r.apt) && /^Комната( 1)?$/.test(r.name)) {
        named.add(r.apt);
        ctx.fillText(r.apt, (r.X0 + r.X1) / 2 * scale, ((r.Y0 + r.Y1) / 2 + 0.6) * scale);
      }
    }
  }
  game?.drawOnPlan(ctx, lv.z, scale);
  // player
  const px = player.start.x * scale, pz = player.start.z * scale;
  ctx.translate(px, pz);
  ctx.rotate(-yaw);
  ctx.fillStyle = '#e0452b';
  ctx.beginPath();
  ctx.moveTo(0, -9);
  ctx.lineTo(6, 7);
  ctx.lineTo(-6, 7);
  ctx.closePath();
  ctx.fill();
  ctx.restore();
}

function updateMaps() {
  const feet = player.start.y - RADIUS;
  const level = levelAt(feet);
  drawPlan(mini, level, player.start.x, player.start.z, 11, 240, 240, false);
  if (mapOpen) {
    const s = (bigCanvas.width - 40) / 64;
    drawPlan(big, level, 32, 4.9, s, bigCanvas.width, bigCanvas.height, true);
    big.fillStyle = '#16303f';
    big.font = 'bold 15px system-ui';
    big.textAlign = 'left';
    big.fillText(`${LEVEL_NAMES[level]} — сверху входной фасад`, 20, 20);
  }
}

// ---------------------------------------------------------------- loop
let last = performance.now();
let hudTimer = 0, cullTimer = 0;
// FPS (frames counted over 0.5 s of real time) and the round trip to the server, bottom right
const perfEl = $('perf');
let perfFrames = 0, perfStart = performance.now();
function updatePerf(now) {
  perfFrames++;
  if (now - perfStart < 500) return;
  const fps = Math.round(perfFrames * 1000 / (now - perfStart));
  perfFrames = 0;
  perfStart = now;
  const ping = game?.ping;
  perfEl.textContent = `FPS ${fps} · PING ${ping == null ? '—' : `${Math.round(ping)} мс`}`;
}
const _ray = new THREE.Ray(), _shake = new THREE.Vector3();
function syncCamera() {
  camera.position.copy(player.end);
  camera.position.y += RADIUS - EYE_DROP;
  camera.position.add(destruction.shake(_shake));
  // visual only: the fall of a dead player, the punch of a hit (yaw/pitch stay as aimed)
  const off = game?.viewOffset();
  if (off) {
    camera.position.y -= off.dy;
    camera.rotation.set(pitch + off.pitch, yaw + off.yaw, off.roll);
  } else camera.rotation.set(pitch, yaw, 0);
}
function frame(now = performance.now()) {
  const dt = Math.min(0.05, (now - last) / 1000);
  last = now;
  updatePerf(now);
  if (meta && game) {
    const active = document.pointerLockElement === document.body || DEBUG;
    destruction.update(dt);
    if (ride) rideCollapse();
    else if (active) {
      const sub = 5;
      if (game.mode === 'spec') fly(dt);
      else if (game.mode !== 'play' || game.alive) {
        for (let i = 0; i < sub; i++) {
          controls(dt / sub);
          step(dt / sub);
        }
        walk(_feet.set(player.start.x, player.start.y - RADIUS, player.start.z), dt, crouched, onFloor, onLadder);
      }
    }
    // the steps below run also in the pause: doors, players and shots come from the network
    animateDoors(dt);
    physics.step(dt);
    glass.update(dt);
    fx.update(dt);
    syncCamera();
    audio.update();
    autumn.update(dt);
    if (active && canAct() && !destruction.ruined) updateAim();
    else {
      aimed = null;
      hintEl.style.display = 'none';
    }
    game.update(dt, now / 1000, active);
    const chargeHint = active ? game.chargeHint() : null;
    if (chargeHint) {
      hintEl.textContent = chargeHint;
      hintEl.style.display = 'block';
    }
    hudTimer -= dt;
    if (hudTimer <= 0) { updateHud(); updateMaps(); hudTimer = 0.1; }
    cullTimer -= dt;
    if (cullTimer <= 0) {
      // facade doors stay visible: hiding them would open holes in the facade seen from the yard
      for (const d of doors) d.node.visible = !destruction.ruined && (d.kind === 'entrance' || d.kind === 'basement' || d.kind === 'balcony' || d.node.position.distanceToSquared(camera.position) < 45 * 45);
      cullTimer = 0.5;
    }
  }
  autumn.render();
  requestAnimationFrame(frame);
}

const _feet = new THREE.Vector3(), _view = { yaw: 0, pitch: 0, crouched: false };
const _motion = { speed: 0, onFloor: true, dx: 0, dy: 0 };
let loading = null;
const loadWorld = () => loading ??= load().then(() => {
  placePlayer(meta.spawn.x, meta.spawn.y, meta.spawn.z, Math.PI);
  game = setupGame({
    scene, camera, world, destruction, c4Models, doors, doorMeshes, audio, place: placePlayer, onMode, onCollapse, onRebuild,
    actors, fx, glass, physics, fpLayer: FP_LAYER,
    // the own movement and the mouse turn of this frame: bob and sway of the first-person weapon
    motion: () => {
      _motion.speed = Math.hypot(velocity.x, velocity.z);
      _motion.onFloor = onFloor;
      _motion.dx = mouseDX;
      _motion.dy = mouseDY;
      mouseDX = mouseDY = 0;
      return _motion;
    },
    feet: () => _feet.set(player.start.x, player.start.y - RADIUS, player.start.z),
    view: () => {
      _view.yaw = yaw;
      _view.pitch = pitch;
      _view.crouched = crouched;
      return _view;
    },
  });
  if (DEBUG) {
    overlay.classList.add('hidden');
    // scripted play for automated checks: k16.place(x, feetY, z, yaw), k16.keys.KeyW = true, k16.state()
    window.k16 = {
      keys, doors, octree, world, destruction, player, THREE, velocity, collide, collideDoors, step, controls, renderer, scene, camera,
      fx, glass, physics,
      place: placePlayer,
      look: (y, p = 0) => { yaw = y; pitch = p; },
      interact: () => { updateAim(); interact(); },
      map: (on) => { mapOpen = on; bigCanvas.style.display = on ? 'block' : 'none'; },
      rain: toggleRain,
      audio,
      // multiplayer: nothing connects before join() or spectate(); tick() runs the game layer in a hidden tab
      game,
      join: (name, look = 0) => game.join(name, look),
      actors,
      test: game.test,
      spectate: () => game.spectate(),
      // the camera matrix is otherwise updated only when a frame is drawn: aim (interact, fire) uses it at once
      tick: (dt = 0.066) => { syncCamera(); camera.updateMatrixWorld(); game.update(dt, performance.now() / 1000, true); },
      state: () => ({ x: player.start.x, feet: player.start.y - RADIUS, z: player.start.z, v: velocity.toArray().map((v) => +v.toFixed(2)), onFloor, onLadder, crouched, loc: locEl.textContent, aimed: aimed?.kind ?? null }),
    };
  }
  camera.position.copy(player.end);
  camera.rotation.set(0, yaw, 0);
  updateHud();
  updateMaps();
  if (!enter) return;
  // a long load makes the click on the start panel too old for the mouse lock: then one more click starts the game
  if (navigator.userActivation?.isActive) runEnter();
  else {
    resumeBtn.textContent = 'Начать';
    resumeBtn.hidden = false;
  }
}).catch((e) => {
  status.textContent = `Ошибка загрузки: ${e.message}`;
  console.error(e);
  loading = null;       // the start panel returns: the next choice loads again
  enter = null;
  joinBox.hidden = false;
});
if (DEBUG) loadWorld();   // scripted checks use window.k16 without the start panel
frame();
