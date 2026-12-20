(() => {
  const svg = document.getElementById('diagram');
  const fx = document.getElementById('fx');
  const info = document.getElementById('infoNote');
  const hitsPanel = document.getElementById('hitsPanel');
  const chips = Array.from(document.querySelectorAll('.chip'));
  const autoBtn = document.getElementById('autoBtn');
  const nodes = Array.from(svg.querySelectorAll('[data-step]'));
  const nodeByStep = Object.fromEntries(nodes.map(n => [n.dataset.step, n]));
  const zoneEls = {
    ingest: document.getElementById('zone-ingest'),
    index: document.getElementById('zone-index'),
    retrieve: document.getElementById('zone-retrieve'),
  };
  const INFO = window.__INFO__ || {};
  const RUNS = window.__RUNS__ || {};
  const AUTO = ['ask_solar', 'ask_employees', 'ask_clinician', 'ask_bmi2', 'ingest_nova', 'ingest_sid'];
  const DEFAULT_NOTE = 'Click any tile to read how it works. Or press a chip: <b>Ingest</b> runs a PDF through the ingestion pipeline; <b>Ask</b> runs a question through retrieval.';

  let runToken = 0;
  let autoRunning = false;
  let autoToken = 0;
  let running = false;

  const sleep = (ms) => new Promise(r => setTimeout(r, ms));

  // ---------- geometry ----------
  function boxOf(el) {
    const b = el.getBBox();
    return { x: b.x, y: b.y, w: b.width, h: b.height, cx: b.x + b.width / 2, cy: b.y + b.height / 2 };
  }
  const geo = {};
  nodes.forEach(n => { geo[n.dataset.step] = boxOf(n); });
  const zoneGeo = {};
  Object.entries(zoneEls).forEach(([k, el]) => {
    const bg = el.querySelector('.zone-bg');
    zoneGeo[k] = boxOf(bg);
  });

  // ---------- notes + hits ----------
  let noteToken = 0;
  function setNote(html) {
    info.innerHTML = html;
    info.classList.remove('pop');
    void info.offsetWidth;
    info.classList.add('pop');
  }
  function setHits(html) {
    if (!html) { hitsPanel.hidden = true; hitsPanel.innerHTML = ''; return; }
    hitsPanel.hidden = false;
    hitsPanel.innerHTML = html;
  }
  function esc(s) {
    return String(s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  }
  function showHits(run, withRoute) {
    if (!run.hits) return;
    const items = run.hits.map(h =>
      `<span class="hit" title="${esc(h.t)}"><span class="mod ${h.m}">${h.m}</span> p${h.p} <b>${h.s.toFixed(3)}</b></span>`
    ).join('');
    const route = withRoute && run.route ? `<span class="route-pill ${run.route}">${run.route} route</span>` : '';
    setHits(`<span class="hits-label">TOP-K</span>${items}${route}`);
  }
  function showSummary(chipsLabels) {
    if (!chipsLabels) return;
    setHits(`<span class="hits-label">INDEXED</span>` +
      chipsLabels.map(c => `<span class="hit sum">${esc(c)}</span>`).join(''));
  }

  // ---------- highlights ----------
  function clearHighlights() {
    svg.querySelectorAll('.lit').forEach(e => e.classList.remove('lit'));
    svg.querySelectorAll('.active').forEach(e => e.classList.remove('active'));
    chips.forEach(c => { c.classList.remove('active'); c.setAttribute('aria-pressed', 'false'); });
  }
  function light(step) { const n = nodeByStep[step]; if (n) n.classList.add('lit'); }
  function lightZone(name) { if (zoneEls[name]) zoneEls[name].classList.add('lit'); }

  // ---------- packet ----------
  function makePacket() {
    const ns = 'http://www.w3.org/2000/svg';
    const g = document.createElementNS(ns, 'g');
    g.setAttribute('class', 'packet');
    const halo = document.createElementNS(ns, 'circle');
    halo.setAttribute('r', '16');
    halo.setAttribute('fill', 'rgba(37,99,235,.14)');
    const dot = document.createElementNS(ns, 'circle');
    dot.setAttribute('r', '7');
    dot.setAttribute('fill', '#2563eb');
    dot.setAttribute('stroke', '#ffffff');
    dot.setAttribute('stroke-width', '2.6');
    g.appendChild(halo);
    g.appendChild(dot);
    fx.appendChild(g);
    return g;
  }

  function animatePath(points, token, duration) {
    return new Promise(resolve => {
      const packet = makePacket();
      const started = performance.now();
      const segs = [];
      let total = 0;
      for (let i = 0; i < points.length - 1; i++) {
        const a = points[i], b = points[i + 1];
        const len = Math.hypot(b.x - a.x, b.y - a.y);
        segs.push({ a, b, len });
        total += len;
      }
      const dur = duration || Math.max(320, total / 0.95);
      function frame(now) {
        if (token !== runToken) { packet.remove(); resolve(false); return; }
        const t = Math.min(1, (now - started) / dur);
        const ease = t < 0.5 ? 2 * t * t : 1 - Math.pow(-2 * t + 2, 2) / 2;
        let d = ease * total;
        let pos = points[points.length - 1];
        for (const s of segs) {
          if (d <= s.len) {
            const k = s.len ? d / s.len : 0;
            pos = { x: s.a.x + (s.b.x - s.a.x) * k, y: s.a.y + (s.b.y - s.a.y) * k };
            break;
          }
          d -= s.len;
        }
        packet.setAttribute('transform', `translate(${pos.x} ${pos.y})`);
        if (t < 1) requestAnimationFrame(frame);
        else { packet.remove(); resolve(true); }
      }
      requestAnimationFrame(frame);
    });
  }

  // ---------- runs ----------
  function cancelAll() {
    runToken++;
    fx.innerHTML = '';
    running = false;
    clearHighlights();
  }
  function stopAuto() {
    if (autoRunning) {
      autoRunning = false;
      autoToken++;
      autoBtn.classList.remove('running');
      autoBtn.textContent = '▶ Auto tour';
    }
  }

  async function playIngest(run, token) {
    const order = ['upload', 'extract', 'normalise', 'caption', 'embed', 'upsert'];
    let prev = null;
    for (let i = 0; i < order.length; i++) {
      const step = order[i];
      const c = { x: geo[step].cx, y: geo[step].cy };
      if (i === 0) {
        light(step);
        setNote(run.notes[step] || INFO[step] || '');
        await sleep(750);
        if (token !== runToken) return;
        prev = c;
        continue;
      }
      const ok = await animatePath([prev, c], token, 430);
      if (!ok) return;
      light(step);
      setNote(run.notes[step] || INFO[step] || '');
      await sleep(480);
      if (token !== runToken) return;
      prev = c;
    }
    // carry the written points into the shared index
    const from = { x: geo.upsert.cx, y: geo.upsert.cy };
    const z = zoneGeo.index;
    const ok = await animatePath([from, { x: from.x, y: 590 }, { x: z.cx, y: 590 }, { x: z.cx, y: z.cy }], token, 950);
    if (!ok) return;
    lightZone('index');
    setNote(run.endNote || INFO['upsert']);
    showSummary(run.summary);
    await sleep(900);
  }

  async function playAsk(run, token) {
    const c = (s) => ({ x: geo[s].cx, y: geo[s].cy });
    light('question');
    setNote(run.notes.question || INFO.question);
    await sleep(750);
    if (token !== runToken) return;

    let ok = await animatePath([c('question'), c('embedq')], token, 430);
    if (!ok) return;
    light('embedq');
    setNote(run.notes.embedq || INFO.embedq);
    await sleep(480);
    if (token !== runToken) return;

    // search dips into the shared index
    const z = zoneGeo.index;
    ok = await animatePath([c('embedq'), { x: z.cx, y: z.cy }], token, 800);
    if (!ok) return;
    lightZone('index');
    setNote(run.notes.search || INFO.search);
    showHits(run, false);
    await sleep(520);
    if (token !== runToken) return;

    ok = await animatePath([{ x: z.cx, y: z.cy }, c('search')], token, 800);
    if (!ok) return;
    light('search');
    await sleep(420);
    if (token !== runToken) return;

    ok = await animatePath([c('search'), c('select')], token, 430);
    if (!ok) return;
    light('select');
    setNote(run.notes.select || INFO.select);
    await sleep(480);
    if (token !== runToken) return;

    ok = await animatePath([c('select'), c('route')], token, 430);
    if (!ok) return;
    light('route');
    setNote(run.notes.route || INFO.route);
    showHits(run, true);
    await sleep(560);
    if (token !== runToken) return;

    ok = await animatePath([c('route'), c('answer')], token, 430);
    if (!ok) return;
    light('answer');
    setNote(run.notes.answer || INFO.answer);
    if (run.example && nodeByStep[run.example]) nodeByStep[run.example].classList.add('lit');
    await sleep(900);
  }

  async function playRun(id) {
    const run = RUNS[id];
    if (!run) return;
    cancelAll();
    setHits(null);
    const token = ++runToken;
    running = true;
    const chip = chips.find(c => c.dataset.run === id);
    if (chip) { chip.classList.add('active'); chip.setAttribute('aria-pressed', 'true'); }
    if (run.kind === 'ingest') await playIngest(run, token);
    else await playAsk(run, token);
    if (token === runToken) running = false;
  }

  // ---------- interactions ----------
  chips.forEach(chip => chip.addEventListener('click', () => {
    if (!chip.dataset.run) return;
    stopAuto();
    playRun(chip.dataset.run);
  }));

  function showInfo(step) {
    stopAuto();
    cancelAll();
    setHits(null);
    light(step);
    if (step.startsWith('idx-')) lightZone('index');
    if (step.startsWith('ex-')) {
      // let the example card glow only
    }
    setNote(INFO[step] || DEFAULT_NOTE);
  }

  nodes.forEach(n => {
    n.addEventListener('click', () => showInfo(n.dataset.step));
    n.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); showInfo(n.dataset.step); }
    });
    n.addEventListener('mouseenter', () => { if (!running) setNote(INFO[n.dataset.step] || DEFAULT_NOTE); });
    n.addEventListener('mouseleave', () => { if (!running) setNote(DEFAULT_NOTE); });
  });

  autoBtn.addEventListener('click', async () => {
    if (autoRunning) { stopAuto(); cancelAll(); setHits(null); return; }
    cancelAll();
    autoRunning = true;
    autoBtn.classList.add('running');
    autoBtn.textContent = '■ Stop tour';
    const my = ++autoToken;
    for (const id of AUTO) {
      if (!autoRunning || my !== autoToken) break;
      await playRun(id);
      await sleep(650);
    }
    if (my === autoToken) {
      autoRunning = false;
      autoBtn.classList.remove('running');
      autoBtn.textContent = '▶ Auto tour';
    }
  });

  setNote(DEFAULT_NOTE);
})();
