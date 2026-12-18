// WebSocket link to the game server (repo kalkune-16-server).
// Text frames carry JSON events. Binary frames carry the own state (out) and the snapshot of the players that moved (in).

const PROD_URL = 'wss://k16.70-34-221-126.sslip.io/ws';
const DEV_URL = 'ws://127.0.0.1:8787/ws';
const TWO_PI = 2 * Math.PI;
export const PROTO = 2;         // number of the wire format (PROTO of the server): `join` sends it

export function createNet({ onOpen, onClose, onEvent, onSnapshot }) {
  const url = new URLSearchParams(location.search).get('server') ?? (import.meta.env.DEV ? DEV_URL : PROD_URL);
  const state = new DataView(new ArrayBuffer(12));
  state.setUint8(0, 1);
  const bytes = new Uint8Array(state.buffer), sent = new Uint8Array(12);
  let fresh = true;       // the server has no state of this connection yet
  let ws = null;
  let ping = null;        // round trip of the link in ms (smoothed), null = no answer yet
  const isOpen = () => ws !== null && ws.readyState === WebSocket.OPEN;

  // Keep-alive and round trip: the server answers `pong` with the same clock value at once. A hidden tab stops
  // requestAnimationFrame, and the server closes a link that is silent for 30 s.
  setInterval(() => { if (isOpen()) ws.send(`{"t":"ping","c":${performance.now()}}`); }, 2000);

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
      ping = null;
      fresh = true;
      s.onopen = () => {
        if (ws !== s) return;
        onOpen();
        s.send(`{"t":"ping","c":${performance.now()}}`);
      };
      s.onclose = () => { if (ws === s) { ws = null; onClose(); } };
      s.onmessage = (e) => {
        if (ws !== s) return;
        if (typeof e.data === 'string') {
          const ev = JSON.parse(e.data);
          if (ev.t === 'pong') {
            const rtt = performance.now() - ev.c;
            ping = ping === null ? rtt : ping + (rtt - ping) * 0.3;
          } else onEvent(ev);
        } else if (e.data.byteLength >= 10) {
          const view = new DataView(e.data);
          if (view.getUint8(0) === 2) onSnapshot(view);
        }
      };
      ws = s;
    },
    close,
    send(obj) { if (isOpen()) ws.send(JSON.stringify(obj)); },
    /**
     * Feet position in metres, yaw and pitch in radians, flags bit0 = crouched, weapon 0..3 or 255. A state that is
     * equal to the last one is not sent: the server sends a player to the others only when its state changed.
     */
    sendState(x, y, z, yaw, pitch, flags, weapon) {
      if (!isOpen()) return;
      state.setInt16(1, Math.round(x * 100), true);
      state.setInt16(3, Math.round(y * 100), true);
      state.setInt16(5, Math.round(z * 100), true);
      state.setInt16(7, Math.round((yaw - TWO_PI * Math.round(yaw / TWO_PI)) * 10000), true);
      state.setInt8(9, Math.round(pitch * 80));
      state.setUint8(10, flags);
      state.setUint8(11, weapon);
      let same = !fresh;
      for (let i = 1; same && i < 12; i++) same = bytes[i] === sent[i];
      if (same) return;
      sent.set(bytes);
      fresh = false;
      ws.send(state.buffer);
    },
    get connected() { return isOpen(); },
    /** Round trip of the link in ms, or null (not connected, or no answer yet). */
    get ping() { return isOpen() ? ping : null; },
  };
}
