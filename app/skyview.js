const NS = 'http://www.w3.org/2000/svg';
const MUTED_STROKE = '#9AACBB';
function el(tag, attrs, parent, text) {
  const e = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs || {})) e.setAttribute(k, v);
  if (text !== undefined) e.textContent = text;
  if (parent) parent.appendChild(e);
  return e;
}
const lerp = (a, b, t) => a + (b - a) * t;
const hex = c => [1, 3, 5].map(i => parseInt(c.slice(i, i + 2), 16));
const mix = (a, b, t) => { const x = hex(a), y = hex(b);
  return '#' + x.map((v, i) => Math.round(lerp(v, y[i], t)).toString(16).padStart(2, '0')).join(''); };
// Every word on the picture comes from Python in the page's language (data.text); these
// are the English ones, for a payload without them.
const EN = {
  compass: ['N', 'NE', 'E', 'SE', 'S', 'SW', 'W', 'NW'],
  rainWords: ['Light', 'Moderate', 'Heavy', 'Very heavy'],
  skyWords: ['clear', 'some cloud', 'cloudy', 'overcast'],
  now: 'Now', cloud: 'cloud', rain: 'rain', noRain: 'No rain', dry: 'No rain in these two days',
  wind: 'Wind {w} km/h from the {dir}', mixes: 'Air mixes up to <b>{m} m</b>',
  rainy: '{word} rain, <b>{mm} mm</b>', cover: ', cloud {c}%',
};
let tx = EN, locale = 'en';
const fill = (t, kw) => t.replace(/\{(\w+)\}/g, (_, k) => kw[k]);
const dec = s => (locale === 'es' ? String(s).replace('.', ',') : String(s));
// rain in an hour, as AEMET names it: light under 2 mm, moderate to 15, heavy to 30
const rainWord = mm => tx.rainWords[mm < 2 ? 0 : mm < 15 ? 1 : mm < 30 ? 2 : 3];
const rainK = mm => Math.min(Math.sqrt(mm / 6), 1);  // 0 to 1, how hard it rains, for drawing
const compass = d => tx.compass[Math.round(((d % 360) + 360) % 360 / 45) % 8];

function skyColor(e, cloud) {
  // night -> twilight -> day, by the sun's elevation; cloud greys it a little
  let c;
  if (e <= -9) c = '#0A1521';
  else if (e <= -3) c = mix('#0A1521', '#1E2F4A', (e + 9) / 6);
  else if (e <= 3) c = mix('#1E2F4A', '#3D4E6B', (e + 3) / 6);
  else c = mix('#3D4E6B', '#3E6F96', Math.min((e - 3) / 22, 1));
  return mix(c, '#2B3540', (cloud / 100) * (e > -3 ? 0.55 : 0.25));
}

// a smooth line through points (Catmull-Rom as cubic Béziers)
function smooth(pts) {
  let d = `M${pts[0][0]} ${pts[0][1]}`;
  for (let i = 0; i < pts.length - 1; i++) {
    const p0 = pts[Math.max(i - 1, 0)], p1 = pts[i], p2 = pts[i + 1], p3 = pts[Math.min(i + 2, pts.length - 1)];
    const c1 = [p1[0] + (p2[0] - p0[0]) / 6, p1[1] + (p2[1] - p0[1]) / 6];
    const c2 = [p2[0] - (p3[0] - p1[0]) / 6, p2[1] - (p3[1] - p1[1]) / 6];
    d += ` C${c1[0].toFixed(1)} ${c1[1].toFixed(1)} ${c2[0].toFixed(1)} ${c2[1].toFixed(1)} ${p2[0].toFixed(1)} ${p2[1].toFixed(1)}`;
  }
  return d;
}

function sky(component) {
  const { data, parentElement } = component;
  if (!data) return;
  const st = parentElement.__sky || (parentElement.__sky = {});
  if (st.sig === data.sig) return;
  st.sig = data.sig;
  if (st.wrap) st.wrap.remove();
  tx = { ...EN, ...(data.text || {}) };
  locale = data.lang || 'en';

  const hours = data.days.flatMap((d, di) => d.hourly.map(h => ({ ...h, di })));
  // as wide as the page on a computer; on a phone, wider than the screen and swiped sideways
  const host = parentElement.host || parentElement;
  const W = Math.max(Math.round(host.clientWidth || 1040), 860);
  // a little air around the picture, at the sides and the bottom
  const N = hours.length, L = 22, R = 74, PB = 14, colW = (W - L - R) / N;
  const top = 34, ground = 236, skyH = ground - top;
  const hmax = Math.max(1200, Math.ceil(Math.max(...hours.map(h => h.m)) / 200) * 200 + 200);
  const yOf = m => ground - Math.min(m, hmax) / hmax * (skyH - 8);
  const xOf = i => L + (i + 0.5) * colW;
  const H = 508 + PB;

  const wrap = document.createElement('div'); wrap.className = 'wrap';
  const scroll = document.createElement('div'); scroll.className = 'scroll';
  wrap.appendChild(scroll); parentElement.appendChild(wrap); st.wrap = wrap;
  const svg = el('svg', { viewBox: `0 0 ${W} ${H}`, role: 'img', 'aria-label': data.summary }, scroll);
  svg.style.minWidth = `${W}px`;
  if (!st.ro) {
    let lastW = host.clientWidth;
    st.ro = new ResizeObserver(() => {
      const w = host.clientWidth;
      if (Math.abs(w - lastW) > 30) { lastW = w; st.sig = null; sky(component); }
    });
    st.ro.observe(host);
  }
  const defs = el('defs', {}, svg);

  // sky: one horizontal gradient, a stop per hour
  const skyGrad = el('linearGradient', { id: 'skyg', x1: 0, x2: 1, y1: 0, y2: 0 }, defs);
  hours.forEach((h, i) => el('stop', { offset: (xOf(i) - L) / (W - L - R), 'stop-color': skyColor(h.e, h.c) }, skyGrad));
  el('rect', { x: L, y: top, width: W - L - R, height: skyH, fill: 'url(#skyg)', rx: 10 }, svg);
  // a soft fade to the ground so the horizon glows a little
  const fade = el('linearGradient', { id: 'fadeg', x1: 0, x2: 0, y1: 0, y2: 1 }, defs);
  el('stop', { offset: 0, 'stop-color': '#000', 'stop-opacity': 0.18 }, fade);
  el('stop', { offset: 0.7, 'stop-color': '#000', 'stop-opacity': 0 }, fade);
  el('rect', { x: L, y: top, width: W - L - R, height: skyH, fill: 'url(#fadeg)', rx: 10 }, svg);

  // stars on clear nights, the same every time
  let seed = 7; const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
  for (let i = 0; i < 160; i++) {
    const x = L + rnd() * (W - L - R), y = top + 6 + rnd() * (skyH * 0.55);
    const h = hours[Math.min(N - 1, Math.max(0, Math.floor((x - L) / colW)))];
    if (h.e < -8 && h.c < 60) el('circle', { cx: x, cy: y, r: rnd() * 0.9 + 0.3, fill: '#DCE6EF',
      opacity: (0.25 + rnd() * 0.5) * (1 - h.c / 60) }, svg);
  }

  // the sun at its real height, at each day's highest point
  data.days.forEach((d, di) => {
    const idx = hours.findIndex(h => h.di === di && h.e === Math.max(...d.hourly.map(x => x.e)));
    const h = hours[idx]; if (!h || h.e <= 0) return;
    const sy = top + skyH * 0.55 - (h.e / 70) * skyH * 0.5;
    const glow = el('radialGradient', { id: `sun${di}` }, defs);
    el('stop', { offset: 0, 'stop-color': '#FFE2A8', 'stop-opacity': 0.55 * (1 - h.c / 140) }, glow);
    el('stop', { offset: 1, 'stop-color': '#FFE2A8', 'stop-opacity': 0 }, glow);
    el('circle', { cx: xOf(idx), cy: sy, r: 34, fill: `url(#sun${di})` }, svg);
    el('circle', { cx: xOf(idx), cy: sy, r: 8.5, fill: '#FFD58A', opacity: 1 - h.c / 160 }, svg);
  });

  // dawn and dusk: a warm glow on the horizon where the sun crosses it
  data.days.forEach((d, di) => {
    const idx = hours.map((h, i) => [h, i]).filter(([h]) => h.di === di);
    for (let k = 1; k < idx.length; k++) {
      const [a, ia] = idx[k - 1], [b] = idx[k];
      if ((a.e < 0) === (b.e < 0)) continue;
      const x = xOf(ia) + colW * (a.e / (a.e - b.e)), id = `tw${di}${k}`;
      const tw = el('radialGradient', { id, cx: 0.5, cy: 1, r: 0.5 }, defs);
      const o = 0.42 * (1 - Math.max(a.c, b.c) / 160);
      el('stop', { offset: 0, 'stop-color': '#F2A56E', 'stop-opacity': o }, tw);
      el('stop', { offset: 0.55, 'stop-color': '#C9787A', 'stop-opacity': o * 0.35 }, tw);
      el('stop', { offset: 1, 'stop-color': '#C9787A', 'stop-opacity': 0 }, tw);
      el('rect', { x: x - 120, y: ground - 120, width: 240, height: 120, fill: `url(#${id})` }, svg);
    }
  });

  // cloud, as soft drifts: thicker and more opaque the more of the sky it covers
  const blur = el('filter', { id: 'soft', x: '-30%', y: '-80%', width: '160%', height: '260%' }, defs);
  el('feGaussianBlur', { stdDeviation: 3.5 }, blur);
  const clouds = el('g', { filter: 'url(#soft)' }, svg);
  hours.forEach((h, i) => {
    if (h.c < 20) return;
    const lit = h.e > -2, n = h.c >= 70 ? 3 : h.c >= 45 ? 2 : 1;
    for (let k = 0; k < n; k++) {
      el('ellipse', { cx: xOf(i) + (rnd() - 0.5) * colW * 1.4, cy: top + 16 + rnd() * 50,
        rx: 10 + h.c / 9 + rnd() * 8, ry: 4 + h.c / 28 + rnd() * 2.5,
        fill: lit ? '#DCE3EA' : '#5A6B80', opacity: (lit ? 0.05 : 0.08) + 0.16 * h.c / 100 }, clouds);
    }
  });

  // rain, falling where it's forecast: a soft curtain under the cloud, and streaks that get
  // denser and longer the harder it rains
  const curtain = el('linearGradient', { id: 'curtain', x1: 0, x2: 0, y1: 0, y2: 1 }, defs);
  el('stop', { offset: 0, 'stop-color': '#9DC3E2', 'stop-opacity': 0 }, curtain);
  el('stop', { offset: 0.35, 'stop-color': '#9DC3E2', 'stop-opacity': 0.2 }, curtain);
  el('stop', { offset: 1, 'stop-color': '#9DC3E2', 'stop-opacity': 0.06 }, curtain);
  hours.forEach((h, i) => {
    if (h.p < 0.1) return;
    const k = rainK(h.p);
    el('rect', { x: L + i * colW, y: top + 36, width: colW + 0.5, height: ground - top - 36,
                 fill: 'url(#curtain)', opacity: 0.3 + 0.7 * k }, svg);
    const n = Math.round(2 + k * 16), len = 7 + k * 8;
    for (let j = 0; j < n; j++) {
      const x = L + i * colW + rnd() * colW, y = top + 30 + rnd() * (skyH - 50);
      el('line', { x1: x, y1: y, x2: x - len * 0.3, y2: y + len, stroke: '#B9D6EC',
                   'stroke-width': 1 + 0.6 * k, 'stroke-linecap': 'round', opacity: 0.35 + 0.45 * k }, svg);
    }
  });

  // the skyline, to scale (Torre de Cristal is 249 m), repeated across the two days
  const k = (ground - yOf(data.tower_m)) / data.tower_units;
  const g = el('g', { transform: `translate(${L} ${ground - data.sky_h * k}) scale(${(W - L - R) / 2 / 1000} ${k})` }, svg);
  [0, 1000].forEach(dx => {
    const gg = el('g', { transform: `translate(${dx} 0)` }, g);
    data.buildings.forEach(d => el('path', { d, fill: '#0B1520', stroke: '#4F6378', 'stroke-width': 1.4,
      'vector-effect': 'non-scaling-stroke', 'stroke-linejoin': 'round' }, gg));
  });

  // the mixed layer, each day in the colour of its NO₂ forecast
  data.days.forEach((d, di) => {
    const idx = hours.map((h, i) => [h, i]).filter(([h]) => h.di === di);
    const pts = idx.map(([h, i]) => [xOf(i), yOf(h.m)]);
    const x0 = L + idx[0][1] * colW, x1 = L + (idx[idx.length - 1][1] + 1) * colW;
    pts.unshift([x0, pts[0][1]]); pts.push([x1, pts[pts.length - 1][1]]);
    const grad = el('linearGradient', { id: `mix${di}`, x1: 0, x2: 0, y1: 0, y2: 1 }, defs);
    el('stop', { offset: 0, 'stop-color': d.color, 'stop-opacity': 0.16 }, grad);
    el('stop', { offset: 1, 'stop-color': d.color, 'stop-opacity': 0.5 + 0.25 * d.strength }, grad);
    el('path', { d: smooth(pts) + ` L${x1} ${ground} L${x0} ${ground} Z`, fill: `url(#mix${di})` }, svg);
    el('path', { d: smooth(pts), fill: 'none', stroke: '#EDF1F4', 'stroke-width': 1.6, opacity: 0.85 }, svg);
    // the lowest and highest lid of the day, labelled
    const lo = idx.reduce((a, b) => (b[0].m < a[0].m ? b : a)), hi = idx.reduce((a, b) => (b[0].m > a[0].m ? b : a));
    [[lo, 'below'], [hi, 'above']].forEach(([[h, i], where]) => {
      const y = yOf(h.m) + (where === 'above' ? -8 : 16);
      el('text', { x: xOf(i), y: Math.max(top + 14, Math.min(ground - 4, y)), class: 'lbl lid', 'text-anchor': 'middle' },
         svg, `${h.m.toLocaleString(locale)} m`);
    });
  });

  // the towers' height, as a reference
  const ty = yOf(data.tower_m);
  el('line', { x1: L, x2: W - R, y1: ty, y2: ty, stroke: '#EDF1F4', 'stroke-dasharray': '2 5', opacity: 0.35 }, svg);
  el('text', { x: W - R + 6, y: ty + 4, class: 'lbl' }, svg, '250 m');
  el('text', { x: W - R + 6, y: yOf(1000) + 4, class: 'lbl' }, svg, '1 km');
  el('line', { x1: W - R, x2: W - R + 3, y1: yOf(1000), y2: yOf(1000), stroke: MUTED_STROKE }, svg);

  // day labels and the midnight between them
  data.days.forEach((d, di) => {
    const first = hours.findIndex(h => h.di === di);
    const t = el('text', { x: L + first * colW + 4, y: 22 }, svg);
    el('tspan', { class: 'lbl day' }, t, d.label);
    el('tspan', { class: 'lbl', dx: 8 }, t, d.sub);
    if (di) el('line', { x1: L + first * colW, x2: L + first * colW, y1: top, y2: H - 18 - PB,
                         stroke: '#EDF1F4', opacity: 0.18 }, svg);
  });

  // temperature
  const temps = hours.map(h => h.t), tmin = Math.min(...temps), tmax = Math.max(...temps);
  const tY = t => 300 - (tmax === tmin ? 0.5 : (t - tmin) / (tmax - tmin)) * 40;
  el('path', { d: smooth(hours.map((h, i) => [xOf(i), tY(h.t)])), fill: 'none', stroke: '#F2C27B',
               'stroke-width': 2, 'stroke-linecap': 'round' }, svg);
  hours.forEach((h, i) => {
    if (i % 3) return;
    el('circle', { cx: xOf(i), cy: tY(h.t), r: 2.6, fill: '#F2C27B' }, svg);
    el('text', { x: xOf(i), y: tY(h.t) - 7, class: 'lbl t', 'text-anchor': 'middle' }, svg, `${Math.round(h.t)}°`);
  });

  // cloud, hour by hour, just above the rain it brings: a bank of cloud as thick as the sky
  // is covered, puffed along the top, lit by day and dim by night, with each stretch named
  // (clear, some cloud, cloudy, overcast)
  const cTop = 322, cBot = 356, cMid = (cTop + cBot) / 2;
  const cg = el('linearGradient', { id: 'cloudg', x1: L, x2: W - R, y1: 0, y2: 0,
                                     gradientUnits: 'userSpaceOnUse' }, defs);
  const lit = h => Math.min(Math.max((h.e + 6) / 16, 0), 1);
  hours.forEach((h, i) => el('stop', { offset: (xOf(i) - L) / (W - L - R),
    'stop-color': mix('#4D5D70', '#E6ECF1', lit(h)) }, cg));
  const skyWord = c => tx.skyWords[c < 12 ? 0 : c < 45 ? 1 : c < 85 ? 2 : 3];
  const thick = c => 1 + (c / 100) * 11;
  const bank = el('g', { fill: 'url(#cloudg)', opacity: 0.92 }, svg);
  const topEdge = hours.map((h, i) => [xOf(i), cMid + 4 - thick(h.c)]);
  const botEdge = hours.map((h, i) => [xOf(i), cMid + 4 + thick(h.c) * 0.55]).reverse();
  topEdge.unshift([L, topEdge[0][1]]); topEdge.push([W - R, topEdge[topEdge.length - 1][1]]);
  botEdge.unshift([W - R, botEdge[0][1]]); botEdge.push([L, botEdge[botEdge.length - 1][1]]);
  el('path', { d: smooth(topEdge) + ' L' + smooth(botEdge).slice(1) + ' Z' }, bank);
  hours.forEach((h, i) => {  // puffs along the top, so it reads as cloud, not as a band
    if (h.c < 15) return;
    const t = thick(h.c);
    el('circle', { cx: xOf(i) + (i % 2 ? colW * 0.15 : -colW * 0.15), cy: cMid + 4 - t * 0.45,
                   r: t * 0.85 }, bank);
  });
  const wordY = c => cMid + 4 - thick(c) * 1.35 - 5;
  for (let i = 0; i < N;) {
    let j = i;
    while (j + 1 < N && skyWord(hours[j + 1].c) === skyWord(hours[i].c)) j++;
    if (j - i >= 2) {
      const peak = Math.max(...hours.slice(i, j + 1).map(h => h.c));
      el('text', { x: (xOf(i) + xOf(j)) / 2, y: wordY(peak), class: 'lbl c', 'text-anchor': 'middle' },
         svg, skyWord(hours[i].c));
    }
    i = j + 1;
  }
  el('text', { x: W - R + 6, y: cMid + 4, class: 'lbl' }, svg, tx.cloud);

  // rain, hour by hour: a bar per hour, on a square-root scale so light rain still shows,
  // with dashed guides at 2 mm (AEMET's line between light and moderate rain) and 6 mm
  const rBase = 412, rRoom = 44, rMax = Math.max(6, ...hours.map(h => h.p));
  const rY = mm => rBase - Math.sqrt(Math.min(mm, rMax) / rMax) * rRoom;
  const rg = el('linearGradient', { id: 'raing', x1: 0, x2: 0, y1: rBase - rRoom, y2: rBase,
                                     gradientUnits: 'userSpaceOnUse' }, defs);
  el('stop', { offset: 0, 'stop-color': '#D3EAFB' }, rg);
  el('stop', { offset: 1, 'stop-color': '#4A8CC2' }, rg);
  const wet = hours.some(h => h.p >= 0.1);
  if (wet) {
    [2, 6].forEach(mm => {
      el('line', { x1: L, x2: W - R, y1: rY(mm), y2: rY(mm), stroke: '#9DC3E2', 'stroke-dasharray': '2 5',
                   opacity: 0.28 }, svg);
      el('text', { x: W - R + 6, y: rY(mm) + 4, class: 'lbl' }, svg, `${mm} mm`);
    });
  }
  el('line', { x1: L, x2: W - R, y1: rBase, y2: rBase, stroke: '#22364A' }, svg);
  const bw = Math.max(colW * 0.64, 3);
  hours.forEach((h, i) => {
    if (h.p < 0.1) {
      el('circle', { cx: xOf(i), cy: rBase - 1.5, r: 1.1, fill: '#2E4660' }, svg);
      return;
    }
    const y = Math.min(rY(h.p), rBase - 3);
    el('rect', { x: xOf(i) - bw / 2, y, width: bw, height: rBase - y, rx: Math.min(2.5, bw / 2),
                 fill: 'url(#raing)', opacity: 0.55 + 0.45 * rainK(h.p) }, svg);
  });
  // the wettest hour of each shower, labelled
  let lastLabel = -99;
  hours.forEach((h, i) => {
    if (h.p < 0.1) return;
    const prev = i ? hours[i - 1].p : 0, next = i < N - 1 ? hours[i + 1].p : 0;
    if (h.p < prev || h.p < next || i - lastLabel < 3) return;
    lastLabel = i;
    el('text', { x: xOf(i), y: Math.min(rY(h.p), rBase - 3) - 5, class: 'lbl r', 'text-anchor': 'middle' },
       svg, h.p >= 10 ? `${Math.round(h.p)}` : dec(h.p.toFixed(1)));
  });
  if (!wet) el('text', { x: (L + W - R) / 2, y: rBase - 12, class: 'lbl', 'text-anchor': 'middle' },
               svg, tx.dry);
  el('text', { x: W - R + 6, y: rBase + 4, class: 'lbl' }, svg, tx.rain);

  // wind: arrows point where the air goes, bigger when it blows harder
  hours.forEach((h, i) => {
    if (i % 3) return;
    const len = 7 + Math.min(h.w, 30) / 30 * 9, a = (h.d + 180) * Math.PI / 180;
    const cx = xOf(i), cy = 440, dx = Math.sin(a) * len / 2, dy = -Math.cos(a) * len / 2;
    const col = h.w >= 15 ? '#EDF1F4' : '#9AACBB';
    el('line', { x1: cx - dx, y1: cy - dy, x2: cx + dx, y2: cy + dy, stroke: col, 'stroke-width': 1.6,
                 'stroke-linecap': 'round' }, svg);
    const hx = cx + dx, hy = cy + dy, ha = 0.55, hl = 5;
    el('path', { d: `M${hx} ${hy} L${hx - hl * Math.sin(a - ha)} ${hy + hl * Math.cos(a - ha)} M${hx} ${hy} L${hx - hl * Math.sin(a + ha)} ${hy + hl * Math.cos(a + ha)}`,
                 stroke: col, 'stroke-width': 1.6, fill: 'none', 'stroke-linecap': 'round' }, svg);
    el('text', { x: cx, y: 462, class: 'lbl w', 'text-anchor': 'middle' }, svg, `${h.w}`);
  });
  el('text', { x: W - R + 6, y: 444, class: 'lbl' }, svg, 'km/h');
  el('text', { x: W - R + 6, y: 304, class: 'lbl' }, svg, '°C');

  // time: a ribbon that is dark by night and warm by day, with the hours under it; the main
  // hours (00, 06, 12, 18) bright, the ones between quieter, a small tick for every hour
  const tBar = H - 34 - PB;
  const dg = el('linearGradient', { id: 'dayg', x1: L, x2: W - R, y1: 0, y2: 0,
                                     gradientUnits: 'userSpaceOnUse' }, defs);
  hours.forEach((h, i) => el('stop', { offset: (xOf(i) - L) / (W - L - R),
    'stop-color': mix('#1E3048', '#F2CB8A', Math.min(Math.max((h.e + 4) / 14, 0), 1)) }, dg));
  el('rect', { x: L, y: tBar, width: W - L - R, height: 6, rx: 3, fill: 'url(#dayg)' }, svg);
  hours.forEach((h, i) => {
    const major = i % 3 === 0;
    el('line', { x1: xOf(i), x2: xOf(i), y1: tBar + 9, y2: tBar + (major ? 14 : 11),
                 stroke: major ? '#7E92A6' : '#3A4E63', 'stroke-width': 1 }, svg);
    if (!major) return;
    el('text', { x: xOf(i), y: H - 5 - PB, class: h.h % 6 === 0 ? 'lbl hr' : 'lbl hr dim', 'text-anchor': 'middle' },
       svg, String(h.h).padStart(2, '0'));
  });

  // now
  if (data.now !== null && data.now >= 0 && data.now < N) {
    const x = xOf(data.now);
    el('line', { x1: x, x2: x, y1: top - 2, y2: ground, stroke: '#7CC4F0', 'stroke-width': 1.5 }, svg);
    const pw = 14 + tx.now.length * 6.4;  // the pill fits the word: Now, Ahora
    el('rect', { x: x - pw / 2, y: top - 4, width: pw, height: 17, rx: 8.5, fill: '#7CC4F0' }, svg);
    el('text', { x, y: top + 8, 'text-anchor': 'middle', fill: '#0E1A26', 'font-size': 11, 'font-weight': 600 }, svg, tx.now);
    // and on the time ribbon, so you can find the current hour from the bottom too
    el('line', { x1: x, x2: x, y1: ground, y2: tBar - 2, stroke: '#7CC4F0', 'stroke-width': 1,
                 'stroke-dasharray': '2 4', opacity: 0.45 }, svg);
    el('circle', { cx: x, cy: tBar + 3, r: 6, fill: '#7CC4F0', stroke: '#0B1520', 'stroke-width': 2.5 }, svg);
  }

  // tap or hover an hour
  const cross = el('line', { y1: top, y2: H - 18 - PB, stroke: '#EDF1F4', 'stroke-width': 1, opacity: 0 }, svg);
  const tip = document.createElement('div'); tip.className = 'tip'; wrap.appendChild(tip);
  const show = clientX => {
    const r = svg.getBoundingClientRect(), x = (clientX - r.left) / r.width * W;
    const i = Math.max(0, Math.min(N - 1, Math.floor((x - L) / colW)));
    const h = hours[i], d = data.days[h.di];
    cross.setAttribute('x1', xOf(i)); cross.setAttribute('x2', xOf(i)); cross.setAttribute('opacity', 0.5);
    tip.innerHTML = `<b>${d.short} ${String(h.h).padStart(2, '0')}:00</b><br>` +
      `<span class="big">${Math.round(h.t)}°C</span><br>` +
      fill(tx.wind, { w: h.w, dir: compass(h.d) }) + '<br>' +
      fill(tx.mixes, { m: h.m.toLocaleString(locale) }) + '<br>' +
      (h.p >= 0.1 ? fill(tx.rainy, { word: rainWord(h.p), mm: dec(h.p) }) : tx.noRain) +
      fill(tx.cover, { c: h.c });
    const wr = wrap.getBoundingClientRect(), px = r.left - wr.left + xOf(i) / W * r.width;
    tip.style.left = Math.min(Math.max(px + 12, 4), wr.width - 210) + 'px';
    tip.style.top = '46px';
    tip.classList.add('on');
  };
  const hide = () => { tip.classList.remove('on'); cross.setAttribute('opacity', 0); };
  let timer = null;
  svg.addEventListener('pointermove', e => { if (e.pointerType === 'mouse') show(e.clientX); });
  svg.addEventListener('pointerleave', e => { if (e.pointerType === 'mouse') hide(); });
  // a tap (not a swipe) shows the hour for a few seconds
  svg.addEventListener('click', e => { show(e.clientX); clearTimeout(timer); timer = setTimeout(hide, 4000); });
  scroll.addEventListener('scroll', hide, { passive: true });

  // open at the current hour on a narrow screen
  requestAnimationFrame(() => {
    if (data.now !== null && scroll.scrollWidth > scroll.clientWidth) {
      const r = svg.getBoundingClientRect();
      scroll.scrollLeft = Math.max(0, xOf(data.now) / W * r.width - scroll.clientWidth * 0.25);
    }
  });
}

export default function (component) { sky(component); }
