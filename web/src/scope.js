import * as THREE from 'three';

// PSO-1 sight of the SVD as a picture in the picture: a 4× scope with a 6° field. A second camera at the eye lens
// draws the world into a texture; the lens (actors.js, `lens`) shows it with the reticle, a little colour fringe and
// the shadow of an eye that is not on the axis at the eye relief.

const FIELD = 6;                 // degrees
const EYE_RELIEF = 0.068;        // m
const RETICLE = 1024;            // px of the reticle texture
const MIL = RETICLE / 100;       // px per thousandth: the field is about 100 thousandths across

// The reticle (an approximation of the real PSO-1 layout, not measured): the aim chevron, 3 chevrons for 1000,
// 1100 and 1200 m below it, the windage scale, the post below and the rangefinder for a 1.7 m target.
function reticleTexture() {
  const canvas = document.createElement('canvas');
  canvas.width = canvas.height = RETICLE;
  const g = canvas.getContext('2d');
  const C = RETICLE / 2;
  const X = (x) => C + x * MIL, Y = (y) => C + y * MIL;
  g.strokeStyle = '#000';
  g.fillStyle = '#000';
  g.lineWidth = 5;
  g.lineCap = 'round';
  const line = (x0, y0, x1, y1) => {
    g.beginPath();
    g.moveTo(X(x0), Y(y0));
    g.lineTo(X(x1), Y(y1));
    g.stroke();
  };
  const chevron = (y, k) => {
    g.beginPath();
    g.moveTo(X(-1.5 * k), Y(y + 2 * k));
    g.lineTo(X(0), Y(y));
    g.lineTo(X(1.5 * k), Y(y + 2 * k));
    g.stroke();
  };
  chevron(0, 1);
  for (const y of [3, 6, 9]) chevron(y, 0.6);
  g.font = `${Math.round(1.6 * MIL)}px sans-serif`;
  g.textAlign = 'center';
  g.textBaseline = 'top';
  for (let i = 1; i <= 10; i++) {
    const len = i % 5 ? 0.7 : 1.4;
    for (const s of [-1, 1]) line(s * i, 0, s * i, len);
  }
  for (const s of [-1, 1]) g.fillText('10', X(s * 10), Y(1.8));
  line(0, 10.5, 0, 50);
  // rangefinder: the target height (1.7 m) between the baseline and the curve gives the distance
  line(-16, 12, -2, 12);
  g.setLineDash([MIL * 0.5, MIL * 0.4]);
  g.beginPath();
  for (let D = 200; D <= 1000; D += 50) {
    const x = X(-15 + (D / 100 - 2) * 1.5), y = Y(12 - 1700 / D);
    if (D === 200) g.moveTo(x, y);
    else g.lineTo(x, y);
  }
  g.stroke();
  g.setLineDash([]);
  g.textBaseline = 'bottom';
  for (const D of [200, 400, 600, 800, 1000]) g.fillText(String(D / 100), X(-15 + (D / 100 - 2) * 1.5), Y(12 - 1700 / D - 0.4));
  const tex = new THREE.CanvasTexture(canvas);
  tex.anisotropy = 4;
  return tex;
}

const LensShader = {
  vertexShader: /* glsl */ `
    varying vec2 vUv;
    void main() { vUv = uv; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }`,
  fragmentShader: /* glsl */ `
    uniform sampler2D tScene;
    uniform sampler2D tReticle;
    uniform vec3 uEye;
    varying vec2 vUv;
    void main() {
      vec2 uvc = vUv * 2.0 - 1.0;
      vec2 c = vUv - 0.5;
      vec3 col = vec3(
        texture2D(tScene, 0.5 + c * 1.004).r,
        texture2D(tScene, 0.5 + c).g,
        texture2D(tScene, 0.5 + c * 0.996).b);
      // the exit pupil: an eye off the axis or off the eye relief sees a dark crescent
      float off = length(uEye.xy);
      float e = off / 0.003;
      float dz = abs(uEye.z - ${EYE_RELIEF.toFixed(3)}) / 0.03;
      vec2 dir = uEye.xy / max(off, 1e-6);
      float vis = 1.0 - smoothstep(0.85 - 0.35 * dz, 1.0 - 0.35 * dz, length(uvc - dir * e * 0.6));
      vis *= 1.0 - smoothstep(0.88, 1.0, length(uvc));
      col = mix(col, vec3(0.0), texture2D(tReticle, vUv).a);
      gl_FragColor = vec4(col * vis, 1.0);
    }`,
};

/** `hdr` = the type (and format) of the HDR targets (autumn.js `hdrFormat`). */
export function createScope(hdr = { type: THREE.HalfFloatType }) {
  // near 0.25: below the capsule radius (a muzzle at a wall does not see through it), and no z-fighting far away
  const camera = new THREE.PerspectiveCamera(FIELD, 1, 0.25, 1200);
  const rt = new THREE.WebGLRenderTarget(512, 512, { ...hdr });
  const material = new THREE.ShaderMaterial({
    uniforms: { tScene: { value: rt.texture }, tReticle: { value: reticleTexture() }, uEye: { value: new THREE.Vector3() } },
    vertexShader: LensShader.vertexShader,
    fragmentShader: LensShader.fragmentShader,
    fog: false,
    depthWrite: true,
  });
  const _p = new THREE.Vector3(), _sz = new THREE.Vector2(), _lp = new THREE.Vector3(), _ep = new THREE.Vector3(), _ws = new THREE.Vector3();
  return {
    camera,
    rt,
    material,
    /** The lens mesh of the weapon in the hand (actors.js), or null. */
    lens: null,
    /** The scope is at the eye: draw its picture this frame. */
    active: false,
    /** The render scale of the main view (autumn.js): the picture follows the pixels of the lens on the screen. */
    renderScale: 1,
    /** Draws the world through the scope (before the main view). */
    render(renderer, scene, viewCamera) {
      const lens = this.lens;
      if (!this.active || !lens) return;
      lens.updateWorldMatrix(true, false);
      lens.matrixWorld.decompose(camera.position, camera.quaternion, _p);
      camera.updateMatrixWorld();
      material.uniforms.uEye.value.copy(lens.worldToLocal(viewCamera.getWorldPosition(_p)));
      // the lens has the radius as scale: the eye position in metres
      material.uniforms.uEye.value.multiplyScalar(lens.scale.x);
      // the texture size follows the diameter of the lens on the screen (256..1024 px, steps of 64)
      const H = renderer.getDrawingBufferSize(_sz).y, d = lens.getWorldPosition(_lp).distanceTo(viewCamera.getWorldPosition(_ep));
      const rpx = lens.getWorldScale(_ws).x / Math.max(d, 0.01) / Math.tan(THREE.MathUtils.degToRad(viewCamera.fov / 2)) * H / 2;
      const want = Math.min(1024, Math.max(256, Math.ceil(2 * rpx * this.renderScale / 64) * 64));
      if (Math.abs(want - rt.width) >= 64) rt.setSize(want, want);
      const prev = renderer.getRenderTarget();
      renderer.setRenderTarget(rt);
      renderer.render(scene, camera);
      renderer.setRenderTarget(prev);
    },
    /** MSAA of the picture in the scope: 4, or 0 for none (graphics option). */
    setSamples(samples) {
      if (rt.samples === samples) return;
      rt.samples = samples;
      rt.dispose();
    },
  };
}
