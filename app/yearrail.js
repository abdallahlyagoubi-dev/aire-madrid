// The map's year picker: a rail with one stop per year, each stop in the colour of that
// year's air, so sliding along it shows the city getting cleaner. Tap a year, drag along
// the rail, or use the arrow keys; the map follows when you let go.

export default function (component) {
  const { data, parentElement, setTriggerValue } = component;
  if (!data) return;
  const S = parentElement.__rail || (parentElement.__rail = {});
  const years = data.years, n = years.length;

  if (S.sig === data.sig && S.api) { S.api.set(years.indexOf(data.selected), false); return; }
  S.sig = data.sig;
  if (S.root) S.root.remove();

  const root = document.createElement('div');
  root.className = 'rail';
  root.tabIndex = 0;
  root.setAttribute('role', 'slider');
  root.setAttribute('aria-label', data.text.year);
  root.setAttribute('aria-valuemin', years[0]);
  root.setAttribute('aria-valuemax', years[n - 1]);
  parentElement.appendChild(root);
  S.root = root;

  const head = document.createElement('div'); head.className = 'head'; root.appendChild(head);
  const track = document.createElement('div'); track.className = 'track'; root.appendChild(track);
  const fill = document.createElement('div'); fill.className = 'fill'; track.appendChild(fill);
  // the filled part runs through each year's colour, oldest to the one picked
  fill.style.background = `linear-gradient(90deg, ${data.colors.join(', ')})`;
  const stops = years.map((y, i) => {
    const s = document.createElement('span');
    s.className = 'stop';
    s.style.left = `${(i / (n - 1)) * 100}%`;
    s.style.setProperty('--c', data.colors[i]);
    track.appendChild(s);
    return s;
  });
  const thumb = document.createElement('div'); thumb.className = 'thumb'; track.appendChild(thumb);
  const pill = document.createElement('div'); pill.className = 'pill'; thumb.appendChild(pill);
  const labels = document.createElement('div'); labels.className = 'labels'; root.appendChild(labels);
  const labelEls = years.map((y, i) => {
    const l = document.createElement('span');
    l.textContent = y;
    l.dataset.short = `'${String(y).slice(2)}`;
    l.style.left = `${(i / (n - 1)) * 100}%`;
    if (i % 2 && i !== n - 1) l.classList.add('odd');
    labels.appendChild(l);
    return l;
  });

  let cur = Math.max(years.indexOf(data.selected), 0), committed = cur;
  function set(i, commit) {
    i = Math.max(0, Math.min(n - 1, i));
    cur = i;
    const pct = (i / (n - 1)) * 100;
    thumb.style.left = `${pct}%`;
    fill.style.clipPath = `inset(0 ${100 - pct}% 0 0 round 3px)`;
    thumb.style.setProperty('--c', data.colors[i]);
    pill.classList.toggle('r', pct > 80);  // near an end, the label opens inwards
    pill.classList.toggle('l', pct < 20);
    pill.innerHTML = `<b>${years[i]}</b><span>${data.means[i]} ${data.text.unit}</span>`;
    head.innerHTML = `<span>${data.text.year}</span>`;
    stops.forEach((s, k) => s.classList.toggle('past', k <= i));
    labelEls.forEach((l, k) => l.classList.toggle('on', k === i));
    root.setAttribute('aria-valuenow', years[i]);
    root.setAttribute('aria-valuetext', `${years[i]}, ${data.means[i]} ${data.text.average}`);
    if (commit && i !== committed) { committed = i; setTriggerValue('picked', String(years[i])); }
  }

  const indexAt = clientX => {
    const r = track.getBoundingClientRect();
    return Math.round(((clientX - r.left) / r.width) * (n - 1));
  };
  let dragging = false;
  root.addEventListener('pointerdown', e => {
    dragging = true;
    root.setPointerCapture(e.pointerId);
    root.classList.add('drag');
    set(indexAt(e.clientX), false);
  });
  root.addEventListener('pointermove', e => { if (dragging) set(indexAt(e.clientX), false); });
  const end = () => {
    if (!dragging) return;
    dragging = false;
    root.classList.remove('drag');
    set(cur, true);
  };
  root.addEventListener('pointerup', end);
  root.addEventListener('pointercancel', end);
  root.addEventListener('keydown', e => {
    const step = { ArrowLeft: -1, ArrowDown: -1, ArrowRight: 1, ArrowUp: 1 }[e.key];
    if (step) { e.preventDefault(); set(cur + step, true); }
    if (e.key === 'Home') { e.preventDefault(); set(0, true); }
    if (e.key === 'End') { e.preventDefault(); set(n - 1, true); }
  });

  set(cur, false);
  S.api = { set: (i, commit) => { if (i >= 0 && i !== cur && !dragging) { committed = i; set(i, commit); } } };
}
