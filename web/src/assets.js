/* global __ASSET_HASH__ */
// The URL of a file of public/ with the hash of its content (vite.config.js): after a deploy the browser loads the new
// file and not the copy in its cache.

/** @param {string} name   path in public/, for example 'k16.glb' or 'sfx/door_1.ogg' */
export function asset(name) {
  const hash = __ASSET_HASH__[name];
  return hash ? `${name}?v=${hash}` : name;
}
