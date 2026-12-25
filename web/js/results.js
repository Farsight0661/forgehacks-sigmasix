// The batch results page. Reads web/data/benchmark.json (see docs/API.md).

import { FLIGHT, range } from './model.js';

const $ = (id) => document.getElementById(id);
const pct = (v) => `${Math.round(v * 100)}%`;
const make = (tag, text, props) => Object.assign(document.createElement(tag), { textContent: text, ...props });

const METHODS = [
  { key: 'smart', name: 'TRACE', color: '#ff5f1f', stroke: 'stroke="#ff5f1f" stroke-width="3"' },
  { key: 'expanding_square', name: 'Expanding square', color: '#f1f4f2', stroke: 'stroke="#f1f4f2" stroke-width="2"' },
  { key: 'lawnmower', name: 'Lawnmower grid', color: '#87969a', stroke: 'stroke="#87969a" stroke-width="2.5" stroke-dasharray="7 5"' },
];

export function showResults(b) {
  const main = b.setups[0];
  // The same flights scored again, with one chance only to spot someone under trees. It gives the low end of each range.
  const once = main.trees_one_chance;
  const both = (low, high, dash) => `${range(low ?? high, high, dash)}%`;
  const words = (k, of = 'found_end') => both(once?.[of][k], main[of][k], ' to ');
  const hours = b.horizon_min / 60;
  $('resTag').textContent = 'Simulated searches';
  $('resTitle').textContent = `With one drone, TRACE found ${words('smart')} of simulated lost people in ${hours} hours. An expanding square found ${words('expanding_square')}.`;
  $('resNums').replaceChildren(...[
    [b.n.toLocaleString('en-US'), `simulated people, in ${b.cases} simulated searches`],
    ...METHODS.map((m) => [both(once?.found_60_min[m.key], main.found_60_min[m.key]), `found in the first hour by ${m.key === 'smart' ? 'TRACE' : `the ${m.name.toLowerCase()}`}`]),
  ].map(([big, small]) => {
    const d = document.createElement('div');
    d.append(make('b', big), make('span', small));
    return d;
  }));
  $('resRange').hidden = !once;

  $('resHow').textContent = `We placed simulated lost people in ${b.parks.length} parks the model had never seen and searched for them with each method. An expanding square is a standard pattern that spirals out from the last place seen. The lawnmower grid sweeps the whole map. Of the searches TRACE or the square solved, the square was first in ${pct(main.slower_share_vs_expanding_square)}${once ? ', at the high end of the range' : ''}.`;
  const ends = once ? [['low', once], ['high', main]] : [['', main]];
  const points = (v) => `${v} point${Math.abs(v) === 1 ? '' : 's'}`;
  const whole = (v) => Math.round(v * 100);
  $('resLead').hidden = !once;
  if (once) {
    const lead = ends.map(([, e]) => {
      const { times_as_many_found_end: times, range95_end: [least, most] } = e.smart_vs.expanding_square;
      if (least <= 1 && most >= 1) return 'about the same number as';
      return times.toFixed(1) === '1.0' ? `slightly ${times > 1 ? 'more' : 'fewer'} than` : `${times.toFixed(1)} times as many as`;
    });
    $('resLead').textContent = `Counted the same way, TRACE finds ${lead[0]} the square at the low end, and ${lead[1]} the square at the high end.`;
  }
  $('resWhyT').textContent = ends.every(([, e]) => e.found_end.smart > e.found_end.expanding_square) ? 'Where the lead comes from' : 'What each part adds';
  $('resWhy').textContent = `We also tested our route planner without the trained model, using a simple map based only on distance. ${ends.map(([name, e]) => {
    const [square, planner, trace] = ['expanding_square', 'smart_rings', 'smart'].map((k) => whole(e.found_end[k]));
    const at = name ? `At the ${name} end, ` : '';
    if (planner < square || trace < planner) {
      const versus = (v) => (v ? `${points(Math.abs(v))} ${v > 0 ? 'ahead of' : 'behind'}` : 'level with');
      return `${at}${at ? 'the' : 'The'} planner alone is ${versus(planner - square)} the square, and the model ${trace < planner ? 'takes away' : 'adds'} ${Math.abs(trace - planner)}.`;
    }
    return `${at}TRACE is ${trace === square ? 'level with' : `${points(trace - square)} ahead of`} the square: ${planner - square} from the planner and ${trace - planner} from the model.`;
  }).join(' ')} The model's part depends on our walking rules. With people who linger on steep ground, it is ${ends.map(([name, e]) => `${points(whole(e.old_walkers.smart) - whole(e.old_walkers.smart_rings))}${name ? ` at the ${name} end` : ''}`).join(' and ')}.`;
  $('resLimits').textContent = `No real search has been tested. The model learned from the same kind of simulated walking it is tested on. In the hardest check, with people who linger on steep ground, TRACE found ${words('smart', 'old_walkers')} and the square ${words('expanding_square', 'old_walkers')}. With another change in behaviour, it was ${words('smart', 'different_behaviour')} and ${words('expanding_square', 'different_behaviour')}. The test assumes people stay put, and a camera that spots ${pct(FLIGHT.seeOpen)} of them in the open and ${pct(FLIGHT.seeTrees)} under trees on each pass. Around Bear Lake, the model keeps long-missing hikers closer in than the simulation does.`;
  $('resDrone').hidden = !once;

  const high = main.curves;
  const low = once?.curves ?? high;
  new ResizeObserver(() => drawChart(b.minutes, low, high)).observe($('chart'));

  const count = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`;
  bars($('groups'), Object.entries(b.by_hours_missing).map(([h, g]) => [count(Number(h), 'hour'), b.trees_one_chance?.by_hours_missing[h] ?? g, g]));
  // Same launch rule as the headline numbers, so only the number of drones changes.
  const fleets = b.setups.filter((s) => s.launch === main.launch);
  $('fleetFig').hidden = fleets.length < 2;
  bars($('fleets'), fleets.map((s) => [count(s.drones, 'drone'), s.trees_one_chance?.found_end ?? s.found_end, s.found_end]));

  table($('resTable'), ['Minutes since launch', ...METHODS.map((m) => m.name)],
    b.minutes.flatMap((t, i) => (t % 15 ? [] : [[t, ...METHODS.map((m) => both(low[m.key][i], high[m.key][i]))]])));
  table($('resMethods'), ['Every method tested', 'Found in 1 hour', `Found in ${hours} hours`],
    Object.entries(b.methods).map(([k, m]) => [m.label, both(once?.found_60_min[k], main.found_60_min[k]), both(once?.found_end[k], main.found_end[k])]));
}

/** One row for each [label, low share found by method, high share found by method]. */
function bars(el, rows) {
  el.replaceChildren(...rows.map(([label, low, high]) => {
    const row = make('div', '', { className: 'grp' });
    const stack = document.createElement('div');
    for (const m of METHODS) {
      const p = document.createElement('p');
      p.style.setProperty('--w', high[m.key]);
      p.style.setProperty('--low', `${(low[m.key] / high[m.key]) * 100}%`);
      p.append(make('span', `${range(low[m.key], high[m.key])}% ${m.name}`));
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

/** Each method is a band from its low curve to its high one, or a single line when they are the same. */
function drawChart(minutes, low, high) {
  const box = $('chart');
  const w = box.clientWidth;
  const h = box.clientHeight;
  if (!w) return;
  const m = { l: 46, r: w < 600 ? 14 : 150, t: 10, b: 44 };
  const end = minutes.at(-1);
  // Room above the best result, to a round number.
  const top = Math.min(1, Math.ceil(Math.max(...high.smart) * 5 + 0.2) / 5);
  const x = (v) => m.l + (v / end) * (w - m.l - m.r);
  const y = (v) => h - m.b - (v / top) * (h - m.t - m.b);
  const path = (a) => a.map((v, i) => `${i ? 'L' : 'M'}${x(minutes[i]).toFixed(1)} ${y(v).toFixed(1)}`).join('');
  const levels = Array.from({ length: Math.round(top * 5) + 1 }, (_, i) => i / 5);
  const ticks = Array.from({ length: Math.floor(end / 30) + 1 }, (_, i) => i * 30);
  box.innerHTML = `<svg role="img" aria-label="Line chart. TRACE finds the most people, then the expanding square, then the lawnmower grid. The table below holds the numbers.">
    ${levels.map((v) => `<line x1="${m.l}" x2="${w - m.r}" y1="${y(v)}" y2="${y(v)}" stroke="#2f3b3e"/><text x="${m.l - 8}" y="${y(v) + 5}" text-anchor="end">${pct(v)}</text>`).join('')}
    ${ticks.map((t) => `<text x="${x(t)}" y="${h - 20}" text-anchor="middle">${t}</text>`).join('')}
    ${[...METHODS].reverse().map((q) => `<path d="${path(high[q.key])}${[...low[q.key]].map((v, i) => [x(minutes[i]), y(v)]).reverse().map(([u, v]) => `L${u.toFixed(1)} ${v.toFixed(1)}`).join('')}Z" fill="${q.color}" opacity=".18"/>${[low, high].map((c) => `<path d="${path(c[q.key])}" fill="none" ${q.stroke} stroke-linejoin="round"/>`).join('')}`).join('')}
    ${w < 600 ? '' : METHODS.map((q) => `<text class="end" x="${w - m.r + 10}" y="${y((low[q.key].at(-1) + high[q.key].at(-1)) / 2) + 5}">${q.name}</text>`).join('')}
    <line id="cross" y1="${m.t}" y2="${h - m.b}" stroke="#fff" visibility="hidden"/></svg><div class="tip" hidden></div>`;
  const tip = box.querySelector('.tip');
  const cross = box.querySelector('#cross');
  box.onpointermove = (e) => {
    const t = Math.round(Math.max(0, Math.min(end, ((e.clientX - box.getBoundingClientRect().left - m.l) / (w - m.l - m.r)) * end)));
    const i = minutes.findIndex((v) => v >= t);
    cross.setAttribute('x1', x(t));
    cross.setAttribute('x2', x(t));
    cross.setAttribute('visibility', 'visible');
    tip.hidden = false;
    tip.replaceChildren(make('b', `${t} minutes`), ...METHODS.map((q) => make('div', `${range(low[q.key][i], high[q.key][i])}% ${q.name}`)));
    tip.style.left = `${Math.min(w - tip.offsetWidth - 4, x(t) + 12)}px`;
  };
  box.onpointerleave = () => { tip.hidden = true; cross.setAttribute('visibility', 'hidden'); };
}
