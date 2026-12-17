import * as THREE from 'three';
import { createNet } from './net.js';
import { surfaceOf } from './audio.js';

// Multiplayer layer: the other players, weapons, armor, items, rockets and the combat HUD.
// The server (repo kalkune-16-server) owns HP, armor, ammo, items, deaths and respawns. This client owns its
// movement and reports its hits. The weapon numbers come from the server (`welcome`); names and looks are here.

const WEAPONS = [
  { name: 'Пистолет', color: 0x2b2b2b, size: [0.05, 0.10, 0.20], spread: 0.006 },
  { name: 'Автомат', color: 0x4a3b2a, size: [0.06, 0.12, 0.60], spread: 0.012 },
  { name: 'Винтовка', color: 0x3b4a2a, size: [0.05, 0.10, 0.95], spread: 0 },
  { name: 'Базука', color: 0x56603a, size: [0.14, 0.14, 1.00], spread: 0 },
];
const ARMOR = { name: 'Бронежилет', color: 0x3d6fb3, size: [0.45, 0.5, 0.2] };
const KINDS = [...WEAPONS, ARMOR];     // item kind k: 0..3 = weapon index, 4 = armor
const BAZOOKA = 3;
const ARMOR_KIND = 4;
const NO_WEAPON = 255;
const SEND_DT = 0.066;                 // state rate = server tick
const SNAP_DT = 0.0667;
const RESPAWN = 5;                     // seconds, as on the server
const TWO_PI = 2 * Math.PI;

const round2 = (n) => Math.round(n * 100) / 100;
const point = (v) => [round2(v.x), round2(v.y), round2(v.z)];
const unit = (v) => [Math.round(v.x * 1e4) / 1e4, Math.round(v.y * 1e4) / 1e4, Math.round(v.z * 1e4) / 1e4];
const clock = () => performance.now() / 1000;

export function setupGame(ctx) {
  const { scene, camera, octree, audio } = ctx;
  const $ = (id) => document.getElementById(id);
  const ui = { stats: $('stats'), feed: $('feed'), toast: $('toast'), dead: $('dead'), online: $('online'), hurt: $('hurt'), cross: $('cross') };

  let mode = 'menu', alive = false, welcomed = false, myId = 0, myName = '';
  let hp = 0, armor = 0, cur = -1;
  const ammo = [-1, -1, -1, -1];
  let rules = null, rocketRule = null;          // from `welcome`
  let firing = false, active = false, lastFire = 0, lastSend = 0, lastWheel = 0, kick = 0, spin = 0;
  let killer = 0, deadUntil = 0, deadText = '', retryTimer = 0, toastTimer = 0;

  const players = new Map();     // id -> remote player
  const items = new Map();       // id -> { id, k, p, mesh, asked }
  const rockets = new Map();     // rid -> { owner, o, d, t0, s, reach, mesh }
  const hitMeshes = [];          // bodies of the remote players
  const tracers = [];            // pooled lines
  const blasts = [];             // { mesh, p, t0 }

  // ---------------------------------------------------------------- shared looks
  const kindGeo = KINDS.map((k) => new THREE.BoxGeometry(...k.size));
  const kindMat = KINDS.map((k) => new THREE.MeshStandardMaterial({ color: k.color, roughness: 0.55, metalness: 0.3, emissive: k.color, emissiveIntensity: 0.35 }));
  const bodyGeo = new THREE.CapsuleGeometry(0.3, 1.15, 4, 8);
  const visorGeo = new THREE.BoxGeometry(0.3, 0.12, 0.1);
  const visorMat = new THREE.MeshStandardMaterial({ color: 0x111111, roughness: 0.3 });
  const rocketGeo = new THREE.CylinderGeometry(0.05, 0.05, 0.5);
  const rocketMat = new THREE.MeshStandardMaterial({ color: 0x332b22, emissive: 0xff7a1a, emissiveIntensity: 2 });
  const blastGeo = new THREE.SphereGeometry(1, 16, 10);
  const tracerMat = new THREE.LineBasicMaterial({ color: 0xffe9a8, transparent: true, opacity: 0.85 });
  const UP = new THREE.Vector3(0, 1, 0);

  const rc = new THREE.Raycaster();
  const _ray = new THREE.Ray();
  const _o = new THREE.Vector3(), _d = new THREE.Vector3(), _p = new THREE.Vector3(), _a = new THREE.Vector3(), _c = new THREE.Vector3();
  const _hit = new THREE.Vector3(), _tris = [];

  // ---------------------------------------------------------------- first-person weapon
  // Drawn over the world, so the barrel does not cut into a near wall.
  const hand = new THREE.Group();
  hand.position.set(0.22, -0.2, -0.45);
  const handMeshes = WEAPONS.map((w, i) => {
    const mat = kindMat[i].clone();
    mat.depthTest = false;
    mat.transparent = true;
    const m = new THREE.Mesh(kindGeo[i], mat);
    m.position.z = 0.15 - w.size[2] / 2;      // the rear end stays near the hand
    m.renderOrder = 999;
    m.visible = false;
    hand.add(m);
    return m;
  });
  camera.add(hand);

  // ---------------------------------------------------------------- HUD (textContent only: the names come from other users)
  function flasher(el, cls, ms) {
    let timer = 0;
    return () => {
      el.classList.add(cls);
      clearTimeout(timer);
      timer = setTimeout(() => el.classList.remove(cls), ms);
    };
  }
  const flashHit = flasher(ui.cross, 'hit', 120);
  const flashHurt = flasher(ui.hurt, 'on', 200);

  function toast(text) {
    ui.toast.textContent = text;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { ui.toast.textContent = ''; }, 2000);
  }

  function feed(text) {
    const row = document.createElement('div');
    row.textContent = text;
    ui.feed.append(row);
    while (ui.feed.childElementCount > 5) ui.feed.firstElementChild.remove();
    setTimeout(() => row.remove(), 6000);
  }

  function showStats() {
    ui.stats.textContent = mode === 'play' && welcomed
      ? `HP ${hp} · Броня ${armor} · ${cur < 0 ? 'без оружия' : `${WEAPONS[cur].name}: ${ammo[cur]}`}`
      : '';
  }

  function showOnline() {
    ui.online.textContent = welcomed ? `Игроков: ${players.size + (mode === 'play' ? 1 : 0)}` : '';
  }

  function showWeapon() {
    for (let i = 0; i < handMeshes.length; i++) handMeshes[i].visible = alive && i === cur;
  }

  const nameOf = (id) => (id === myId ? myName : players.get(id)?.name) ?? `Игрок ${id}`;

  // ---------------------------------------------------------------- remote players
  function nameSprite(name) {
    const canvas = document.createElement('canvas');
    canvas.width = 256;
    canvas.height = 64;
    const g = canvas.getContext('2d');
    g.font = 'bold 36px system-ui, sans-serif';
    g.textAlign = 'center';
    g.textBaseline = 'middle';
    g.lineWidth = 6;
    g.lineJoin = 'round';
    g.strokeStyle = '#000';
    g.fillStyle = '#fff';
    g.strokeText(name, 128, 34, 244);
    g.fillText(name, 128, 34, 244);
    const map = new THREE.CanvasTexture(canvas);
    map.colorSpace = THREE.SRGBColorSpace;
    const sprite = new THREE.Sprite(new THREE.SpriteMaterial({ map, depthWrite: false }));
    sprite.scale.set(1.2, 0.3, 1);
    sprite.position.y = 2.05;
    return sprite;
  }

  function addPlayer(id, name) {
    const group = new THREE.Group();
    const color = new THREE.Color().setHSL(((id * 47) % 360) / 360, 0.55, 0.45);
    const body = new THREE.Mesh(bodyGeo, new THREE.MeshStandardMaterial({ color, roughness: 0.8 }));
    body.position.y = 0.875;
    body.userData.pid = id;
    // visor, gun and name go down together when the player crouches
    const upper = new THREE.Group();
    const visor = new THREE.Mesh(visorGeo, visorMat);
    visor.position.set(0, 1.55, -0.27);       // yaw 0 looks to -z
    const gun = new THREE.Mesh(kindGeo[0], kindMat[0]);
    gun.position.set(0.25, 1.25, -0.35);
    gun.visible = false;
    const tag = nameSprite(name);
    upper.add(visor, gun, tag);
    group.add(body, upper);
    group.visible = false;                    // until the first snapshot or `spawn`
    scene.add(group);
    hitMeshes.push(body);
    players.set(id, {
      id, name, group, body, upper, gun, tag, alive: false, crouched: false, weapon: NO_WEAPON, fresh: true,
      from: new THREE.Vector3(), to: new THREE.Vector3(), yawFrom: 0, yawTo: 0, pitch: 0, t0: 0, walk: audio.walker(false),
    });
  }

  function removePlayer(pl) {
    scene.remove(pl.group);
    pl.body.material.dispose();
    pl.tag.material.map.dispose();
    pl.tag.material.dispose();
    hitMeshes.splice(hitMeshes.indexOf(pl.body), 1);
    players.delete(pl.id);
  }

  function setPose(pl, isCrouched, isAlive, weapon) {
    pl.alive = isAlive;
    pl.group.visible = isAlive;
    if (pl.crouched !== isCrouched) {
      pl.crouched = isCrouched;
      pl.body.scale.y = isCrouched ? 0.5 : 1;
      pl.body.position.y = isCrouched ? 0.44 : 0.875;
      pl.upper.position.y = isCrouched ? -0.85 : 0;
    }
    if (pl.weapon !== weapon) {
      pl.weapon = weapon;
      pl.gun.visible = weapon < WEAPONS.length;
      if (pl.gun.visible) {
        pl.gun.geometry = kindGeo[weapon];
        pl.gun.material = kindMat[weapon];
      }
    }
  }

  function onSnapshot(view) {
    const count = view.getUint8(1);
    if (view.byteLength < 2 + 13 * count) return;
    const now = clock();
    for (let i = 0, at = 2; i < count; i++, at += 13) {
      const pl = players.get(view.getUint16(at, true));
      if (!pl) continue;                      // the own id
      pl.from.copy(pl.group.position);        // the pose on screen now
      pl.yawFrom = pl.group.rotation.y;
      pl.to.set(view.getInt16(at + 2, true) / 100, view.getInt16(at + 4, true) / 100, view.getInt16(at + 6, true) / 100);
      pl.yawTo = view.getInt16(at + 8, true) / 10000;
      pl.pitch = view.getInt8(at + 10) / 80;
      if (pl.fresh || pl.from.distanceToSquared(pl.to) > 25) {
        pl.from.copy(pl.to);
        pl.yawFrom = pl.yawTo;
        pl.fresh = false;
      }
      pl.t0 = now;
      const flags = view.getUint8(at + 11);
      setPose(pl, (flags & 1) !== 0, (flags & 2) !== 0, view.getUint8(at + 12));
    }
  }

  function movePlayers(now, dt) {
    for (const pl of players.values()) {
      if (!pl.alive) continue;
      // `now` is the frame time: it can be a little before the time of a snapshot that came in this frame
      const a = THREE.MathUtils.clamp((now - pl.t0) / SNAP_DT, 0, 1);
      const turn = pl.yawTo - pl.yawFrom;
      pl.group.position.lerpVectors(pl.from, pl.to, a);
      pl.group.rotation.y = pl.yawFrom + (turn - TWO_PI * Math.round(turn / TWO_PI)) * a;
      pl.gun.rotation.x = pl.pitch;
      pl.walk(pl.group.position, dt, pl.crouched);
    }
  }

  // ---------------------------------------------------------------- items
  function addItem(it) {
    const mesh = new THREE.Mesh(kindGeo[it.k], kindMat[it.k]);
    mesh.position.set(it.p[0], it.p[1] + 0.9, it.p[2]);
    if (it.k !== ARMOR_KIND) mesh.scale.setScalar(2);      // a weapon of real size is hard to find in a room
    scene.add(mesh);
    items.set(it.id, { id: it.id, k: it.k, p: it.p, mesh, asked: 0 });
  }

  function removeItem(id) {
    const it = items.get(id);
    if (!it) return;
    scene.remove(it.mesh);
    items.delete(id);
  }

  // same rule as the server
  const useful = (k) => (k === ARMOR_KIND ? armor < 100 : ammo[k] < rules[k].max);

  function pickNear(now) {
    const f = ctx.feet();
    for (const it of items.values()) {
      const dx = f.x - it.p[0], dz = f.z - it.p[2];
      if (dx * dx + dz * dz >= 0.64 || Math.abs(f.y - it.p[1]) >= 1.2 || now - it.asked <= 0.5 || !useful(it.k)) continue;
      it.asked = now;
      net.send({ t: 'pick', id: it.id });
    }
  }

  // ---------------------------------------------------------------- shots
  // Distance to the first triangle of the collision model on `_ray`, not more than `max`. Both sides of a triangle
  // count: the window glass has one side only, and Octree.rayIntersect() ignores the back side.
  // `surface` gets the surface class of that triangle (audio.js), or null if nothing is in reach.
  let surface = null;
  function wallDistance(max) {
    _tris.length = 0;
    octree.getRayTriangles(_ray, _tris);
    let best = max * max;
    surface = null;
    for (const t of _tris) {
      if (!_ray.intersectTriangle(t.a, t.b, t.c, false, _hit)) continue;
      const d = _hit.distanceToSquared(_ray.origin);
      if (d < best) {
        best = d;
        surface = t.surface;
      }
    }
    return Math.sqrt(best);
  }

  // Distance to the first wall, window glass or door leaf on the ray, not more than `range`. Sets `surface`.
  function reach(o, d, range) {
    _ray.origin.copy(o);
    _ray.direction.copy(d);
    rc.set(o, d);
    rc.far = wallDistance(range);
    const door = rc.intersectObjects(ctx.doorMeshes, false)[0];
    if (!door) return rc.far;
    surface = surfaceOf(door.object.material.name);
    return door.distance;
  }

  // The sounds of a shot of another player from `o` to `p`. The server does not tell what the bullet hit: the model
  // of the house and the places of the players do.
  function hearShot(w, o, p) {
    audio.shot(w, o);
    audio.whiz(o, p);
    if (p.distanceToSquared(camera.position) > 3600) return;
    const len = _d.subVectors(p, o).length();
    if (len < 0.01) return;
    const back = Math.min(len, 0.5);
    reach(_o.copy(p).addScaledVector(_d.divideScalar(len), -back), _d, back + 0.2);
    if (surface) audio.impact(surface, p);
    else {
      for (const pl of players.values()) {
        const f = pl.group.position;
        if (pl.alive && Math.hypot(p.x - f.x, p.z - f.z) < 0.5 && p.y > f.y - 0.1 && p.y < f.y + 1.9) {
          audio.impact('flesh', p);
          break;
        }
      }
    }
  }

  // First living remote player on the ray of `rc`.
  function firstLiving() {
    for (const pl of players.values()) if (pl.alive) pl.group.updateMatrixWorld();
    for (const h of rc.intersectObjects(hitMeshes, false)) if (players.get(h.object.userData.pid).alive) return h;
    return null;
  }

  function tracer(a, b, now) {
    let line = tracers.find((t) => !t.visible);
    if (!line) {
      line = new THREE.Line(new THREE.BufferGeometry().setAttribute('position', new THREE.BufferAttribute(new Float32Array(6), 3)), tracerMat);
      line.frustumCulled = false;
      scene.add(line);
      tracers.push(line);
    }
    const pos = line.geometry.attributes.position;
    pos.setXYZ(0, a.x, a.y, a.z);
    pos.setXYZ(1, b.x, b.y, b.z);
    pos.needsUpdate = true;
    line.userData.until = now + 0.08;
    line.visible = true;
  }

  function tryFire(now) {
    if (mode !== 'play' || !alive || !active || cur < 0 || ammo[cur] <= 0) return;
    const rule = rules[cur];
    if (now - lastFire < rule.cd) return;
    lastFire = now;
    ammo[cur]--;
    kick = 0.05;
    const spread = WEAPONS[cur].spread;
    _o.copy(camera.position);
    camera.getWorldDirection(_d);             // also updates the camera matrix for the muzzle below
    if (spread) {
      _d.x += (Math.random() * 2 - 1) * spread;
      _d.y += (Math.random() * 2 - 1) * spread;
      _d.z += (Math.random() * 2 - 1) * spread;
      _d.normalize();
    }
    audio.shot(cur);
    if (cur === BAZOOKA) net.send({ t: 'fire', w: cur, o: point(_o), d: unit(_d) });
    else {
      let dist = reach(_o, _d, rule.range);
      rc.far = dist;
      const h = firstLiving();
      if (h) dist = h.distance;
      _p.copy(_o).addScaledVector(_d, dist);
      net.send({ t: 'fire', w: cur, o: point(_o), d: unit(_d), hit: h ? h.object.userData.pid : null, p: point(_p) });
      tracer(camera.localToWorld(_a.set(0.22, -0.18, -0.8)), _p, now);
      if (h) audio.impact('flesh', _p);
      else if (surface) audio.impact(surface, _p);
    }
    showStats();
  }

  // ---------------------------------------------------------------- rockets
  function addRocket(ev, now) {
    const o = new THREE.Vector3().fromArray(ev.o);
    const d = new THREE.Vector3().fromArray(ev.d).normalize();
    const mesh = new THREE.Mesh(rocketGeo, rocketMat);
    mesh.quaternion.setFromUnitVectors(UP, d);
    mesh.position.copy(o);
    scene.add(mesh);
    if (ev.id !== myId) audio.shot(BAZOOKA, o);      // the own launch sounded in tryFire()
    rockets.set(ev.rid, { owner: ev.id, o, d, t0: now, s: 0, reach: reach(o, d, rocketRule.speed * rocketRule.life), mesh, sound: audio.loop('rocket_fly_loop', o) });
  }

  function removeRocket(rid) {
    const r = rockets.get(rid);
    if (!r) return;
    scene.remove(r.mesh);
    r.sound?.stop();
    rockets.delete(rid);
  }

  // Line of sight from the blast to the chest of a player.
  function exposed(from, p, feet, isCrouched) {
    _c.copy(feet);
    _c.y += isCrouched ? 0.45 : 0.9;
    if (_c.distanceTo(p) >= rocketRule.radius) return false;
    const dist = _c.distanceTo(from);
    if (dist < 0.3) return true;
    _ray.origin.copy(from);
    _ray.direction.subVectors(_c, from).divideScalar(dist);
    return wallDistance(dist) >= dist - 0.3;
  }

  // Only the owner of a rocket decides where it explodes and who is in sight of the blast.
  function explode(rid, r, at) {
    _p.copy(r.o).addScaledVector(r.d, at);
    _a.copy(_p).addScaledVector(r.d, -0.1);   // a step back out of the wall
    const v = [];
    for (const pl of players.values()) if (pl.alive && exposed(_a, _p, pl.group.position, pl.crouched)) v.push(pl.id);
    if (alive && exposed(_a, _p, ctx.feet(), ctx.view().crouched)) v.push(myId);
    net.send({ t: 'boom', id: rid, p: point(_p), v });
    removeRocket(rid);
  }

  function moveRockets(now) {
    for (const [rid, r] of rockets) {
      const s = (now - r.t0) * rocketRule.speed;
      if (r.owner === myId) {
        let at = -1;
        const end = Math.min(s, r.reach);
        if (end > r.s) {
          rc.set(_o.copy(r.o).addScaledVector(r.d, r.s), r.d);
          rc.far = end - r.s;
          const h = firstLiving();
          if (h) at = r.s + h.distance;
        }
        if (at < 0 && s >= r.reach) at = r.reach - 0.05;
        if (at >= 0) { explode(rid, r, at); continue; }
      } else if (s > r.reach + 2 || now - r.t0 > rocketRule.life) { removeRocket(rid); continue; }
      r.s = s;
      r.mesh.position.copy(r.o).addScaledVector(r.d, s);
      r.sound?.move(r.mesh.position);
    }
  }

  function addBlast(p, now) {
    const mesh = new THREE.Mesh(blastGeo, new THREE.MeshBasicMaterial({ color: 0xff8a2a, transparent: true, opacity: 0.7, depthWrite: false }));
    mesh.position.fromArray(p);
    mesh.scale.setScalar(0.2);
    scene.add(mesh);
    blasts.push({ mesh, t0: now });
  }

  function moveEffects(now) {
    for (const line of tracers) if (line.visible && now > line.userData.until) line.visible = false;
    for (let i = blasts.length - 1; i >= 0; i--) {
      const b = blasts[i];
      const k = (now - b.t0) / 0.35;
      if (k >= 1) {
        scene.remove(b.mesh);
        b.mesh.material.dispose();
        blasts.splice(i, 1);
      } else {
        b.mesh.scale.setScalar(Math.max(0.2, k * rocketRule.radius));
        b.mesh.material.opacity = 0.7 * (1 - k);
      }
    }
  }

  // ---------------------------------------------------------------- session
  function clearWorld() {
    for (const pl of [...players.values()]) removePlayer(pl);
    for (const id of [...items.keys()]) removeItem(id);
    for (const rid of [...rockets.keys()]) removeRocket(rid);
    welcomed = false;
    alive = false;
    firing = false;
    hp = 0;
    armor = 0;
    ammo.fill(-1);
    cur = -1;
    deadUntil = 0;
    showWeapon();
    showStats();
    showOnline();
  }

  function onClose() {
    clearWorld();
    if (mode === 'play') {
      mode = 'menu';
      ctx.onMode('menu', 'Нет связи с сервером.');
    } else if (mode === 'spec') retryTimer = setTimeout(() => { if (mode === 'spec') net.connect(); }, 3000);
  }

  function onEvent(ev) {
    switch (ev.t) {
      case 'welcome':
        clearWorld();
        myId = ev.id;
        rules = ev.weapons;
        rocketRule = ev.rocket;
        welcomed = true;
        for (const p of ev.players) {
          if (p.id === myId) myName = p.name;
          else addPlayer(p.id, p.name);
        }
        for (const it of ev.items) addItem(it);
        for (const d of ctx.doors) d.target = 0;
        for (const [i, a] of ev.doors) if (ctx.doors[i]) ctx.doors[i].target = a;
        showStats();
        showOnline();
        break;
      case 'full': {
        const text = mode === 'spec' ? 'Сервер заполнен: мест для наблюдателей нет.' : 'Сервер заполнен: 100 игроков. Доступен режим наблюдателя.';
        net.close();
        clearWorld();
        mode = 'menu';
        ctx.onMode('menu', text);
        break;
      }
      case 'joined':
        addPlayer(ev.id, ev.name);
        showOnline();
        break;
      case 'left': {
        const pl = players.get(ev.id);
        if (pl) removePlayer(pl);
        showOnline();
        break;
      }
      case 'spawn': {
        if (ev.id === myId) {
          ctx.place(ev.p[0], ev.p[1], ev.p[2], ev.yaw);
          alive = true;
          deadUntil = 0;
          lastSend = 0;
          break;
        }
        const pl = players.get(ev.id);
        if (!pl) break;
        pl.to.fromArray(ev.p);
        pl.from.copy(pl.to);
        pl.group.position.copy(pl.to);
        pl.yawFrom = pl.yawTo = pl.group.rotation.y = ev.yaw;
        pl.t0 = clock();
        pl.fresh = false;
        setPose(pl, false, true, NO_WEAPON);
        break;
      }
      case 'inv':
        hp = ev.hp;
        armor = ev.armor;
        for (let i = 0; i < ammo.length; i++) {
          if (ammo[i] < 0 && ev.ammo[i] >= 0) cur = i;       // a new weapon goes into the hand
          ammo[i] = ev.ammo[i];
        }
        if (cur >= 0 && ammo[cur] < 0) cur = -1;
        showWeapon();
        showStats();
        break;
      case 'shot':
        tracer(_a.fromArray(ev.o), _p.fromArray(ev.p), clock());
        hearShot(ev.w, _a, _p);
        break;
      case 'rocket':
        addRocket(ev, clock());
        break;
      case 'boom':
        removeRocket(ev.rid);
        addBlast(ev.p, clock());
        audio.play('explosion', _p.fromArray(ev.p));
        break;
      case 'hurt':
        flashHurt();
        audio.impact(armor > 0 ? 'armor' : 'flesh', null);     // `armor` is the value before this hit
        audio.play('hurt');
        break;
      case 'hitok':
        flashHit();
        audio.play('ui_hit');
        break;
      case 'kill': {
        const victim = nameOf(ev.id);
        feed(ev.by === ev.id ? `${victim} подорвался` : `${nameOf(ev.by)} → ${victim} (${WEAPONS[ev.w].name})`);
        if (ev.by === myId && ev.id !== myId) audio.play('ui_kill');
        if (ev.id === myId) {
          audio.play('death');
          audio.play('body_fall', null, 1, 0.5);
          alive = false;
          firing = false;
          hp = 0;
          armor = 0;
          ammo.fill(-1);
          cur = -1;
          killer = ev.by;
          deadUntil = clock() + RESPAWN;
          showWeapon();
          showStats();
        } else {
          const pl = players.get(ev.id);
          if (pl) {
            setPose(pl, pl.crouched, false, NO_WEAPON);
            _p.copy(pl.group.position).y += 1;
            audio.play('death', _p);
            audio.play('body_fall', pl.group.position, 1, 0.5);
          }
        }
        break;
      }
      case 'item':
        addItem(ev);
        break;
      case 'gone': {
        const it = items.get(ev.id);
        if (it && ev.by === myId) toast(`Подобрано: ${KINDS[it.k].name}`);
        if (it) audio.play(it.k < WEAPONS.length ? 'weapon_pickup' : 'armor_pickup', ev.by === myId ? null : _p.fromArray(it.p));
        removeItem(ev.id);
        break;
      }
      case 'door':
        if (ctx.doors[ev.i]) ctx.doors[ev.i].target = ev.a;
        break;
    }
  }

  const net = createNet({
    onOpen: () => net.send({ t: 'join', name: myName, spec: mode === 'spec' }),
    onClose,
    onEvent,
    onSnapshot,
  });

  function start(newMode, name) {
    clearTimeout(retryTimer);
    clearWorld();
    mode = newMode;
    myName = name;
    ctx.onMode(newMode);
    net.connect();
  }

  function selectWeapon(i) {
    if (!alive || !(ammo[i] >= 0)) return;      // also an index that is not a weapon
    if (cur !== i) audio.play('weapon_switch');
    cur = i;
    showWeapon();
    showStats();
  }

  return {
    get mode() { return mode; },
    get alive() { return alive; },
    join: (name) => start('play', name),
    spectate: () => start('spec', ''),
    fire(down) {
      firing = down;
      if (!down) return;
      if (mode === 'play' && alive && active && cur >= 0 && ammo[cur] === 0) audio.play('dry_fire');
      tryFire(clock());
    },
    selectWeapon,
    cycleWeapon(dir) {
      const now = clock();
      if (!dir || now - lastWheel < 0.15) return;       // a trackpad sends a burst of wheel events
      lastWheel = now;
      for (let n = 1, i = cur; n <= ammo.length; n++) {
        i = (i + dir + ammo.length) % ammo.length;
        if (ammo[i] >= 0) { selectWeapon(i); return; }
      }
    },
    onDoor(i, a) {
      if (mode === 'play') net.send({ t: 'door', i, a });
    },
    update(dt, now, isActive) {
      active = isActive;
      if (!active) firing = false;
      movePlayers(now, dt);
      spin += 1.5 * dt;
      for (const it of items.values()) it.mesh.rotation.y = spin;
      moveRockets(now);
      moveEffects(now);
      kick = Math.max(0, kick - 0.4 * dt);
      hand.position.z = -0.45 + kick;
      if (mode === 'play' && alive) {
        pickNear(now);
        if (firing && cur >= 0 && rules[cur].auto) tryFire(now);
        if (now - lastSend >= SEND_DT) {
          lastSend = now;
          const f = ctx.feet(), v = ctx.view();
          net.sendState(f.x, f.y, f.z, v.yaw, v.pitch, v.crouched ? 1 : 0, cur < 0 ? NO_WEAPON : cur);
        }
      }
      let text = '';
      if (mode === 'play' && !alive) {
        if (!welcomed) text = 'Подключение…';
        else if (deadUntil) text = `${killer === myId ? 'Вы подорвались.' : `Вас убил ${nameOf(killer)}.`} Возрождение через ${Math.max(1, Math.ceil(deadUntil - now))} с`;
      }
      if (text !== deadText) ui.dead.textContent = deadText = text;
    },
    /** Dots on a floor plan; the 2D context is already in plan metres times `scale`. */
    drawOnPlan(g, levelZ, scale) {
      for (const it of items.values()) {
        if (Math.abs(it.p[1] - levelZ) >= 0.1) continue;
        g.fillStyle = it.k === ARMOR_KIND ? '#2c6fbb' : '#c0392b';
        g.beginPath();
        g.arc(it.p[0] * scale, it.p[2] * scale, 3, 0, TWO_PI);
        g.fill();
      }
      if (mode !== 'spec') return;
      g.fillStyle = '#111';
      for (const pl of players.values()) {
        const dy = pl.group.position.y - levelZ;
        if (!pl.alive || dy < -0.6 || dy >= 2.2) continue;
        g.beginPath();
        g.arc(pl.group.position.x * scale, pl.group.position.z * scale, 3, 0, TWO_PI);
        g.fill();
      }
    },
    state: () => ({
      mode, alive, connected: net.connected, id: myId, hp, armor, ammo: [...ammo], cur,
      players: [...players.values()].map((pl) => ({ id: pl.id, name: pl.name, alive: pl.alive, x: pl.group.position.x, y: pl.group.position.y, z: pl.group.position.z })),
      items: [...items.values()].map((it) => ({ id: it.id, k: it.k, p: it.p })),
    }),
  };
}
