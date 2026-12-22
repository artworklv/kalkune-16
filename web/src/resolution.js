// Dynamic resolution: the 3D picture is drawn at `scale` × the drawing buffer and scaled up by the final pass
// (autumn.js). With the GPU timer (EXT_disjoint_timer_query_webgl2) the scale follows the GPU time of a frame; without
// it, the median frame time of the last 30 frames, with a probe upward that is taken back when it does not hold.
const STEP = 0.05, MIN = 0.6;
const TARGET = 14.0, DOWN = 1.10, UP = 0.70, DOWN_HOLD = 0.5, UP_HOLD = 2.0, COOL = 1.0;   // GPU timer (ms, s)
const FRAME_DOWN = 18.5, FRAME_UP = 17.2, DOWN_HOLD_F = 1.0, PROBE = 5, PROBE_CHECK = 2, BLOCK = 30;  // rAF fallback

/** @param {import('three').WebGLRenderer} renderer */
export function createResolution(renderer) {
  const gl = renderer.getContext(), ext = gl.getExtension('EXT_disjoint_timer_query_webgl2');
  const free = [], pending = [], times = [];
  let open = null, ema = -1, scale = 1, max = 1, enabled = true, over = 0, under = 0, cool = 0, last = 0;
  let probe = 0, check = -1, block = 0, before = 1;
  const q = (v) => Math.min(max, Math.max(MIN, Math.round(v / STEP) * STEP));
  function poll() {
    while (pending.length) {
      const qy = pending[0];
      if (!gl.getQueryParameter(qy, gl.QUERY_RESULT_AVAILABLE)) break;
      const disjoint = gl.getParameter(ext.GPU_DISJOINT_EXT), ns = gl.getQueryParameter(qy, gl.QUERY_RESULT);
      free.push(pending.shift());
      if (!disjoint) ema = ema < 0 ? ns / 1e6 : ema * 0.8 + 0.2 * ns / 1e6;
    }
  }
  return {
    /** Around `autumn.render()`: the GPU time of the frame. */
    begin() { if (!ext || pending.length >= 3) return; open = free.pop() ?? gl.createQuery(); gl.beginQuery(ext.TIME_ELAPSED_EXT, open); },
    end() { if (!open) return; gl.endQuery(ext.TIME_ELAPSED_EXT); pending.push(open); open = null; },
    /** `active` = the game runs (pointer lock): else the scale does not change. Returns the scale. */
    update(dt, now, active) {
      if (last) { times.push(now - last); if (times.length > 30) times.shift(); }
      last = now;
      if (ext) poll();      // also in the pause and with a fixed scale: the settings show the GPU time
      if (!enabled) return (scale = max);
      scale = q(scale);
      if (!active) { over = under = 0; return scale; }
      cool -= dt;
      if (ext) {
        if (ema < 0) return scale;
        over = ema > TARGET * DOWN ? over + dt : 0;
        under = ema < TARGET * UP ? under + dt : 0;
        if (cool <= 0 && over >= DOWN_HOLD && scale > MIN) { scale = q(scale - STEP); cool = COOL; over = 0; }
        else if (cool <= 0 && under >= UP_HOLD && scale < max) { scale = q(scale + STEP); cool = COOL; under = 0; }
        return scale;
      }
      const m = [...times].sort((a, b) => a - b)[times.length >> 1] ?? 16.7;
      over = m > FRAME_DOWN ? over + dt : 0;
      block -= dt; probe += dt;
      if (check > 0 && (check -= dt) <= 0 && m > FRAME_DOWN) { scale = before; block = BLOCK; cool = COOL; }
      else if (cool <= 0 && over >= DOWN_HOLD_F && scale > MIN) { scale = q(scale - STEP); cool = COOL; over = 0; }
      else if (probe >= PROBE && block <= 0 && m <= FRAME_UP && scale < max) { before = scale; scale = q(scale + STEP); check = PROBE_CHECK; probe = 0; cool = COOL; }
      return scale;
    },
    /** The largest scale (graphics option `scale` / 100). */
    set max(v) { max = Math.max(MIN, Math.min(1, v)); },
    get max() { return max; },
    /** Graphics option `dynres`: false = the scale is always `max`. */
    set enabled(v) { enabled = v; },
    get enabled() { return enabled; },
    get scale() { return scale; },
    state: () => ({ scale, gpuMs: ext ? +ema.toFixed(2) : null, mode: ext ? 'timer' : 'frame', enabled, max }),
  };
}
