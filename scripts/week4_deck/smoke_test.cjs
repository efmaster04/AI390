// Week 4 deck smoke test (adapted from scripts/week3_deck/smoke_test.cjs).
// Opens the built single-file deck over file:// in the headless Chrome that HyperFrames installs and:
//   1. steps forwards through every fragment of the main flow (ArrowRight), saving a PNG of the last fragment of every slide;
//   2. checks every scene timeline: no tween may run across a fragment rest (motion stops at the end of each fragment);
//   3. scans the visible text of every step for "null of", "undefined", "NaN", "None";
//   4. opens every question branch from every slide that links one, steps through it, and returns to the main flow;
//   5. steps backwards through the whole main flow and compares each step's visible text with the forward pass,
//      then seeks every scene timeline to its end and back through each fragment rest and compares again
//      (seeking backwards must not show future content or lose earlier content);
//   6. reports page errors and every non-local request.
// Usage: node scripts/week4_deck/smoke_test.cjs docs/week4/index.html <png dir> [--all]
const fs = require('fs'), path = require('path'), os = require('os');
const pc = require(path.join(os.homedir(), '.npm-global/lib/node_modules/hyperframes/node_modules/puppeteer-core'));
const root = path.join(os.homedir(), '.cache/hyperframes/chrome/chrome-headless-shell');
const ver = fs.readdirSync(root)[0];
const exe = path.join(root, ver, fs.readdirSync(path.join(root, ver))[0], 'chrome-headless-shell');
const sleep = ms => new Promise(r => setTimeout(r, ms));
const BAD = /null of|undefined|NaN|\bNone\b/;
const log = m => process.stderr.write(m + '\n');

(async () => {
  const args = process.argv.slice(2);
  const [file, out] = args;
  const all = args.includes('--all');
  fs.mkdirSync(out, { recursive: true });
  const b = await pc.launch({ executablePath: exe, args: ['--allow-file-access-from-files'] });
  const pg = await b.newPage();
  await pg.setViewport({ width: 1920, height: 1080 });
  const errs = [], ext = [];
  pg.on('pageerror', e => errs.push(String(e)));
  pg.on('console', m => { if (m.type() === 'error') errs.push(m.text()); });
  pg.on('request', r => { const u = r.url(); if (!/^(file|data|about|blob):/.test(u)) ext.push(u); });
  await pg.goto('file://' + path.resolve(file), { waitUntil: 'load' });
  await sleep(7000);
  await pg.focus('hyperframes-slideshow').catch(() => {});

  const comp = async () => {
    for (const f of pg.frames()) {
      try { if (await f.evaluate(() => !!document.querySelector('#main[data-composition-id="main"]'))) return f; } catch (e) { /* detached */ }
    }
    return null;
  };
  let cf = await comp();
  if (!cf) { console.log(JSON.stringify({ fatal: 'composition frame not found', errors: errs })); await b.close(); process.exit(1); }

  const pos = () => pg.evaluate(() => {
    const c = document.querySelector('hyperframes-slideshow').controller;
    const p = c.position, s = c.currentSlide;
    return { seq: p.sequenceId, i: p.slideIndex, f: p.fragmentIndex, id: s && s.sceneId, n: s ? s.fragments.length : 0, hs: s && s.hotspots ? s.hotspots.length : 0 };
  });
  // Visible text of one scene: text nodes whose element chain (up to the scene host) is displayed and not transparent.
  const vis = id => cf.evaluate(id => {
    const host = document.querySelector('[data-composition-id="' + id + '"]');
    if (!host) return '';
    const w = document.createTreeWalker(host, NodeFilter.SHOW_TEXT);
    const out = [];
    let n;
    while ((n = w.nextNode())) {
      const t = n.textContent.trim();
      if (!t) continue;
      let el = n.parentElement, op = 1, ok = true;
      if (el.closest('.bk-band')) continue; // the band (folio, label, page number) belongs to the player frame, not to a fragment
      while (el && el !== host) {
        const cs = getComputedStyle(el);
        if (cs.display === 'none' || cs.visibility === 'hidden') { ok = false; break; }
        op *= parseFloat(cs.opacity);
        el = el.parentElement;
      }
      if (ok && op > 0.2) out.push(t);
    }
    return out.join(' ');
  }, id);
  // Wait until the scene timeline stops moving (live playback tweens between fragment rests).
  const settle = async (id, max = 6000) => {
    let last = -1, same = 0;
    for (let t = 0; t < max; t += 150) {
      const now = await cf.evaluate(id => { const tl = window.__timelines && window.__timelines[id]; return tl ? tl.time() : -2; }, id).catch(() => -3);
      if (Math.abs(now - last) < 1e-4) { if (++same >= 3) return now; } else same = 0;
      last = now;
      await sleep(150);
    }
    return last;
  };

  // ---- 2. timeline check: no tween spans a fragment rest
  const motion = await cf.evaluate(() => {
    const bad = [];
    document.querySelectorAll('#main > [data-composition-id]').forEach(host => {
      const id = host.getAttribute('data-composition-id');
      const inner = host.querySelector('[data-fragments]');
      const rests = (inner && inner.getAttribute('data-fragments') || '').split(',').filter(Boolean).map(Number);
      const tl = window.__timelines[id];
      if (!tl) { bad.push(id + ': no timeline'); return; }
      tl.getChildren(true, true, false).forEach(tw => {
        const s = tw.startTime(), e = s + tw.totalDuration();
        rests.forEach(r => { if (s < r - 1e-3 && e > r + 1e-3) bad.push(`${id}: tween ${s.toFixed(2)}–${e.toFixed(2)} crosses rest ${r}`); });
        if (e > parseFloat(host.getAttribute('data-window')) + 1e-3) bad.push(`${id}: tween ends ${e.toFixed(2)} after window`);
      });
    });
    return bad;
  });

  // ---- 1 + 3. forward pass
  const fwd = new Map(), fwdById = new Map(), textHits = [], shots = [];
  let p = await pos(), guard = 0;
  const hotspotSlides = [];
  while (guard++ < 300) {
    await settle(p.id);
    log('fwd ' + p.id + ' ' + p.f);
    const txt = await vis(p.id);
    fwd.set(`${p.i}:${p.f}`, txt);
    if (p.seq === 'main') { if (!fwdById.has(p.id)) fwdById.set(p.id, []); fwdById.get(p.id)[p.f] = txt; }
    const m = txt.match(BAD);
    if (m) textHits.push(`${p.id} f${p.f + 1}: "${m[0]}"`);
    if (p.hs && !hotspotSlides.find(x => x.i === p.i)) hotspotSlides.push({ i: p.i, id: p.id, hs: p.hs });
    if (all || p.f === p.n - 1) {
      const name = `${String(p.i + 1).padStart(2, '0')}-${p.id}${all ? '-f' + (p.f + 1) : ''}.png`;
      await pg.screenshot({ path: path.join(out, name) });
      shots.push(name);
    }
    await pg.keyboard.press('ArrowRight');
    await sleep(250);
    const q = await pos();
    if (q.i === p.i && q.f === p.f && q.seq === p.seq) break;
    p = q;
  }
  const last = p;

  log('forward done ' + fwd.size);
  // ---- 4. branches: from every slide with hotspots
  const branches = [];
  const goTo = async (i) => {
    for (let k = 0; k < 120; k++) {
      const r = await pos();
      if (r.seq === 'main' && r.i === i) {
        // land on the last fragment of that slide
        for (let j = r.f; j < r.n - 1; j++) { await pg.keyboard.press('ArrowRight'); await sleep(200); }
        await settle(r.id);
        return;
      }
      await pg.keyboard.press(r.seq !== 'main' || r.i > i ? 'ArrowLeft' : 'ArrowRight');
      await sleep(150);
    }
  };
  for (const hsSlide of hotspotSlides.slice().reverse()) {
    await goTo(hsSlide.i);
    for (let k = 0; k < hsSlide.hs; k++) {
      const pills = await pg.$$('pierce/.hf-hotspot-pill');
      if (!pills[k]) { branches.push(`${hsSlide.id}: pill ${k + 1} missing`); continue; }
      await pills[k].click();
      await sleep(600);
      let q = await pos();
      const opened = q.seq;
      for (let j = 0; j < q.n - 1; j++) { await pg.keyboard.press('ArrowRight'); await sleep(250); }
      q = await pos();
      await settle(q.id);
      const txt = await vis(q.id);
      const m = txt.match(BAD);
      if (m) textHits.push(`${q.id}: "${m[0]}"`);
      const shot = `q-${q.id}-from-${hsSlide.id}.png`;
      if (hsSlide.id === 'close' || all) { await pg.screenshot({ path: path.join(out, shot) }); shots.push(shot); }
      for (let j = 0; j < 8; j++) { const r = await pos(); if (r.seq === 'main') break; await pg.keyboard.press('ArrowLeft'); await sleep(400); }
      const back = await pos();
      branches.push(`${hsSlide.id} → ${opened} (${q.f + 1}/${q.n}) → back to ${back.seq}:${back.id}${back.seq === 'main' && back.id === hsSlide.id ? ' ok' : ' MISMATCH'}`);
      await goTo(hsSlide.i);
    }
  }

  log('branches done');
  // ---- 5. backward pass from the last fragment of the last slide
  await goTo(last.i);
  const backDiffs = [];
  guard = 0;
  let bp = await pos(), steps = 0;
  while (guard++ < 300) {
    await settle(bp.id, 2500);
    const txt = await vis(bp.id);
    const ref = fwd.get(`${bp.i}:${bp.f}`);
    steps++;
    if (ref !== undefined && ref !== txt) {
      const a = new Set(ref.split(' ')), c = new Set(txt.split(' '));
      backDiffs.push(`${bp.id} f${bp.f + 1}: +[${[...c].filter(x => !a.has(x)).slice(0, 6).join(' ')}] −[${[...a].filter(x => !c.has(x)).slice(0, 6).join(' ')}]`);
    }
    await pg.keyboard.press('ArrowLeft');
    await sleep(250);
    const q = await pos();
    if (q.i === bp.i && q.f === bp.f) break;
    bp = q;
  }
  log('backward done ' + steps);
  // ---- 5b. timeline seeks: end of window, then every rest from last to first
  const seekDiffs = [];
  let seekChecks = 0;
  for (const [id, arr] of fwdById) {
    const info = await cf.evaluate(id => {
      const host = document.querySelector('#main > [data-composition-id="' + id + '"]');
      return { rests: host.querySelector('[data-fragments]').getAttribute('data-fragments').split(',').map(Number), win: parseFloat(host.getAttribute('data-window')) };
    }, id);
    await cf.evaluate((id, w) => { window.__timelines[id].totalTime(w); return null; }, id, info.win);
    await sleep(120);
    for (let f = info.rests.length - 1; f >= 0; f--) {
      await cf.evaluate((id, r) => { window.__timelines[id].totalTime(r); return null; }, id, info.rests[f]);
      await sleep(120);
      const txt = await vis(id);
      seekChecks++;
      if (arr[f] !== undefined && arr[f] !== txt) {
        const a = new Set(arr[f].split(' ')), c = new Set(txt.split(' '));
        seekDiffs.push(`${id} rest ${info.rests[f]}: +[${[...c].filter(x => !a.has(x)).slice(0, 6).join(' ')}] −[${[...a].filter(x => !c.has(x)).slice(0, 6).join(' ')}]`);
      }
    }
  }
  console.log(JSON.stringify({ seekChecks, seekDiffs, forwardSteps: fwd.size, backwardSteps: steps, lastSlide: `${last.id} f${last.f + 1}`, screenshots: shots.length,
    hotspotSlides: hotspotSlides.map(x => `${x.id}(${x.hs})`), branches, motionViolations: motion, visibleTextHits: textHits,
    backwardDiffs: backDiffs, pageErrors: errs, externalRequests: ext }, null, 1));
  await b.close();
})();
