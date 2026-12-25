// The batch results page. Reads web/data/benchmark.json (see docs/API.md).

import { FLIGHT } from './model.js';

const $ = (id) => document.getElementById(id);
const pct = (v) => `${Math.round(v * 100)}%`;
const make = (tag, text, props) => Object.assign(document.createElement(tag), { textContent: text, ...props });

const METHODS = [
  { key: 'smart', name: 'TRACE', stroke: 'stroke="#ff5f1f" stroke-width="4"' },
  { key: 'expanding_square', name: 'Expanding square', stroke: 'stroke="#f1f4f2" stroke-width="2.5"' },
  { key: 'lawnmower', name: 'Lawnmower grid', stroke: 'stroke="#87969a" stroke-width="3" stroke-dasharray="7 5"' },
];

export function showResults(b) {
  const end = Object.fromEntries(Object.entries(b.methods).map(([k, m]) => [k, m.found_end]));
  const hours = b.horizon_min / 60;
  $('resTag').textContent = 'Simulated searches';
  $('resTitle').textContent = `With one drone, TRACE found ${pct(end.smart)} of simulated lost people in ${hours} hours. An expanding square found ${pct(end.expanding_square)}.`;
  $('resNums').replaceChildren(...[
    [b.n.toLocaleString('en-US'), `simulated people, in ${b.cases} simulated searches`],
    ...METHODS.map((m) => [pct(b.methods[m.key].found_60_min), `found in the first hour by ${m.key === 'smart' ? 'TRACE' : `the ${m.name.toLowerCase()}`}`]),
  ].map(([big, small]) => {
    const d = document.createElement('div');
    d.append(make('b', big), make('span', small));
    return d;
  }));

  $('resHow').textContent = `We placed simulated lost people in ${b.parks.length} parks the model had never seen and searched for them with each method. An expanding square is a standard pattern that spirals out from the last place seen. The lawnmower grid sweeps the whole map. Of the searches TRACE or the square solved, the square was first in ${pct(b.slower_share_vs_expanding_square)}.`;
  const other = b.different_behaviour;
  const old = b.setups[0].old_walkers;
  $('resWhy').textContent = `About half from the route planner and half from the trained model. An expanding square finds ${pct(end.expanding_square)}. Our planner with a simple map based only on distance finds ${pct(end.smart_rings)}. The trained model lifts that to ${pct(end.smart)}. The model's part depends on our walking rules: with people who linger on steep ground, it only lifts ${pct(old.smart_rings)} to ${pct(old.smart)}.`;
  $('resLimits').textContent = `No real search has been tested. The model learned from the same kind of simulated walking it is tested on. In the hardest check, with people who linger on steep ground, TRACE found ${pct(old.smart)} and the square ${pct(old.expanding_square)}. With another change in behaviour, it was ${pct(other.smart.found_end)} and ${pct(other.expanding_square.found_end)}. The test assumes people stay put, and a camera that spots ${pct(FLIGHT.seeOpen)} of them in the open and ${pct(FLIGHT.seeTrees)} under trees on each pass. Around Bear Lake, the model keeps long-missing hikers closer in than the simulation does.`;

  new ResizeObserver(() => drawChart(b)).observe($('chart'));

  const count = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`;
  bars($('groups'), Object.entries(b.by_hours_missing).map(([h, g]) => [count(Number(h), 'hour'), g]));
  // Same launch rule as the headline numbers, so only the number of drones changes.
  const fleets = (b.setups ?? []).filter((s) => s.launch === b.setups[0].launch);
  $('fleetFig').hidden = fleets.length < 2;
  bars($('fleets'), fleets.map((s) => [count(s.drones, 'drone'), s.found_end]));

  table($('resTable'), ['Minutes since launch', ...METHODS.map((m) => m.name)],
    b.minutes.flatMap((t, i) => (t % 15 ? [] : [[t, ...METHODS.map((m) => pct(b[`found_${m.key}`][i]))]])));
  table($('resMethods'), ['Every method tested', 'Found in 1 hour', `Found in ${hours} hours`],
    Object.values(b.methods).map((m) => [m.label, pct(m.found_60_min), pct(m.found_end)]));
}

/** One row for each [label, share found by method]. */
function bars(el, rows) {
  el.replaceChildren(...rows.map(([label, found]) => {
    const row = make('div', '', { className: 'grp' });
    const stack = document.createElement('div');
    for (const m of METHODS) {
      const p = document.createElement('p');
      p.style.setProperty('--w', found[m.key]);
      p.append(make('span', `${pct(found[m.key])} ${m.name}`));
      stack.append(p);
    }
    row.append(make('b', label), stack);
    return row;
  }));
}

function table(el, head, rows) {
  el.replaceChildren();
  const top = el.createTHead().insertRow();
  for (const h of head) top.append(make('th', h, { scope: 'col' }));
  const body = el.createTBody();
  for (const cells of rows) {
    const r = body.insertRow();
    for (const v of cells) r.insertCell().textContent = v;
  }
}

function drawChart(b) {
  const box = $('chart');
  const w = box.clientWidth;
  const h = box.clientHeight;
  if (!w) return;
  const m = { l: 46, r: w < 600 ? 14 : 150, t: 10, b: 44 };
  const end = b.minutes[b.minutes.length - 1];
  // Room above the best result, to a round number.
  const top = Math.min(1, Math.ceil(Math.max(...b.found_smart) * 5 + 0.2) / 5);
  const x = (v) => m.l + (v / end) * (w - m.l - m.r);
  const y = (v) => h - m.b - (v / top) * (h - m.t - m.b);
  const curve = (k) => b[`found_${k}`];
  const path = (a) => a.map((v, i) => `${i ? 'L' : 'M'}${x(b.minutes[i]).toFixed(1)} ${y(v).toFixed(1)}`).join('');
  const levels = Array.from({ length: Math.round(top * 5) + 1 }, (_, i) => i / 5);
  const ticks = Array.from({ length: Math.floor(end / 30) + 1 }, (_, i) => i * 30);
  box.innerHTML = `<svg role="img" aria-label="Line chart. TRACE finds the most people, then the expanding square, then the lawnmower grid. The table below holds the numbers.">
    ${levels.map((v) => `<line x1="${m.l}" x2="${w - m.r}" y1="${y(v)}" y2="${y(v)}" stroke="#2f3b3e"/><text x="${m.l - 8}" y="${y(v) + 5}" text-anchor="end">${pct(v)}</text>`).join('')}
    ${ticks.map((t) => `<text x="${x(t)}" y="${h - 20}" text-anchor="middle">${t}</text>`).join('')}
    ${[...METHODS].reverse().map((q) => `<path d="${path(curve(q.key))}" fill="none" ${q.stroke} stroke-linejoin="round"/>`).join('')}
    ${w < 600 ? '' : METHODS.map((q) => `<text class="end" x="${w - m.r + 10}" y="${y(curve(q.key).at(-1)) + 5}">${q.name}</text>`).join('')}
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
    tip.replaceChildren(make('b', `${t} minutes`), ...METHODS.map((q) => make('div', `${pct(curve(q.key)[i])} ${q.name}`)));
    tip.style.left = `${Math.min(w - tip.offsetWidth - 4, x(t) + 12)}px`;
  };
  box.onpointerleave = () => { tip.hidden = true; cross.setAttribute('visibility', 'hidden'); };
}
