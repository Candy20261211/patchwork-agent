// Patchwork demo recorder (dev box, pre-submit). Drives a real Chromium through
// the 60-second story and writes a 1280x720 mp4 with English captions burned in.
//
// usage: BASE=http://127.0.0.1:8080 OUT=/abs/out node tests/record_demo.mjs
// needs: node + playwright (PW_PATH overrides the npx cache path) + ffmpeg/ffprobe
// it calls POST /api/reset first, so run it against a scratch data dir or a
// fresh deployment, never against a sweater you want to keep.
import { createRequire } from 'node:module';
import fs from 'node:fs';
import path from 'node:path';
import { execFileSync, spawnSync } from 'node:child_process';

const require = createRequire(import.meta.url);
const pwPath = process.env.PW_PATH || '/root/.npm/_npx/e41f203b7505f1fb/node_modules/playwright';
const { chromium } = require(pwPath);

const BASE = (process.env.BASE || 'http://127.0.0.1:8080').replace(/\/$/, '');
const OUT = path.resolve(process.env.OUT || 'demo_out');
fs.mkdirSync(OUT, { recursive: true });
const VDIR = fs.mkdtempSync(path.join(OUT, 'raw-'));
// VO=path/to/vo_holds.json (written by tests/voiceover.py) replaces each
// caption's hold with the measured narration length, so the silent video and
// the voice track share one timeline. Every caption's start time is logged to
// OUT/captions_times.json either way.
const VO_HOLDS = process.env.VO ? JSON.parse(fs.readFileSync(process.env.VO, 'utf8')) : null;
const said = [];
let sayIdx = 0;
let t0 = 0;

const CSS = `
#__cap { position: fixed; left: 0; right: 0; bottom: 0; z-index: 99999;
  background: rgba(12,12,14,.93); color: #fff; white-space: pre-line;
  font: 600 21px/1.4 ui-sans-serif, system-ui, -apple-system, sans-serif;
  padding: 14px 30px; text-align: center; box-sizing: border-box;
  border-top: 2px solid #34343a; }
#__cap[data-card="1"] { top: 0; display: flex; align-items: center; justify-content: center;
  font-size: 34px; line-height: 1.45; padding: 60px 100px; background: rgba(12,12,14,.97);
  border-top: 0; }
body { padding-bottom: 130px !important; }
`;

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let pass = 0, fail = 0;
function check(name, cond, extra = '') {
  if (cond) { pass++; console.log('PASS', name); }
  else { fail++; console.log('FAIL', name, extra); }
}

const candidates = [
  process.env.PW_CHROME,
  '/root/.hermes/home/.cache/ms-playwright/chromium-1255/chrome-linux64/chrome',
].filter(Boolean);
const exe = candidates.find((p) => fs.existsSync(p));
const browser = await chromium.launch(exe ? { executablePath: exe } : {});
const ctx = await browser.newContext({
  viewport: { width: 1280, height: 720 },
  recordVideo: { dir: VDIR, size: { width: 1280, height: 720 } },
});
const page = await ctx.newPage();
t0 = Date.now();
const errs = [];
page.on('pageerror', (e) => errs.push(String(e)));
page.on('console', (m) => { if (m.type() === 'error') errs.push('console: ' + m.text()); });

async function style() { await page.addStyleTag({ content: CSS }); }
async function state() { return (await fetch(BASE + '/api/state')).json(); }

async function say(text, hold, { card = false } = {}) {
  const useMs = VO_HOLDS && Number.isFinite(VO_HOLDS[sayIdx]) ? VO_HOLDS[sayIdx] : hold;
  said.push({ idx: sayIdx, startMs: Date.now() - t0, holdMs: useMs, text });
  sayIdx++;
  await page.evaluate(({ text, card }) => {
    let el = document.getElementById('__cap');
    if (!el) { el = document.createElement('div'); el.id = '__cap'; document.body.appendChild(el); }
    el.dataset.card = card ? '1' : '';
    el.textContent = text;
  }, { text, card });
  await sleep(useMs);
}
async function capOff() {
  await page.evaluate(() => { const el = document.getElementById('__cap'); if (el) el.remove(); });
}
async function goto(p) {
  await page.goto(BASE + p, { waitUntil: 'load' });
  await style();
}
async function clickReload(sel) {
  await Promise.all([page.waitForEvent('load'), page.click(sel)]);
  await style();
}
async function scrollTo(y, hold = 1800) {
  await page.evaluate((y) => window.scrollTo({ top: y, behavior: 'smooth' }), y);
  await sleep(hold);
}

// ---- clean slate ---------------------------------------------------------
const r0 = await fetch(BASE + '/api/reset', { method: 'POST' });
check('reset ok', r0.status === 200, String(r0.status));

// ---- 0) title card -------------------------------------------------------
await goto('/sweater');
await say('Patchwork\n\nA web agent that remembers every lesson \u2014 and knits them into a sweater.', 3200, { card: true });
await capOff();

// ---- 1) empty sweater ----------------------------------------------------
await say('Nothing learned yet. Empty sweater, 0 lessons on disk.', 2600);

// ---- 2) shop A: explore in 5 steps --------------------------------------
await clickReload('button:has-text("run watch demo-a")');
let s = await state();
let last = s.last_runs[s.last_runs.length - 1] || {};
check('demo-a: explore 5 steps, reported, 1 lesson = 1 patch',
  s.lessons === 1 && s.patches === 1 && s.runs === 1 &&
  last.mode === 'explore' && last.steps === 5 && last.reported === true, JSON.stringify(last));
await say('Shop A, first visit: it explores \u2014 5 steps to find the price. $29, under $40. It tells you.', 4400);
await scrollTo(320, 2200);
await say('One lesson written to disk = one patch sewn on the sweater.', 2800);
await scrollTo(0, 1100);

// ---- 3) shop B: recall in 2 steps + self-audit refuses $38 --------------
await clickReload('button:has-text("run watch demo-b")');
s = await state();
last = s.last_runs[s.last_runs.length - 1] || {};
check('demo-b: recall 2 steps, reported=false, audit says sold out',
  last.mode === 'recall' && last.steps === 2 && last.reported === false &&
  String(last.audit).includes('sold out'), JSON.stringify(last));
await say('Shop B: recall in 2 steps. $38 is under $40 — but it is in a SOLD OUT block. Refused.', 5600);
await scrollTo(320, 2000);
await say('Two lessons, two patches. The sweater gets uglier the longer it works.', 3000);

// ---- 4) lessons page: raw JSON on disk -----------------------------------
await goto('/lessons');
await say('This page is lessons.jsonl, the file on the agent\'s own disk.', 2200);
await page.locator('details summary').first().click();
await page.locator('details').first().scrollIntoViewIfNeeded();
await say('demo-b\'s lesson: the audit note, and why the $38 was refused.', 4600);

// ---- 5) runs page: 5 steps -> 2 steps ------------------------------------
await goto('/runs');
await say('Same shop twice: 5 steps on the first visit, 2 once it remembers. The refusal is in the audit column.', 5400);

// ---- 6) delete a lesson -> its patch drops off ---------------------------
await goto('/lessons');
const old = page.locator('details').nth(1); // demo-a (older entry)
await old.locator('summary').click();
await say('Delete a lesson and its patch unknits \u2014 the sweater is the memory.', 2400);
await Promise.all([
  page.waitForNavigation({ waitUntil: 'load' }).catch(() => {}),
  old.locator('form button').click(),
]);
await goto('/sweater');
s = await state();
check('delete dropped one lesson and one patch', s.lessons === 1 && s.patches === 1, JSON.stringify(s));
await say('One patch left.', 2200);
await scrollTo(320, 1600);
await say('On a Fly.io Sprite: woken by automation, the web via Firecrawl, the model via OpenRouter.', 4600);

check('zero page errors', errs.length === 0, errs.slice(0, 4).join(' | '));

// ---- caption timeline (used by tests/voiceover.py to lay the narration) ---
const timesPath = path.join(OUT, 'captions_times.json');
fs.writeFileSync(timesPath, JSON.stringify(said, null, 1));
console.log('captions timeline:', timesPath, said.length, 'captions');

// ---- encode --------------------------------------------------------------
const video = page.video();
await ctx.close();
await browser.close();
const webm = await video.path();
const mp4 = path.join(OUT, 'patchwork-demo.mp4');
execFileSync('ffmpeg', ['-y', '-loglevel', 'error', '-i', webm, '-c:v', 'libx264', '-preset', 'medium', '-crf', '20', '-pix_fmt', 'yuv420p', '-movflags', '+faststart', mp4]);
// ffprobe is not guaranteed on the box; `ffmpeg -i` prints the same facts on stderr
const probe = spawnSync('ffmpeg', ['-hide_banner', '-i', mp4], { encoding: 'utf8' });
const ptxt = probe.stderr || '';
const durM = ptxt.match(/Duration:\s*(\d+:\d+:\d+\.\d+)/);
const resM = ptxt.match(/(\d{2,5})x(\d{2,5})/);
const bytes = fs.statSync(mp4).size;
console.log('mp4:', mp4, `${(bytes / 1048576).toFixed(2)} MB`, 'duration', durM ? durM[1] : '?', 'size', resM ? resM[0] : '?');
check('mp4 exists and is at least 1 MB', bytes > 1048576, String(bytes));
check('resolution is 1280x720', !!resM && resM[0] === '1280x720', resM ? resM[0] : '?');
console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
