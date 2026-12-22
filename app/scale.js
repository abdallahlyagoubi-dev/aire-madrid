// Dots on the pollution bands: each dot a station or a neighbourhood, placed by its level.
// The dots settle in when the picture scrolls into view, and glide to their new places
// when the day or the year changes. Tap or hover a dot for its numbers.

const prefersStill = () => window.matchMedia('(prefers-reduced-motion: reduce)').matches;

function div(cls, parent, html) {
  const e = document.createElement('div');
  if (cls) e.className = cls;
  if (html !== undefined) e.innerHTML = html;
  if (parent) parent.appendChild(e);
  return e;
}

function hash(s) {
  let h = 2166136261;
  for (let i = 0; i < s.length; i++) { h ^= s.charCodeAt(i); h = Math.imul(h, 16777619); }
  return ((h >>> 0) % 1000) / 1000;
}

// numbers as the page writes them: 9.5 in English, 9,5 in Spanish
let comma = false, whole = false;  // whole: the values are counts of days
const fmt = v => {
  const s = Math.abs(v) < 10 && !whole ? v.toFixed(1) : Math.round(v).toString();
  return comma ? s.replace('.', ',') : s;
};
const fill = (t, kw) => t.replace(/\{(\w+)\}/g, (_, k) => kw[k]);
const PLAY = '<svg viewBox="0 0 24 24" width="18" height="18"><path d="M8 5.5v13l11-6.5z" fill="currentColor"/></svg>';
const PAUSE = '<svg viewBox="0 0 24 24" width="18" height="18"><path d="M7 5h3.5v14H7zM13.5 5H17v14h-3.5z" fill="currentColor"/></svg>';

export default function (component) {
  const { data, parentElement, setTriggerValue } = component;
  if (!data) return;
  const S = parentElement.__scale || (parentElement.__scale = {});

  // Same picture, new selection or day: move the highlight and the dots, keep the rest.
  if (S.base === data.base && S.api) {
    S.api.select(data.selected);
    S.api.show(data.start || 0);
    return;
  }
  S.base = data.base;
  if (S.cleanup) S.cleanup();
  comma = data.lang === 'es';
  whole = !!data.whole;
  const tx = data.text || {};

  const frames = data.frames, items = data.items, max = data.max;
  let cur = Math.min(Math.max(data.start || 0, 0), frames.length - 1);
  let selected = data.selected || null;
  let entered = false;

  const root = div('scale');
  parentElement.appendChild(root);

  // --- controls: day tabs, or a play button and a year slider
  let tabs = [], slider = null, playBtn = null, yearEl = null;
  if (data.controls === 'tabs' && frames.length > 1) {
    const bar = div('ctrl', root), group = div('tabs', bar);
    group.setAttribute('role', 'group');
    tabs = frames.map((f, i) => {
      const b = document.createElement('button');
      b.type = 'button'; b.textContent = f.label;
      b.addEventListener('click', () => go(i));
      group.appendChild(b);
      return b;
    });
    if (data.caption) div('cap', bar, data.caption);
  } else if (data.controls === 'slider' && frames.length > 1) {
    const bar = div('ctrl slide', root);
    playBtn = document.createElement('button');
    playBtn.type = 'button'; playBtn.className = 'play';
    playBtn.setAttribute('aria-label', tx.play || 'Play');
    playBtn.innerHTML = PLAY;
    bar.appendChild(playBtn);
    yearEl = div('yr', bar);
    slider = document.createElement('input');
    slider.type = 'range'; slider.min = 0; slider.max = frames.length - 1; slider.step = 1;
    slider.setAttribute('aria-label', data.slider_label || tx.year || 'Year');
    bar.appendChild(slider);
    slider.addEventListener('input', () => { stop(); go(+slider.value); });
    playBtn.addEventListener('click', () => (playing ? stop() : play()));
  }

  // --- the field: bands, dots, the city's average
  const field = div('field', root);
  const bands = div('bands', field);
  const counts = [];
  let lo = 0;
  data.bands.forEach(b => {
    const w = (Math.min(b.to, max) - lo) / max * 100;
    const band = div('band', bands);
    band.style.flex = `0 0 ${w.toFixed(4)}%`;
    band.style.background = `linear-gradient(180deg, rgba(255,255,255,0.045), rgba(255,255,255,0) 55%), ${b.color}`;
    div('name', band, `<span class="long">${b.label}</span><span class="short">${b.short}</span>`);
    const c = div('count', band);
    counts.push({ el: c, shown: 0 });
    lo = b.to;
  });
  const layer = div('layer', field);
  // the followed dot leaves a trail of where it was in earlier years
  const NS = 'http://www.w3.org/2000/svg';
  const trail = document.createElementNS(NS, 'svg');
  trail.setAttribute('class', 'trail');
  field.insertBefore(trail, layer);
  const mark = div('mark', field, '<span></span>');
  const markLabel = mark.firstChild;
  const tip = div('tip', root);

  const ticks = div('ticks', root);
  if (data.ticks === false) ticks.style.height = '8px';
  else data.bands.slice(0, -1).forEach(b => {
    const t = document.createElement('span');
    t.textContent = Math.floor(b.to); t.style.left = `${b.to / max * 100}%`;
    ticks.appendChild(t);
  });
  if (data.legend && data.legend.length) {
    const lg = div('legend', root);
    data.legend.forEach(([kind, text]) => div('', lg, `<i class="${kind}"></i>${text}`));
  }

  // one dot per item, made once; frames only move them
  const dots = {};
  Object.entries(items).forEach(([id, it], i) => {
    const d = document.createElement('button');
    d.type = 'button';
    d.className = `dot ${it.kind || ''}`;
    d.setAttribute('aria-label', it.name);
    d.style.setProperty('--s', `${data.dot}px`);
    d.style.transform = `translate(-30px, ${(0.2 + 0.6 * hash(id)) * 100}px)`;
    const flag = document.createElement('span');
    flag.className = 'flag';
    d.appendChild(flag);
    layer.appendChild(d);
    dots[id] = { el: d, flag, it, x: 0, y: 0, v: null, row: null, order: i };
    d.addEventListener('pointerenter', e => { if (e.pointerType === 'mouse') showTip(id); });
    d.addEventListener('pointerleave', e => { if (e.pointerType === 'mouse') hideTip(); });
    d.addEventListener('focus', () => showTip(id));
    d.addEventListener('blur', hideTip);
    d.addEventListener('click', () => {
      showTip(id);
      clearTimeout(S.tipTimer);
      S.tipTimer = setTimeout(hideTip, 3500);
      if (data.pickable) {
        select(selected === id ? null : id);
        setTriggerValue('picked', selected || '');
      }
    });
  });

  // smaller dots on a narrow screen, so a crowd of them still fits
  const dotSize = () => (layer.clientWidth < 520 && data.dot > 9 ? Math.round(data.dot * 0.8) : data.dot);

  // --- placement: a beeswarm, so dots near the same value stack instead of hiding
  function layout(f) {
    const W = layer.clientWidth, H = layer.clientHeight;
    const size = dotSize(), gap = size + 2.5, r = size / 2;
    const y0 = (data.label_room || 50) + r, y1 = H - r - 8, mid = (y0 + y1) / 2;
    const rows = frames[f].values.filter(v => v[1] !== null).sort((a, b) => a[1] - b[1]);
    const placed = [], out = {};
    for (const row of rows) {
      const x = Math.max(r + 1, Math.min(W - r - 1, row[1] / max * W));
      let y = null;
      for (let k = 0; k < 80 && y === null; k++) {
        const cand = mid + (k % 2 ? 1 : -1) * Math.ceil(k / 2) * gap * 0.55;
        if (cand < y0 || cand > y1) continue;
        let ok = true;
        for (let j = placed.length - 1; j >= 0; j--) {
          const p = placed[j];
          if (x - p.x >= gap) break;
          if (Math.hypot(p.x - x, p.y - cand) < gap) { ok = false; break; }
        }
        if (ok) y = cand;
      }
      if (y === null) y = y0 + hash(row[0]) * (y1 - y0);
      placed.push({ x, y });
      out[row[0]] = { x, y, row };
    }
    return out;
  }

  function place(f, animate) {
    const pos = layout(f), W = layer.clientWidth, size = dotSize();
    Object.entries(dots).forEach(([id, d]) => {
      const p = pos[id];
      d.el.style.transitionDelay = animate === 'enter' ? `${80 + d.rank * data.stagger}ms` : '0ms';
      if (!p) { d.el.classList.remove('on'); d.v = null; return; }
      d.x = p.x; d.y = p.y; d.v = p.row[1]; d.row = p.row;
      d.el.style.transform = `translate(${p.x}px, ${p.y}px)`;
      d.el.style.setProperty('--s', `${size}px`);
      d.el.style.setProperty('--g', p.row[4] || 'rgba(255,200,130,0.4)');
      d.el.classList.add('on');
      d.flag.classList.toggle('l', p.x > W * 0.78);
      d.flag.classList.toggle('r', p.x < W * 0.22);
    });
  }

  function rankDots(f) {
    const sorted = frames[f].values.filter(v => v[1] !== null).sort((a, b) => a[1] - b[1]);
    sorted.forEach((row, i) => { if (dots[row[0]]) dots[row[0]].rank = i; });
    Object.values(dots).forEach(d => { if (d.rank === undefined) d.rank = 0; });
  }

  function tweenCounts(f) {
    const vals = frames[f].values.filter(v => v[1] !== null).map(v => v[1]);
    let start = 0;
    const target = data.bands.map((b, i) => {
      const n = vals.filter(v => v > start && v <= (i === data.bands.length - 1 ? Infinity : b.to)
                                 || (i === 0 && v <= 0)).length;
      start = b.to;
      return n;
    });
    const t0 = performance.now(), from = counts.map(c => c.shown), dur = prefersStill() ? 0 : 650;
    const tick = now => {
      const k = dur ? Math.min((now - t0) / dur, 1) : 1, e = 1 - Math.pow(1 - k, 3);
      counts.forEach((c, i) => {
        const v = Math.round(from[i] + (target[i] - from[i]) * e);
        c.el.innerHTML = `<b>${v}</b><span class="noun"> ${v === 1 ? data.noun[0] : data.noun[1]}</span>`;
        c.shown = target[i] * (k === 1) + v * (k < 1);
      });
      if (k < 1) requestAnimationFrame(tick);
    };
    requestAnimationFrame(tick);
  }

  function placeMark(f) {
    const m = frames[f].mark;
    if (!m) { mark.style.display = 'none'; return; }
    const W = layer.clientWidth, x = m.value / max * W;
    mark.style.display = '';
    mark.style.transform = `translateX(${x}px)`;
    markLabel.textContent = m.text ? `${m.label}: ${m.text}` : `${m.label} ${fmt(m.value)}`;
    mark.classList.toggle('flip', x > W * 0.62);
  }

  function drawTrail() {
    trail.innerHTML = '';
    const d = selected && dots[selected];
    if (!data.trail || !d || d.v === null || !entered) return;
    const W = layer.clientWidth, pts = [];
    for (let k = 0; k <= cur; k++) {
      const row = frames[k].values.find(v => v[0] === selected);
      if (row && row[1] !== null) pts.push([Math.max(4, Math.min(W - 4, row[1] / max * W)), frames[k].label, row[1]]);
    }
    if (pts.length < 2) return;
    pts[pts.length - 1][0] = d.x;  // end exactly at the dot, wherever the crowd put it
    trail.setAttribute('viewBox', `0 0 ${W} ${layer.clientHeight}`);
    const y = d.y;
    const line = document.createElementNS(NS, 'polyline');
    line.setAttribute('points', pts.map(p => `${p[0].toFixed(1)},${y}`).join(' '));
    line.setAttribute('class', 'tline');
    trail.appendChild(line);
    pts.slice(0, -1).forEach((p, k) => {
      const c = document.createElementNS(NS, 'circle');
      c.setAttribute('cx', p[0].toFixed(1)); c.setAttribute('cy', y);
      c.setAttribute('r', 3.2); c.setAttribute('class', 'tdot');
      c.style.opacity = (0.3 + 0.6 * (k / Math.max(pts.length - 2, 1))).toFixed(2);
      trail.appendChild(c);
    });
    const first = pts[0];
    const t = document.createElementNS(NS, 'text');
    t.setAttribute('x', first[0].toFixed(1)); t.setAttribute('y', y + 18);
    t.setAttribute('class', 'tlabel'); t.setAttribute('text-anchor', 'middle');
    t.textContent = `${first[1]}: ${fmt(first[2])}`;
    trail.appendChild(t);
  }

  function updateFlags() {
    const f = frames[cur];
    root.classList.toggle('following', !!selected);  // the rest step back
    const top = f.values.filter(v => v[1] !== null).reduce((a, b) => (b[1] > (a ? a[1] : -1) ? b : a), null);
    Object.entries(dots).forEach(([id, d]) => {
      const isSel = id === selected, isTop = data.flag_max && top && id === top[0] && !selected;
      d.el.classList.toggle('sel', isSel);
      d.el.classList.toggle('flagged', (isSel || isTop) && d.v !== null);
      d.flag.textContent = d.v === null ? ''
        : d.row && d.row[6] ? `${d.it.name}: ${d.row[6]}` : `${d.it.name} ${fmt(d.v)}`;
    });
    // after the dots have glided, so the trail meets the dot where it lands
    clearTimeout(S.trailTimer);
    trail.innerHTML = '';
    S.trailTimer = setTimeout(drawTrail, entered ? 1000 : 0);
  }

  function go(f) {
    cur = f;
    tabs.forEach((b, i) => b.setAttribute('aria-pressed', i === f));
    if (slider) slider.value = f;
    if (yearEl) yearEl.textContent = frames[f].label;
    hideTip();
    rankDots(f);
    if (entered) { place(f, 'move'); placeMark(f); tweenCounts(f); }
    updateFlags();
  }

  function select(id) {
    selected = id && dots[id] ? id : null;
    updateFlags();
  }

  // --- tooltip
  function showTip(id) {
    const d = dots[id];
    if (!d || d.v === null) return;
    const row = d.row, range = row[2] !== null && row[2] !== undefined
      ? `<br>${fill(tx.likely || 'likely {lo} to {hi}', { lo: fmt(row[2]), hi: fmt(row[3]) })}` : '';
    tip.innerHTML = `<b>${d.it.name}</b>${d.it.note ? ` <span>${d.it.note}</span>` : ''}` +
      `<br>${row[5] || `<b>${fmt(d.v)}</b> ${data.unit}${range}`}`;
    const fr = field.getBoundingClientRect(), rr = root.getBoundingClientRect();
    tip.classList.add('on');
    const w = tip.offsetWidth, h = tip.offsetHeight;
    const x = Math.min(Math.max(fr.left - rr.left + d.x - w / 2, 0), rr.width - w);
    let y = fr.top - rr.top + d.y - h - data.dot / 2 - 10;
    if (y < 0) y = fr.top - rr.top + d.y + data.dot / 2 + 10;
    tip.style.transform = `translate(${x}px, ${y}px)`;
    Object.values(dots).forEach(o => o.el.classList.toggle('hot', o === d));
  }
  function hideTip() {
    tip.classList.remove('on');
    Object.values(dots).forEach(o => o.el.classList.remove('hot'));
  }

  // --- play through the years
  let playing = false, timer = null;
  function play() {
    if (cur >= frames.length - 1) go(0);
    playing = true;
    playBtn.innerHTML = PAUSE; playBtn.setAttribute('aria-label', tx.pause || 'Pause');
    const step = () => {
      if (!playing) return;
      if (cur >= frames.length - 1) { stop(); return; }
      go(cur + 1);
      timer = setTimeout(step, data.step_ms || 1150);
    };
    timer = setTimeout(step, cur === 0 ? 700 : 250);
  }
  function stop() {
    playing = false; clearTimeout(timer);
    if (playBtn) { playBtn.innerHTML = PLAY; playBtn.setAttribute('aria-label', tx.play || 'Play'); }
  }

  // --- first view: the dots settle in, then (for years) play once
  function enter() {
    if (entered) return;
    entered = true;
    const still = prefersStill();
    if (data.autoplay && !still) cur = 0;
    go(cur);
    requestAnimationFrame(() => requestAnimationFrame(() => {
      place(cur, still ? 'move' : 'enter');
      placeMark(cur);
      tweenCounts(cur);
      if (data.autoplay && !still && playBtn) {
        const settle = 80 + Object.keys(dots).length * data.stagger + 900;
        timer = setTimeout(play, settle);
      }
    }));
  }

  if (!data.autoplay || prefersStill()) cur = Math.min(Math.max(data.start || 0, 0), frames.length - 1);
  go(cur);
  const io = 'IntersectionObserver' in window
    ? new IntersectionObserver(es => { if (es.some(e => e.isIntersecting)) { enter(); io.disconnect(); } },
      { threshold: 0.35 })
    : null;
  if (io) io.observe(root); else enter();

  // keep the dots in place when the width changes (a phone turned, a window resized)
  let lastW = 0;
  const ro = new ResizeObserver(() => {
    const W = layer.clientWidth;
    if (!entered || Math.abs(W - lastW) < 2) { lastW = W; return; }
    lastW = W;
    root.classList.add('still');
    place(cur, 'move'); placeMark(cur);
    requestAnimationFrame(() => root.classList.remove('still'));
  });
  ro.observe(layer);

  S.api = { select, show: f => { if (f !== cur && f >= 0 && f < frames.length) { stop(); go(f); } } };
  S.cleanup = () => { stop(); ro.disconnect(); if (io) io.disconnect(); root.remove(); S.api = null; };
}
