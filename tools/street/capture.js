// The reference photos of one block from Google Street View, one by one, through a tab of the `browser` namespace of
// omp's eval (JavaScript). The photos are a reference only: they stay in <workspace>/.street/photos, outside git.
//
//   const sv = await browser.open({ name: 'sv', app: 'chromium', viewport: { width: 1365, height: 768 },
//                                   url: 'about:blank' });
//   const { capture } = await import('/…/kalkune-16-detail/tools/street/capture.js');
//   await capture(sv, 'z1-h01');                    // reads .street/plan/z1-h01.json of route.py --views
//
// Only the planned views, at least PAUSE between two page loads. A captcha, a "sorry" page or a row of failures
// (then a known panorama does not open either) stops the run (an exception): do not work around it, the block is then built without photos. A second call goes on where
// the first one stopped.
import { copyFileSync, existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';

const STREET = resolve(dirname(new URL(import.meta.url).pathname), '../../../.street');
const PAUSE = 3200, LOAD = 20000, FAR = 45, SAME = 9, FAILS = 5;
const WANT = '2011-09';                               // the season of the game; else the oldest pictures
const MONTHS = 'January February March April May June July August September October November December'.split(' ');

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const rad = Math.PI / 180;
const iso = (label) => { const [m, y] = label.split(' '); return `${y}-${String(MONTHS.findIndex((n) => n.startsWith(m)) + 1).padStart(2, '0')}`; };

/** Metres east and north from a to b ([lat, lon]). */
const delta = (a, b) => [(b[1] - a[1]) * 111320 * Math.cos(a[0] * rad), (b[0] - a[0]) * 111320];
const metres = (a, b) => Math.hypot(...delta(a, b));
const bearing = (a, b) => { const [e, n] = delta(a, b); return (Math.atan2(e, n) / rad + 360) % 360; };

function parse(url) {
  const at = /@(-?[\d.]+),(-?[\d.]+)/.exec(url), id = /!1s([^!]+)!2e(\d+)/.exec(url);
  // 2e0 = the car of Google; other kinds are photo spheres of visitors
  return at && id && id[2] === '0' ? { pos: [+at[1], +at[2]], pano: id[1] } : null;
}

async function guard(tab) {
  const url = await tab.url();
  if (/\/sorry\/|consent\.google/.test(url)) {
    if (url.includes('consent')) {
      await tab.click('button[aria-label="Reject all"]');
      await sleep(PAUSE);
      return;
    }
    throw new Error(`Google stopped the capture: ${url.slice(0, 80)}`);
  }
  if (await tab.evaluate(() => !!document.querySelector('iframe[src*="recaptcha"], #captcha-form') || /unusual traffic/i.test(document.body?.innerText ?? ''))) {
    throw new Error('Google shows a captcha: stop, do not work around it');
  }
}

async function until(tab, test, ms) {
  for (const end = Date.now() + ms; Date.now() < end; await sleep(300)) {
    const v = await test();
    if (v) return v;
  }
  return null;
}

async function load(tab, query) {
  await sleep(PAUSE);
  await tab.goto(`https://www.google.com/maps/@?api=1&map_action=pano&${query}&hl=en`, { waitUntil: 'domcontentloaded', timeout: 60000 });
  await guard(tab);
  return until(tab, async () => parse(await tab.url()), LOAD);
}

const shown = (tab) => tab.evaluate(() => /Image capture: (\w+ \d{4})/.exec(document.body.innerText)?.[1] ?? null);

/** The panorama of the wanted date near a point: {pano, pos, date}, or null. */
async function find(tab, at) {
  let p = await load(tab, `viewpoint=${at.join(',')}&pitch=5&fov=75`);
  if (!p) return null;
  let date = await until(tab, () => shown(tab), 8000);
  if (!date) return null;
  if (await until(tab, () => tab.evaluate(() => document.body.innerText.includes('See more dates')), 3000)) {
    await tab.click('text/See more dates');
    const labels = await until(tab, async () => {
      const l = await tab.evaluate(() => [...document.querySelectorAll('button[aria-label]')].map((b) => b.getAttribute('aria-label')).filter((s) => /^[A-Z][a-z]+ \d{4}$/.test(s)));
      return l.length ? l : null;
    }, 8000);
    const best = labels && (labels.find((l) => iso(l) === WANT) ?? [...labels].sort((a, b) => iso(a).localeCompare(iso(b)))[0]);
    if (best && iso(best) !== iso(date)) {
      await sleep(PAUSE);
      await tab.click(`button[aria-label="${best}"]`);
      const next = await until(tab, async () => { const q = parse(await tab.url()); return q && q.pano !== p.pano ? q : null; }, LOAD);
      if (next) { p = next; date = best; }
    }
  }
  return { ...p, date: iso(date) };
}

export async function capture(tab, block, { limit = Infinity, log = console.log } = {}) {
  const photos = join(STREET, 'photos'), file = join(photos, 'index.json');
  mkdirSync(photos, { recursive: true });
  const index = existsSync(file) ? JSON.parse(readFileSync(file, 'utf8')) : { panos: [], views: {} };
  const save = () => writeFileSync(file, JSON.stringify(index, null, 1));
  const plan = JSON.parse(readFileSync(join(STREET, 'plan', `${block}.json`), 'utf8'));
  let fails = 0, done = 0;
  for (const v of plan) {
    if (index.views[v.name] || done >= limit) continue;
    done++;
    let p = index.panos.filter((q) => metres(q.pos, v.at) < SAME).sort((a, b) => metres(a.pos, v.at) - metres(b.pos, v.at))[0];
    if (!p) {
      p = await find(tab, v.at);
      if (!p) {
        // yards and fields have no pictures at all: a panorama that opened before tells whether the access is closed
        if (++fails >= FAILS) {
          await sleep(PAUSE);
          if (!index.panos.length || !await load(tab, `pano=${index.panos[0].pano}&heading=0&pitch=5&fov=75`)) throw new Error(`${FAILS} views without a panorama one after the other: is the access closed?`);
          fails = 0;
        }
        index.views[v.name] = { visible: false, why: 'no panorama' };
        save();
        continue;
      }
      index.panos.push(p);
    }
    fails = 0;
    const dist = metres(p.pos, v.look ?? v.at);
    if (dist > FAR) {
      index.views[v.name] = { visible: false, why: `panorama ${Math.round(dist)} m away`, pano: p.pano };
      save();
      continue;
    }
    // a house fills the photo: its length and 3 m on each side
    // (`fov` of the map program is the vertical angle in a wide window)
    const fov = v.fov ?? Math.round(Math.min(75, Math.max(20, 2 * Math.atan((v.wide / 2 + 3) / Math.max(dist, 4) * 768 / 1365) / rad)));
    const heading = v.look ? bearing(p.pos, v.look) : v.dir;
    if (!await load(tab, `pano=${p.pano}&heading=${heading.toFixed(1)}&pitch=${v.pitch}&fov=${fov}`)) throw new Error(`panorama ${p.pano} does not open`);
    await sleep(4500);                                // the tiles get sharp
    const photo = () => tab.screenshot({ silent: true, format: 'webp', quality: 82 });
    const shot = await photo().catch(photo);          // a busy machine: the first one can time out
    const name = `${v.name}_${p.date}.webp`;
    copyFileSync(shot.path ?? shot, join(photos, name));
    index.views[v.name] = { visible: true, file: name, date: p.date, pano: p.pano, pos: p.pos, dist: +dist.toFixed(1), heading: +heading.toFixed(1), fov, pitch: v.pitch };
    save();
    log(`${name}  ${dist.toFixed(0)} m`);
  }
  const all = plan.map((v) => index.views[v.name]).filter(Boolean);
  log(`${block}: ${all.filter((v) => v.visible).length} photos, ${all.filter((v) => !v.visible).length} views without a photo, ${plan.length - all.length} to do`);
}
