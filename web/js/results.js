// The batch results page. Reads web/data/benchmark.json.

const $ = (id) => document.getElementById(id);
const pct = (v) => `${Math.round(v * 100)}%`;
const min = (v) => (v == null ? 'Not found' : `${Math.round(v)} min`);

export function showResults(b) {
  $('resTag').textContent = b.sample ? 'Sample data from the preview model. Real test results will replace it.' : 'Simulated searches';
  $('resTitle').textContent = b.median_min_smart && b.median_min_lawnmower
    ? `TRACE finds the typical lost person in ${Math.round(b.median_min_smart)} minutes. A grid sweep takes ${Math.round(b.median_min_lawnmower)}.`
    : `TRACE was first in ${pct(b.faster_share)} of simulated searches`;
  const at30 = b.minutes.findIndex((m) => m >= 30);
  $('resNums').replaceChildren(...[
    [b.n.toLocaleString(), 'simulated searches'],
    [pct(b.faster_share), 'where TRACE was first'],
    [pct(b.found_smart[at30]), 'found within 30 minutes by TRACE'],
    [pct(b.found_lawnmower[at30]), 'found within 30 minutes by the grid'],
  ].map(([big, small]) => {
    const d = document.createElement('div');
    const strong = document.createElement('b');
    const span = document.createElement('span');
    strong.textContent = big;
    span.textContent = small;
    d.append(strong, span);
    return d;
  }));
  $('resNotes').textContent = b.notes ?? '';

  const draw = () => drawChart(b);
  new ResizeObserver(draw).observe($('chart'));

  const groups = b.groups ?? [];
  $('groupFig').hidden = !groups.length;
  const top = Math.max(...groups.flatMap((g) => [g.median_min_smart ?? 0, g.median_min_lawnmower ?? 0]));
  $('groups').replaceChildren(...groups.map((g) => {
    const row = document.createElement('div');
    row.className = 'grp';
    const name = document.createElement('b');
    name.textContent = g.label;
    const bars = document.createElement('div');
    for (const [who, v] of [['TRACE', g.median_min_smart], ['Grid', g.median_min_lawnmower]]) {
      const p = document.createElement('p');
      p.style.setProperty('--w', (v ?? top) / top);
      const s = document.createElement('span');
      s.textContent = `${min(v)}, ${who}`;
      p.append(s);
      bars.append(p);
    }
    row.append(name, bars);
    return row;
  }));

  const table = $('resTable');
  table.replaceChildren();
  const head = table.createTHead().insertRow();
  for (const h of ['Minutes since launch', 'Found, TRACE', 'Found, grid']) head.append(Object.assign(document.createElement('th'), { textContent: h, scope: 'col' }));
  const body = table.createTBody();
  b.minutes.forEach((m, i) => {
    if (m % 15) return;
    const r = body.insertRow();
    for (const v of [m, pct(b.found_smart[i]), pct(b.found_lawnmower[i])]) r.insertCell().textContent = v;
  });
}

function drawChart(b) {
  const box = $('chart');
  const w = box.clientWidth;
  const h = box.clientHeight;
  if (!w) return;
  const m = { l: 46, r: w < 600 ? 14 : 120, t: 10, b: 44 };
  const end = b.minutes[b.minutes.length - 1];
  const x = (v) => m.l + (v / end) * (w - m.l - m.r);
  const y = (v) => h - m.b - v * (h - m.t - m.b);
  const path = (a) => a.map((v, i) => `${i ? 'L' : 'M'}${x(b.minutes[i]).toFixed(1)} ${y(v).toFixed(1)}`).join('');
  const every = end > 150 ? 60 : 30;
  const ticks = Array.from({ length: Math.floor(end / every) + 1 }, (_, i) => i * every);
  const last = (a) => y(a[a.length - 1]);
  box.innerHTML = `<svg role="img" aria-label="Line chart. TRACE's line rises faster than the grid's. The table below holds the numbers.">
    ${[0, 0.25, 0.5, 0.75, 1].map((v) => `<line x1="${m.l}" x2="${w - m.r}" y1="${y(v)}" y2="${y(v)}" stroke="#2f3b3e"/><text x="${m.l - 8}" y="${y(v) + 5}" text-anchor="end">${v * 100}%</text>`).join('')}
    ${ticks.map((t) => `<text x="${x(t)}" y="${h - 20}" text-anchor="middle">${t}</text>`).join('')}
    <path d="${path(b.found_smart)}L${x(end)} ${y(0)}L${x(0)} ${y(0)}Z" fill="#ff5f1f" opacity=".1"/>
    <path d="${path(b.found_lawnmower)}" fill="none" stroke="#a9b6b8" stroke-width="3" stroke-dasharray="7 5"/>
    <path d="${path(b.found_smart)}" fill="none" stroke="#ff5f1f" stroke-width="4" stroke-linejoin="round"/>
    ${w < 600 ? '' : `<text class="end" x="${w - m.r + 10}" y="${last(b.found_smart) + 5}">TRACE plan</text><text class="end" x="${w - m.r + 10}" y="${Math.max(last(b.found_lawnmower) + 5, last(b.found_smart) + 27)}">Grid</text>`}
    <line id="cross" y1="${m.t}" y2="${h - m.b}" stroke="#fff" visibility="hidden"/></svg><div class="tip" hidden></div>`;
  const tip = box.querySelector('.tip');
  const cross = box.querySelector('#cross');
  box.onpointermove = (e) => {
    const t = Math.round(Math.max(0, Math.min(end, ((e.clientX - box.getBoundingClientRect().left - m.l) / (w - m.l - m.r)) * end)));
    const i = b.minutes.findIndex((v) => v >= t);
    cross.setAttribute('x1', x(t));
    cross.setAttribute('x2', x(t));
    cross.setAttribute('visibility', 'visible');
    tip.hidden = false;
    tip.innerHTML = `<b>${t} minutes</b>TRACE ${pct(b.found_smart[i])}, grid ${pct(b.found_lawnmower[i])}`;
    tip.style.left = `${Math.min(w - tip.offsetWidth - 4, x(t) + 12)}px`;
  };
  box.onpointerleave = () => { tip.hidden = true; cross.setAttribute('visibility', 'hidden'); };
}
