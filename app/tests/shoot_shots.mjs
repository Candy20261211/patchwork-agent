// Patchwork submission screenshots (dev box + live Sprite both work).
// usage:
//   BASE=https://xxxx.sprites.app OUT=/abs/dir node tests/shoot_shots.mjs            # read-only, current state
//   BASE=http://127.0.0.1:8080 OUT=/abs/dir DEMO=1 node tests/shoot_shots.mjs        # runs reset -> demo-a -> demo-b first
// DEMO=1 WIPES the lessons on that instance; never point it at a Sprite you want to keep showing.
import { createRequire } from 'node:module';
import fs from 'node:fs';
import path from 'node:path';

const require = createRequire(import.meta.url);
const pwPath = process.env.PW_PATH || '/root/.npm/_npx/e41f203b7505f1fb/node_modules/playwright';
const { chromium } = require(pwPath);

const BASE = (process.env.BASE || 'http://127.0.0.1:8080').replace(/\/+$/, '');
const OUT = process.env.OUT || '';
const DEMO = process.env.DEMO === '1';
if (!OUT) { console.error('OUT=/abs/dir is required'); process.exit(2); }
fs.mkdirSync(OUT, { recursive: true });

const installs = [
  process.env.PW_CHROME,
  '/root/.hermes/home/.cache/ms-playwright/chromium-1255/chrome-linux64/chrome',
].filter(Boolean);
const exe = installs.find(p => fs.existsSync(p));

async function post(p, body) {
  const r = await fetch(BASE + p, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body || {}),
  });
  return { status: r.status, json: await r.json().catch(() => ({})) };
}

let pass = 0, fail = 0;
function check(name, cond, extra = '') {
  console.log((cond ? 'PASS ' : 'FAIL ') + name + (extra ? ' | ' + extra : ''));
  cond ? pass++ : fail++;
}

function pngSize(p) {
  const b = fs.readFileSync(p);
  if (b.length < 24 || b.toString('latin1', 1, 4) !== 'PNG') return null;
  return { w: b.readUInt32BE(16), h: b.readUInt32BE(20), bytes: b.length };
}

const browser = await chromium.launch(exe ? { executablePath: exe } : {});
const page = await browser.newPage({ viewport: { width: 1280, height: 1000 } });
const errs = [];
page.on('console', m => { if (m.type() === 'error') errs.push('console: ' + m.text()); });
page.on('pageerror', e => errs.push('pageerror: ' + String(e)));

async function shot(name, url) {
  await page.goto(BASE + url, { waitUntil: 'networkidle' });
  const textLen = (await page.evaluate(() => document.body.innerText.trim().length));
  const file = path.join(OUT, name);
  await page.screenshot({ path: file, fullPage: true });
  const sz = pngSize(file);
  check(`shot ${name}`, !!sz && sz.bytes > 15000 && textLen > 100,
    sz ? `${sz.w}x${sz.h} ${sz.bytes}B text=${textLen}` : 'not a png');
  return sz;
}

if (DEMO) {
  const r0 = await post('/api/reset');
  check('reset', r0.status === 200);
  await shot('01_sweater_empty.png', '/');
  const a = await post('/api/watch', { id: 'demo-a' });
  check('watch demo-a', a.status === 200 && a.json?.run?.reported === true, `steps=${a.json?.run?.steps}`);
  await shot('02_sweater_one_patch.png', '/');
  const b = await post('/api/watch', { id: 'demo-b' });
  check('watch demo-b', b.status === 200 && b.json?.run?.reported === false, `steps=${b.json?.run?.steps}`);
  await shot('03_sweater_two_patches.png', '/');
  await shot('04_lessons.png', '/lessons');
  await shot('05_runs.png', '/runs');
} else {
  await shot('01_sweater.png', '/');
  await shot('02_lessons.png', '/lessons');
  await shot('03_runs.png', '/runs');
}

if (errs.length) check('no page errors', false, errs.slice(0, 3).join(' ; '));
else check('no page errors', true);

await browser.close();
console.log(`\n== ${pass}/${pass + fail} pass -> ${OUT}`);
process.exit(fail ? 1 : 0);
