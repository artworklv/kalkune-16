import * as THREE from 'three';
import { house20, BOX16 } from './house20.js';

// The houses of the site. Index 0 = house 16, 1 = house 18, 2 = house 20, 3 = house 14, 4 = the water tower of
// Randene (`wt` of the meta, blender/build_randene.py), 5 = house 22 (`k22` of the meta, blender/build_k22.py), 6 = the
// garages (`gar` of the meta, blender/build_garages.py): the server uses the same numbers. The water tower is a house for the wall holes and the doors; it has no
// flats, lamps or curtains. House 22 is an unfinished shell: no flats, doors, panes, lamps or curtains.
// The garages have doors, lamps and switches. Their cells are `Q1..Q8` with the level `site`: wall holes, no craters;
// `Q9` = the ramp, the fence and the shed: their yard, never cut.
// The last house is the quarter at Jubilejas iela with the yards at Kalkūnes iela (kvartal.js): only the buildings of the yards have wall holes.
//
// Each house has a frame: the game point of its own origin and its turn about the vertical axis. The frame of houses
// 16 and 18 is the game frame. House 20 has the project of house 16 (`plan`): in its frame, each point of it has the
// coordinates of the same point of house 16. The nodes of a house are the children of its `group`, which has the
// transform of the frame. Thus the geometry of house 20 below its group is the geometry of house 16, and a rule in the
// numbers of house 16 (sections of 16 m, storeys of 2.8 m, the stair halls) works for house 20 without a change.
// `y` = the game height of the origin of the frame: the 1st floor of house 20 is `y` above the 1st floor of house 16
// (the ground of the laser scan). A height in the frame of a house = the game height - `y`.
//
// Each house has its own materials (`material`): copies of the materials of k16.glb, with `userData.house` = the
// index of the house. A patch of a shader (weather, lamps, wall holes) can so give each house its own uniforms.
//
// The window panes (`pane__<i>`) have one number range over the houses: house 16 first, then house 18, then house 20,
// then house 14 (`houses[h].panes` of the meta = the number of panes of house h). A pane node belongs to the house
// of its range.

/**
 * @param {object} meta             k16_meta.json
 * @param {THREE.Object3D} root     the loaded model (gltf.scene)
 * @returns {object[]} `{ id, key, name, title, acc, fem, plan, group, x, y, z, yaw, cos, sin, local, world, inside, owns,
 *   material, panes }`: `title` = the name in the HUD ("Дом 16"), `acc` = the same as an object ("дом 16"), `fem` =
 *   a feminine noun (the form of the verbs)
 */
export function createHouses(meta, root) {
  // the first pane of each house, and the end of the last range
  const paneStart = [0];
  for (const h of meta.houses) paneStart.push(paneStart[paneStart.length - 1] + h.panes);
  const same = { x: 0, y: 0, z: 0, yaw: 0, cos: 1, sin: 0, local: (x, z) => [x, z], world: (x, z) => [x, z] };
  const inRects = (rects, x, z, pad) => rects.some(([x0, z0, x1, z1]) => x > x0 - pad && x < x1 + pad && z > z0 - pad && z < z1 + pad);
  const wt = house20(meta.wt);
  const defs = [
    { key: '16', name: 'Kalkūnes iela 16', plan: '16', frame: same, nodes: /^((solid|deco|glass)__[A-D]_|col$|door_(?![KJTNQV])|prop_(?!K20_))/,
      inside: (x, z, pad = 0) => inRects([BOX16], x, z, pad) },
    { key: '18', name: meta.k18.name, plan: '18', frame: same, nodes: /^((solid|deco|glass)__K[1-5]_|col__K18$|door_K[1-5]_)/,
      inside: (x, z, pad = 0) => inRects(meta.k18.boxes, x, z, pad) },
    { key: '20', name: meta.k20.name, plan: '16', frame: house20(meta.k20), nodes: /^((solid|deco|glass)__K[6-9]_|col__K20$|door_K20_|prop_K20_)/ },
    { key: '14', name: meta.k14.name, plan: '14', frame: same, nodes: /^((solid|deco|glass)__J[1-3]_|col__K14$|door_J[1-3]_)/,
      inside: (x, z, pad = 0) => inRects(meta.k14.boxes, x, z, pad) },
    { key: 'WT', name: meta.wt.name, plan: 'WT', frame: wt, nodes: /^((solid|deco|glass)__T[12]_|door_T[12]_)/,
      title: 'Водонапорная башня', acc: 'водонапорную башню', fem: true,
      inside: (x, z, pad = 0) => inRects(meta.wt.boxes, ...wt.local(x, z), pad) },
    { key: '22', name: meta.k22.name, plan: '22', frame: same, nodes: /^((solid|deco|glass)__N[1-5]_|door_N[1-5]_)/,
      inside: (x, z, pad = 0) => inRects(meta.k22.boxes, x, z, pad) },
    { key: 'G', name: meta.gar.name, plan: 'G', frame: same, nodes: /^((solid|deco)__Q\d_|col__Q\d_|door_Q\d_)/, title: 'Гаражи', acc: 'гаражи',
      inside: () => false },
    // the quarter at Jubilejas iela and the yards (kvartal.js): always the last one
    { key: 'KV', name: meta.kv.name, plan: 'KV', frame: same, nodes: /^((solid|deco)__V\d\d_|col__V$|door_V\d\d_)/, title: 'Квартал', acc: 'квартал',
      inside: () => false },
  ];
  return defs.map((d, id) => {
    const f = d.frame;
    let group = root;
    if (f !== same) {
      group = new THREE.Group();
      group.name = `house${d.key}`;
      group.position.set(f.x, f.y, f.z);
      group.rotation.y = f.yaw;
      root.add(group);
      group.updateMatrixWorld(true);
    }
    const copies = new Map();
    const panes = [paneStart[id], paneStart[id + 1]];
    return {
      id, key: d.key, name: d.name, title: d.title ?? `Дом ${d.key}`, acc: d.acc ?? `дом ${d.key}`, fem: !!d.fem, plan: d.plan, group,
      x: f.x, y: f.y, z: f.z, yaw: f.yaw, cos: f.cos, sin: f.sin, local: f.local, world: f.world,
      /** A game point inside the outer walls of the house (`pad` m wider). */
      inside: d.inside ?? f.inside,
      /** The panes of this house: [first, end) of the pane numbers. */
      panes,
      /** A top node of k16.glb that belongs to this house (by its name). */
      owns(name) {
        if (d.nodes.test(name)) return true;
        const pane = /^pane__(\d+)$/.exec(name);
        return !!pane && +pane[1] >= panes[0] && +pane[1] < panes[1];
      },
      /** The material of this house for a material of k16.glb. House 16 has the materials of the file. */
      material(m) {
        if (id === 0) return m;
        let c = copies.get(m);
        if (!c) {
          c = m.clone();
          c.userData.house = id;
          copies.set(m, c);
        }
        return c;
      },
    };
  });
}
