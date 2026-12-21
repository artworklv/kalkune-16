import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { KTX2Loader } from 'three/addons/loaders/KTX2Loader.js';
import { MeshoptDecoder } from 'three/addons/libs/meshopt_decoder.module.js';

/** The GLTFLoader of the game: KTX2 textures and meshopt buffers (tools/pack_glb.sh). The Basis transcoder is the one of
 * three (KTX2Loader finds it with import.meta.url; Vite copies it into the build). */
export function createGltfLoader(renderer) {
  const ktx2 = new KTX2Loader().detectSupport(renderer);
  return new GLTFLoader().setKTX2Loader(ktx2).setMeshoptDecoder(MeshoptDecoder);
}
