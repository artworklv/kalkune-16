// The levels of detail off the main thread (lod.js lodCall): meshoptimizer and the cut under the covers (lodCore.js).
// The results are the same as on the main thread: the same WebAssembly, the same inputs, the same code.
import { MeshoptSimplifier } from 'three/addons/libs/meshopt_simplifier.module.js';
import { capIndices, gridOf, uncoveredArrays } from './lodCore.js';

const NO_ATTRIBUTES = new Float32Array(0);

/**
 * An index with fewer triangles: down to `target` indices, with the largest error `error` (a part of the size of the
 * mesh). `lock` (1 for each vertex that stays) is optional. It returns `index` itself when nothing became shorter.
 */
function simplify(index, positions, target, error, flags, lock) {
  if (!MeshoptSimplifier.supported || index.length < 3) return index;
  const out = lock ? MeshoptSimplifier.simplifyWithAttributes(index, positions, 3, NO_ATTRIBUTES, 0, [], lock, target, error, flags)[0]
    : MeshoptSimplifier.simplify(index, positions, 3, target, error, flags)[0];
  return out.length >= 3 && out.length < index.length ? out : index;
}

const buffers = (list) => [...new Set(list.filter((a) => typeof a !== 'number' && a).map((a) => a.buffer))];

self.onmessage = async ({ data }) => {
  const { id, op } = data;
  try {
    await MeshoptSimplifier.ready;
    if (op === 'cap') {
      const levels = capIndices(data.index, data.positions, data.caps, data.far, data.lock, data.flags, simplify);
      self.postMessage({ id, levels }, buffers(levels));
    } else if (op === 'props') {
      const { index, positions, table, base, pruneAbove } = data;
      const first = simplify(index, positions, 0, base);
      const levels = table.map(([part, error], n) => {
        const target = Math.max(3, Math.floor(index.length * part / 3) * 3);
        let ind = simplify(index, positions, target, error);
        if (n === table.length - 1 && ind.length > pruneAbove * index.length) ind = simplify(index, positions, target, error, ['Prune']);
        return ind === index ? -1 : ind;
      });
      const f = first === index ? -1 : first;
      self.postMessage({ id, first: f, levels }, buffers([f, ...levels]));
    } else if (op === 'look') {
      const grids = data.parts.filter((p) => p.cover).map((p) => ({ key: p.key, ...gridOf(p) }));
      const parts = data.parts.map((p) => {
        const far = p.layer ? uncoveredArrays(p, grids) : { index: p.index, lock: null };
        return { key: p.key, levels: capIndices(p.index, p.p, p.caps, far.index, far.lock, ['LockBorder'], simplify) };
      });
      self.postMessage({ id, parts }, buffers(parts.flatMap((p) => p.levels)));
    }
  } catch (e) {
    self.postMessage({ id, error: String(e?.stack ?? e) });
  }
};
