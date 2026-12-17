// WebSocket link to the game server (repo kalkune-16-server).
// Text frames carry JSON events. Binary frames carry the own state (out) and the snapshot of all players (in).

const PROD_URL = 'wss://k16.70-34-221-126.sslip.io/ws';
const DEV_URL = 'ws://127.0.0.1:8787/ws';
const TWO_PI = 2 * Math.PI;

export function createNet({ onOpen, onClose, onEvent, onSnapshot }) {
  const url = new URLSearchParams(location.search).get('server') ?? (import.meta.env.DEV ? DEV_URL : PROD_URL);
  const state = new DataView(new ArrayBuffer(12));
  state.setUint8(0, 1);
  let ws = null;
  const isOpen = () => ws !== null && ws.readyState === WebSocket.OPEN;

  // A hidden tab stops requestAnimationFrame, and the server closes a link that is silent for 30 s.
  setInterval(() => { if (isOpen()) ws.send('{"t":"ping"}'); }, 5000);

  function close() {
    if (!ws) return;
    const s = ws;
    ws = null;          // the handlers of this socket stop here: a close that the caller asked for is not reported
    s.close();
  }

  return {
    connect() {
      close();
      const s = new WebSocket(url);
      s.binaryType = 'arraybuffer';
      s.onopen = () => { if (ws === s) onOpen(); };
      s.onclose = () => { if (ws === s) { ws = null; onClose(); } };
      s.onmessage = (e) => {
        if (ws !== s) return;
        if (typeof e.data === 'string') onEvent(JSON.parse(e.data));
        else if (e.data.byteLength >= 2) {
          const view = new DataView(e.data);
          if (view.getUint8(0) === 2) onSnapshot(view);
        }
      };
      ws = s;
    },
    close,
    send(obj) { if (isOpen()) ws.send(JSON.stringify(obj)); },
    /** Feet position in metres, yaw and pitch in radians, flags bit0 = crouched, weapon 0..3 or 255. */
    sendState(x, y, z, yaw, pitch, flags, weapon) {
      if (!isOpen()) return;
      state.setInt16(1, Math.round(x * 100), true);
      state.setInt16(3, Math.round(y * 100), true);
      state.setInt16(5, Math.round(z * 100), true);
      state.setInt16(7, Math.round((yaw - TWO_PI * Math.round(yaw / TWO_PI)) * 10000), true);
      state.setInt8(9, Math.round(pitch * 80));
      state.setUint8(10, flags);
      state.setUint8(11, weapon);
      ws.send(state.buffer);
    },
    get connected() { return isOpen(); },
  };
}
