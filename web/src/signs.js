import * as THREE from 'three';
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js';
import { SITE } from './destruction.js';

// The signs at the roads that leave the site (the houses 14 to 22 with their yards, `site` of town_meta.json) for the
// territory made by rule (town.js). [x, z, rotation.y] in the game frame: one sign for each place where a road crosses
// the border (a footpath within 15 m shares the sign of its road), beside the road, its text to the player who leaves.
const SIGNS = [
  [-128.9, -238.1, 0.024], [-237.8, 56.7, 1.622], [101.5, 235.6, -2.301], [302.1, 146.4, -0.944],
  [175.5, 238.2, 2.198], [-206.5, -237.4, -0.134], [299.7, 26.6, -0.857], [292.9, 107.0, -2.457],
  [-236.4, -169.1, 2.772], [-169.0, -237.9, -0.017],
  // behind the quarter at Jubilejas iela (kvartal.js), in the tiles of the territory: with the height of the ground (kv_site.py ground − F1)
  [169.5, -279.9, -0.72, -6.20], [-15.6, -283.2, 0.68, -6.39], [22.9, -424.9, 0.258, -15.21],
];
const W = 3, H = 1.5, DEPTH = 0.04, BOTTOM = 1.2;      // the board, metres; BOTTOM = its lower edge over the ground
const POST = 0.08, POST_X = 1.2, POST_FOOT = -0.4;
const COLLIDE_LAYER = 1;                               // main.js: the collision octree

function texture() {
  const canvas = document.createElement('canvas');
  canvas.width = 1536;
  canvas.height = 768;
  const g = canvas.getContext('2d');
  g.fillStyle = '#f2b01e';
  g.fillRect(0, 0, 1536, 768);
  g.strokeStyle = g.fillStyle = '#111';
  g.lineWidth = 18;
  g.strokeRect(27, 27, 1482, 714);

  // "roadworks": a red triangle with a man who digs
  g.lineJoin = g.lineCap = 'round';
  g.beginPath();
  g.moveTo(235, 205); g.lineTo(405, 515); g.lineTo(65, 515); g.closePath();
  g.fillStyle = '#fff';
  g.fill();
  g.lineWidth = 32;
  g.strokeStyle = '#c4161c';
  g.stroke();
  g.fillStyle = g.strokeStyle = '#111';
  g.beginPath();
  g.arc(226, 318, 18, 0, 2 * Math.PI);
  g.fill();
  const line = (width, ...p) => {
    g.lineWidth = width;
    g.beginPath();
    p.forEach(([x, y], i) => g[i ? 'lineTo' : 'moveTo'](x, y));
    g.stroke();
  };
  line(26, [212, 352], [190, 412]);                     // the back
  line(15, [190, 416], [214, 448], [204, 486]);         // the legs
  line(15, [188, 416], [172, 450], [150, 486]);
  line(12, [214, 356], [240, 390], [264, 398]);         // the arms
  line(8, [222, 372], [296, 440]);                      // the shovel
  g.beginPath();
  g.moveTo(268, 490); g.quadraticCurveTo(318, 408, 366, 490); g.closePath();      // the heap
  g.fill();

  g.textAlign = 'center';
  g.textBaseline = 'middle';
  const text = (s, y, weight, max, width) => {
    g.font = `${weight} 100px Arial, system-ui, sans-serif`;
    g.font = `${weight} ${Math.min(max, 100 * width / g.measureText(s).width)}px Arial, system-ui, sans-serif`;
    g.fillText(s, 965, y);
  };
  text('ВЫ ПОКИДАЕТЕ', 170, 'bold', 130, 1010);
  text('ПРОРАБОТАННЫЙ МИР', 310, 'bold', 130, 1010);
  text('далее генерационный слоп ИИ,', 480, 'normal', 76, 1010);
  text('но не переживайте, работы ведутся', 600, 'normal', 76, 1010);

  const t = new THREE.CanvasTexture(canvas);
  t.colorSpace = THREE.SRGBColorSpace;
  t.anisotropy = 8;
  return t;
}

/**
 * All signs in 2 meshes with world coordinates, as a part of the static building (weather, lamp light, collision).
 * @param {THREE.Object3D[]} ground the ground nodes of the site (`solid__K0_<i>_<j>`)
 * @param {(x: number, z: number) => boolean} detailed the land at the point is modelled (detail.json): no sign there
 */
export function createSigns(ground, detailed) {
  const board = new THREE.BoxGeometry(W, H, DEPTH).translate(0, BOTTOM + H / 2, 0);
  board.setIndex([...board.index.array].filter((_, i) => i < 24 || i >= 30));      // without the +z face: the text is there
  const height = BOTTOM + H - POST_FOOT;
  const post = (x) => new THREE.BoxGeometry(POST, height, POST).translate(x, POST_FOOT + height / 2, -(DEPTH + POST) / 2);
  const frame = mergeGeometries([board, post(-POST_X), post(POST_X)]);
  const face = new THREE.PlaneGeometry(W, H).translate(0, BOTTOM + H / 2, DEPTH / 2);

  const ray = new THREE.Raycaster(), down = new THREE.Vector3(0, -1, 0), up = new THREE.Vector3(0, 1, 0), at = new THREE.Vector3();
  const one = new THREE.Vector3(1, 1, 1), turn = new THREE.Quaternion(), m = new THREE.Matrix4();
  const faces = [], frames = [];
  for (const [x, z, yaw, y] of SIGNS) {
    // 12 m on, along the road that leaves
    if (detailed(x - 12 * Math.sin(yaw), z - 12 * Math.cos(yaw))) continue;
    ray.set(at.set(x, 100, z), down);
    const hit = y === undefined ? ray.intersectObjects(ground, true)[0] : { point: at.set(x, y, z) };
    if (!hit) { console.warn(`signs: no ground at ${x}, ${z}`); continue; }
    m.compose(hit.point, turn.setFromAxisAngle(up, yaw), one);
    faces.push(face.clone().applyMatrix4(m));
    frames.push(frame.clone().applyMatrix4(m));
  }

  const group = new THREE.Group();
  group.name = 'signs';
  group.userData.k16static = true;      // shadows.js: a static caster
  if (!faces.length) return group;
  const add = (geometries, material, name) => {
    material.name = name;               // autumn.js WEATHER, fx.js SURFACES
    const mesh = new THREE.Mesh(mergeGeometries(geometries), material);
    mesh.castShadow = mesh.receiveShadow = true;
    mesh.layers.enable(COLLIDE_LAYER);
    mesh.userData.k16h = SITE;          // the yard: no holes
    group.add(mesh);
  };
  add(faces, new THREE.MeshStandardMaterial({ map: texture(), roughness: 0.6 }), 'k16_town_sign');
  add(frames, new THREE.MeshStandardMaterial({ color: '#8b8f92', roughness: 0.5, metalness: 0.6 }), 'k16_town_cabinet');
  return group;
}
