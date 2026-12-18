import * as THREE from 'three';
import { Octree } from 'three/addons/math/Octree.js';

const CELL = 0.6;       // the smallest cell is not larger than this (m)
const _v = new THREE.Vector3();

/**
 * The collision tree of three.js with cells of one size in all directions.
 *
 * `Octree.build` halves the bounds of all triangles down to 17 levels. The site is 544 x 480 m and 20 m high: its cells
 * are flat (8 mm x 0.3 mm x 7 mm at the last level), each wall is in thousands of them, and the tree of houses 16 and
 * 18 had 5 million cells. Here the bounds are a cube and the last level has cells of about 0.5 m: 0.14 million cells
 * for the 3 houses, with the same time for a capsule and for a ray.
 */
export class CubeOctree extends Octree {
  build() {
    const size = this.bounds.getSize(_v);
    const half = Math.max(size.x, size.y, size.z) / 2 + 0.01;
    this.bounds.getCenter(_v);
    this.box = new THREE.Box3(_v.clone().subScalar(half), _v.clone().addScalar(half));
    this.maxLevel = Math.max(0, Math.ceil(Math.log2(2 * half / CELL)) - 1);
    this.split(0);
    return this;
  }
}
