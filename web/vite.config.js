import { createHash } from 'node:crypto';
import { readdirSync, readFileSync } from 'node:fs';
import { join, relative, sep } from 'node:path';
import { fileURLToPath } from 'node:url';
import { defineConfig } from 'vite';

// The files of public/ (model, meta, sounds, textures) keep their names: the page asks for them with the hash of their
// content (`asset` in src/assets.js). GitHub Pages lets a browser keep a file for 10 minutes; without the hash a new
// script can meet the old k16_meta.json or k16.glb of the last deploy.
const PUBLIC = fileURLToPath(new URL('public', import.meta.url));

function hashes(dir, out = {}) {
  for (const e of readdirSync(dir, { withFileTypes: true })) {
    const path = join(dir, e.name);
    if (e.isDirectory()) hashes(path, out);
    else if (!e.name.startsWith('.')) out[relative(PUBLIC, path).split(sep).join('/')] = createHash('sha1').update(readFileSync(path)).digest('hex').slice(0, 10);
  }
  return out;
}

export default defineConfig({
  define: { __ASSET_HASH__: JSON.stringify(hashes(PUBLIC)) },
  worker: { format: 'es' },      // lodWorker.js is a module (it imports meshoptimizer)
});
