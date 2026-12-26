// Patchwork real-browser check (pre-deploy, runs on the dev box only).
// usage: BASE=http://127.0.0.1:8080 node tests/test_ui_browser.mjs
// needs: node + playwright (PW_PATH points at node_modules dir, or default npx cache)
import { createRequire } from 'node:module';
const require = createRequire(import.meta.url);
const pwPath = process.env.PW_PATH || '/root/.npm/_npx/e41f203b7505f1fb/node_modules/playwright';
const { chromium } = require(pwPath);

const BASE = process.env.BASE || 'http://127.0.0.1:8080';
const shots = process.env.SHOTS || '';

let pass = 0, fail = 0;
function check(name, cond, extra = '') {
  if (cond) { pass++; console.log('PASS', name); }
  else { fail++; console.log('FAIL', name, extra); }
}
async function state() {
  const r = await fetch(BASE + '/api/state');
  return r.json();
}

import fs from 'node:fs';
const installs = [
  process.env.PW_CHROME,
  '/root/.hermes/home/.cache/ms-playwright/chromium-1255/chrome-linux64/chrome',
].filter(Boolean);
const exe = installs.find(p => fs.existsSync(p));
const browser = await chromium.launch(exe ? { executablePath: exe } : {});
const page = await browser.newPage({ viewport: { width: 1100, height: 1400 } });
const errs = [];
page.on('console', m => { if (m.type() === 'error') errs.push('console: ' + m.text()); });
page.on('pageerror', e => errs.push('pageerror: ' + String(e)));
page.on('requestfailed', r => { if (!r.url().startsWith('data:')) errs.push('reqfail: ' + r.url()); });

// 0) clean slate
await fetch(BASE + '/api/reset', { method: 'POST' });
let s = await state();
check('reset clears the disk', s.lessons === 0 && s.patches === 0 && s.runs === 0, JSON.stringify(s));

// 1) empty sweater renders a sweater, zero patches
await page.goto(BASE + '/sweater', { waitUntil: 'load' });
check('sweater svg present', await page.locator('svg[aria-label*="sweater"]').count() === 1);
check('empty sweater has 0 patches', await page.locator('g.patch').count() === 0);
check('empty sweater caption says 0 lessons', (await page.locator('svg text').last().textContent()).includes('0 patches'));

// 2) run demo-a by clicking the button on the page
await Promise.all([page.waitForEvent('load'), page.click('button:has-text("run watch demo-a")')]);
s = await state();
check('demo-a run: 1 lesson / 1 patch / 1 run', s.lessons === 1 && s.patches === 1 && s.runs === 1, JSON.stringify(s));
const r1 = s.last_runs[s.last_runs.length - 1] || {};
check('demo-a explored in 5 steps and reported', r1.mode === 'explore' && r1.steps === 5 && r1.reported === true, JSON.stringify(r1));
check('first patch sewn on', await page.locator('g.patch').count() === 1);

// 3) run demo-b: recall in 2 steps, self-audit refuses the sold-out $38
await Promise.all([page.waitForEvent('load'), page.click('button:has-text("run watch demo-b")')]);
s = await state();
check('demo-b run: 2 lessons / 2 patches', s.lessons === 2 && s.patches === 2, JSON.stringify(s));
const r2 = s.last_runs[s.last_runs.length - 1] || {};
check('demo-b recalled in 2 steps', r2.mode === 'recall' && r2.steps === 2, JSON.stringify(r2));
check('demo-b audit refused the sold-out price', r2.reported === false && String(r2.audit).includes('sold out'), JSON.stringify(r2));
check('two patches on the sweater', await page.locator('g.patch').count() === 2);
check('patch count equals lessons count', (await page.locator('g.patch').count()) === s.lessons);

// 4) lessons page: 2 entries, delete one -> patch drops off
await page.goto(BASE + '/lessons', { waitUntil: 'load' });
check('lessons page lists 2 entries', await page.locator('details').count() === 2);
await page.locator('details summary').first().click();
await Promise.all([
  page.waitForNavigation({ waitUntil: 'load' }),
  page.locator('details form button').first().click(),
]);
s = await state();
check('delete dropped one lesson and one patch', s.lessons === 1 && s.patches === 1, JSON.stringify(s));
await page.goto(BASE + '/sweater', { waitUntil: 'load' });
check('sweater now shows 1 patch', await page.locator('g.patch').count() === 1);

// 5) runs page: table rows, via column visible
await page.goto(BASE + '/runs', { waitUntil: 'load' });
const head = await page.locator('table tr').first().textContent();
check('runs table has a fetched column', head.includes('fetched'), head);
check('runs page row count matches disk', (await page.locator('table tr').count()) - 1 === s.runs, String(s.runs));

// 6) narrow phone viewport: no horizontal overflow, no broken layout
await page.setViewportSize({ width: 390, height: 844 });
for (const p of ['/sweater', '/lessons', '/runs']) {
  await page.goto(BASE + p, { waitUntil: 'load' });
  const over = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  check(`390px no horizontal overflow ${p}`, over <= 1, 'overflow=' + over);
}

// 7) nav links all answer 200 from every page
await page.setViewportSize({ width: 1100, height: 1400 });
await page.goto(BASE + '/sweater', { waitUntil: 'load' });
const hrefs = await page.locator('nav a').evaluateAll(as => as.map(a => a.getAttribute('href')));
check('nav exposes sweater/lessons/runs/demo', hrefs.length === 4, JSON.stringify(hrefs));
for (const h of hrefs) {
  const r = await fetch(BASE + h);
  check(`nav ${h} -> 200`, r.status === 200, String(r.status));
}

// 8) screenshots (optional)
if (shots) {
  for (const p of ['/sweater', '/lessons', '/runs']) {
    await page.goto(BASE + p, { waitUntil: 'load' });
    await page.screenshot({ path: `${shots}/hm_ui_${p.slice(1)}.png`, fullPage: true });
  }
}

check('zero console / page errors', errs.length === 0, errs.slice(0, 4).join(' | '));
await browser.close();
console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
