// The batch results page. Reads web/data/benchmark.json (see docs/API.md).
//
// The main picture is 100 people for each search, because pictures of whole groups are easier to
// read than curves. Everything else waits under "See the details".

import { FLIGHT, range } from './model.js';

const $ = (id) => document.getElementById(id);
const pct = (v) => `${Math.round(v * 100)}%`;
const whole = (v) => Math.round(v * 100);
const make = (tag, text, props) => Object.assign(document.createElement(tag), { textContent: text, ...props });

const METHODS = [
  { key: 'smart', name: 'TRACE', color: '#ff5f1f', stroke: 'stroke="#ff5f1f" stroke-width="4"' },
  { key: 'expanding_square', name: 'Standard spiral', color: '#f1f4f2', stroke: 'stroke="#f1f4f2" stroke-width="3"' },
  { key: 'lawnmower', name: 'Lawnmower grid', color: '#b9c5c7', stroke: 'stroke="#b9c5c7" stroke-width="2.5" stroke-dasharray="7 5"' },
];
const count = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`;
const MAIN = METHODS.slice(0, 2); // the closest two, for the small charts

/** b is the main 3-hour test. long is the same test with a 12-hour search, once there is one. */
export function showResults(b, long) {
  const high = b.setups[0];
  // The same flights scored again, with one chance only to spot someone under trees.
  const low = high.trees_one_chance;
  const views = low
    ? [
      { end: 'Low end: a second look never helps', title: 'If a second look through trees never helps', score: low, setups: b.setups.map((s) => ({ ...s, ...s.trees_one_chance })), hours: b.trees_one_chance.by_hours_missing },
      { end: 'High end: every look is a new chance', title: 'If every look through trees is a new chance', score: high, setups: b.setups, hours: b.by_hours_missing },
    ]
    : [{ title: '', score: high, setups: b.setups, hours: b.by_hours_missing }];
  const hours = b.horizon_min / 60;
  // How TRACE did against the spiral: 1 found more, -1 found fewer, 0 too close to call.
  for (const v of views) {
    const [least, most] = v.score.smart_vs.expanding_square.range95_end;
    v.gap = whole(v.score.found_end.smart) - whole(v.score.found_end.expanding_square);
    v.sign = least > 1 && v.gap > 0 ? 1 : most < 1 && v.gap < 0 ? -1 : 0;
  }

  $('resTag').textContent = `Simulated searches, one drone, ${hours} hours`;
  const signs = views.map((v) => v.sign);
  $('resTitle').textContent = signs.every((s) => s > 0) ? 'TRACE finds more lost people than a standard search'
    : signs.every((s) => s >= 0) && signs.includes(1) ? 'TRACE finds as many lost people as a standard search, or more'
      : signs.includes(1) ? 'TRACE finds more lost people only if repeat looks help' : 'TRACE did not beat a standard search';
  $('resSub').textContent = `In simulation, we flew the same drone three ways and counted who it found. Each picture is 100 simulated lost people, and the bright ones were found in ${hours} hours.`;
  $('resEarly').hidden = !!low;

  // One picture, of the high end. The low end sits right under it in words, so the best case never stands alone.
  const main = views.at(-1);
  const row = document.createElement('section');
  const head = make('div', '', { className: 'rowhead' });
  const than = main.sign ? `${Math.abs(main.gap)} ${main.sign > 0 ? 'more' : 'fewer'} than` : 'about as many as';
  head.append(make('h2', `${low ? 'At the high end, ' : ''}TRACE finds ${than} the spiral`));
  if (low) head.append(make('p', 'This counts every pass over the same trees as a new chance to spot someone.'));
  row.append(head, ...METHODS.map((m) => people(m, whole(main.score.found_end[m.key]))));
  $('resPeople').replaceChildren(row);
  $('resLow').hidden = !low;
  if (low) {
    const [trace, spiral, grid] = METHODS.map((m) => whole(low.found_end[m.key]));
    $('resLow').textContent = `At the low end, TRACE finds ${trace}, the spiral ${spiral} and the grid ${grid}. That is if a second pass over the same trees never helps. Nobody has measured which end is closer to real life.`;
  }
  // The stress test that hurts most: people who follow our first walking rules, scored at the low end.
  const worst = (low ?? high).old_walkers;
  $('resCaution').hidden = worst.smart > worst.expanding_square;
  $('resCaution').textContent = `The small ${low ? 'low-end ' : ''}lead is not certain. When we changed how the simulated people walk, TRACE found ${whole(worst.smart)} and the spiral ${whole(worst.expanding_square)}.`;
  $('resMissed').textContent = `Why are so many missed? About ${100 - whole(b.in_area_share)} of every 100 had already left the search area, trees hide people from the camera, and one drone can't cover everything in ${hours} hours.`;

  $('resLong').hidden = $('longFig').hidden = !long;
  if (long) {
    const [solo] = long.setups;
    const team = long.setups.find((s) => s.drones === 4 && s.launch === solo.launch);
    const found = (s) => METHODS.map((m) => `${range(s.trees_one_chance.found_end[m.key], s.found_end[m.key])}%`);
    const rows = [[`${hours} hours, one drone`, ...found(high)], [`${long.horizon_min / 60} hours, one drone`, ...found(solo)]];
    if (team) rows.push([`${long.horizon_min / 60} hours, four drones`, ...found(team)]);
    const swaps = long.checks.most_batteries_per_drone;
    const lead = (s) => [s.trees_one_chance, s].map((v) => Math.round((v.smart_vs.expanding_square.times_as_many_found_end - 1) * 100)).join(' to ') + '% more';
    const worst = [[solo, 'one drone'], [team, 'four']].filter(([s]) => s).map(([s, fleet]) => {
      const [trace, spiral] = ['smart', 'expanding_square'].map((k) => whole(s.trees_one_chance.old_walkers[k]));
      return trace === spiral ? `both found ${trace} with ${fleet}` : `TRACE found ${trace} of 100 and the spiral ${spiral} with ${fleet}`;
    }).join(', and ');
    $('resLongLead').textContent = `The spiral catches up a little with time. With one drone, TRACE finds ${lead(high)} people than the spiral after ${hours} hours, and ${lead(solo)} after ${long.horizon_min / 60}.${team ? ` With four drones, it finds ${lead(team)} after ${long.horizon_min / 60} hours.` : ''} In one test there was no lead at ${long.horizon_min / 60} hours. With our first walking rules, and second looks that never help, ${worst}.`;
    $('resLongNote').textContent = `The low number is if a second look through trees never helps. The high number is if every look is a new chance.${swaps ? ` Twelve hours takes up to ${swaps} charged batteries for each drone, and assumes the crew and weather last.` : ''}`;
    $('resLongTitle').textContent = `If the search goes on for ${long.horizon_min / 60} hours`;
    table($('resLongTable'), ['People found', ...METHODS.map((m) => m.name)], rows);
  }

  $('resHow').textContent = `We hid ${b.n.toLocaleString('en-US')} simulated people in ${b.cases} searches, in ${b.parks.length} parks the model had never learned from. About ${100 - whole(b.in_area_share)} of every 100 had already left the search area, so no search could find them. Every search got the same drone, batteries and launch point. The standard spiral, also called an expanding square, circles outward from the last place seen. The lawnmower grid sweeps the whole map in straight lines.${b.stay_put ? ` People still on the move at launch kept walking. ${pct(b.walked_on_during_search_share)} of all the simulated people ended the search in a different place.` : ''}`;
  const both = (k, of, from = high) => `${range(...[from.trees_one_chance ?? from, from].map((s) => s[of][k]), ' to ')} in 100`;
  const parked = b.stay_put?.setups[0];
  $('resLimits').replaceChildren(...[
    'No real search has been tested.',
    `The simulated people move by the same kind of rules the model learned from. With our first rules, which wrongly made people linger on steep ground, TRACE found ${both('smart', 'old_walkers')} and the spiral ${both('expanding_square', 'old_walkers')}.`,
    parked ? `If people stay where they were at launch, TRACE finds ${both('smart', 'found_end', parked)} and the spiral ${both('expanding_square', 'found_end', parked)}.` : 'The test assumes people stay put.',
    `The test assumes a camera that spots ${pct(FLIGHT.seeOpen)} of people in the open and ${pct(FLIGHT.seeTrees)} under trees.`,
    'Bear Lake, one of the parks, prompted a design change after we saw plans for it, so it is not fully unseen. The model also keeps long-missing hikers there closer in than the simulation does.',
  ].map((text) => make('li', text)));
  $('resDrone').hidden = !low;

  let shown = views.length - 1; // start with the end the main picture shows
  const minutes = b.minutes;
  const chart = () => {
    drawChart($('chart'), minutes, views[shown].score.curves);
    if (long) drawChart($('chartLong'), long.minutes, (shown ? long.setups[0] : long.setups[0].trees_one_chance).curves);
  };
  const details = () => {
    const v = views[shown];
    chart();
    bars($('groups'), Object.entries(v.hours).map(([h, found]) => [count(Number(h), 'hour'), found]));
    // Same launch rule as the main picture, so only the number of drones changes.
    const fleets = v.setups.filter((s) => s.launch === high.launch);
    $('fleetFig').hidden = fleets.length < 2;
    bars($('fleets'), fleets.map((s) => [count(s.drones, 'drone'), s.found_end]));
    for (const [i, el] of [...$('resWays').children].entries()) el.setAttribute('aria-pressed', i === shown);
  };
  $('resWays').hidden = !low;
  $('resWays').replaceChildren(...views.map((v, i) => make('button', v.end ?? '', { type: 'button', onclick: () => { shown = i; details(); } })));
  details();
  new ResizeObserver(chart).observe($('chart'));

  // What moving the map costs when nobody walks on, at each end.
  const lost = parked ? [parked, parked.trees_one_chance].map(({ found_end: f }) => f.smart_fixed_map - f.smart) : [];
  $('resWhy').textContent = `We also flew our route planner without the trained model, using a simple map based only on distance. ${views.map(({ title, score: { found_end: f } }) => {
    const [spiral, planner, trace] = ['expanding_square', 'smart_rings', 'smart'].map((k) => whole(f[k]));
    return `${title ? `${title}, the` : 'The'} spiral finds ${spiral} in 100, the planner alone ${planner}, and the planner with the model ${trace}.`;
  }).join(' ')} The model's part depends on our walking rules. With people who linger on steep ground, the planner alone finds ${both('smart_rings', 'old_walkers')} and the planner with the model ${both('smart', 'old_walkers')}${both('smart', 'old_walkers') === both('smart_rings', 'old_walkers') ? ', so there the model adds nothing' : ''}.${b.stay_put ? ` TRACE also moves its map on as time passes. ${views.every(({ score: { found_end: f } }) => f.smart - f.smart_fixed_map < 0.005) ? 'That matches how our simulated people move, but it did not find more of them.' : ''} Without it, TRACE finds ${both('smart_fixed_map', 'found_end')}.${lost.every((v) => v > 0 && v < 0.01) ? ' With people who stay put, moving the map finds slightly fewer, less than 1 in 100.' : ''}${long ? ' Over 12 hours with four drones, moving the map finds about 1 more in 100, but up to about 1 fewer if people stay put, so we do not count it as a gain.' : ''}` : ''}`;

  const cell = (get, k) => `${range(...[low ?? high, high].map((s) => get(s)[k]))}%`;
  $('resTableNote').hidden = !low;
  table($('resTable'), ['Minutes since launch', ...METHODS.map((m) => m.name)],
    minutes.flatMap((t, i) => (t % 15 ? [] : [[t, ...METHODS.map((m) => cell((s) => s.curves[m.key], i))]])));
  table($('resMethods'), ['Every method tested', 'Found in 1 hour', `Found in ${hours} hours`],
    Object.entries(b.methods).map(([k, m]) => [m.label, cell((s) => s.found_60_min, k), cell((s) => s.found_end, k)]));
}

/** A hundred people, with the ones who were found coloured in. */
function people(m, found) {
  const fig = make('div', '', { className: 'hundred' });
  fig.style.setProperty('--c', m.color);
  const p = document.createElement('p');
  p.append(make('span', m.name), make('b', `${found}`), make('small', 'of 100 found'));
  const crowd = make('div', '', { className: 'crowd' });
  crowd.setAttribute('aria-hidden', 'true');
  crowd.innerHTML = Array.from({ length: 100 }, (_, i) => `<svg${i < found ? ' class="on"' : ''}><use href="#person"/></svg>`).join('');
  fig.append(p, crowd);
  return fig;
}

/** One row for each [label, share found by method]. */
function bars(el, rows) {
  el.replaceChildren(...rows.map(([label, found]) => {
    const row = make('div', '', { className: 'grp' });
    const stack = document.createElement('div');
    for (const m of MAIN) {
      const p = document.createElement('p');
      p.style.setProperty('--w', found[m.key]);
      p.append(make('span', `${whole(found[m.key])} ${m.name}`));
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

function drawChart(box, minutes, curves) {
  const w = box.clientWidth;
  const h = box.clientHeight;
  if (!w) return;
  const m = { l: 34, r: w < 600 ? 108 : 170, t: 10, b: 44 };
  const end = minutes.at(-1);
  // Room above the best result, to a round number.
  const top = Math.min(1, Math.ceil(Math.max(...METHODS.map((q) => curves[q.key].at(-1))) * 5 + 0.2) / 5);
  const x = (v) => m.l + (v / end) * (w - m.l - m.r);
  const y = (v) => h - m.b - (v / top) * (h - m.t - m.b);
  const path = (a) => a.map((v, i) => `${i ? 'L' : 'M'}${x(minutes[i]).toFixed(1)} ${y(v).toFixed(1)}`).join('');
  const levels = Array.from({ length: Math.round(top * 5) + 1 }, (_, i) => i / 5);
  const step = end <= 360 ? 60 : w < 600 ? 360 : 180;
  const ticks = Array.from({ length: Math.floor(end / step) + 1 }, (_, i) => i * step);
  // Names sit at the line ends, nudged apart when the lines finish close together.
  const ends = METHODS.map((q) => ({ q, n: whole(curves[q.key].at(-1)), y: y(curves[q.key].at(-1)) })).sort((a, b) => a.y - b.y);
  for (let i = 1; i < ends.length; i++) ends[i].y = Math.max(ends[i].y, ends[i - 1].y + 20);
  const name = (q) => (w < 600 ? q.name.split(' ').at(-1) : q.name);
  box.innerHTML = `<svg role="img" aria-label="Line chart of people found over time. After ${end} minutes: ${ends.map(({ q, n }) => `${q.name} ${n} of 100`).join(', ')}.">
    ${levels.map((v) => `<line x1="${m.l}" x2="${w - m.r}" y1="${y(v)}" y2="${y(v)}" stroke="#2f3b3e"/><text x="${m.l - 8}" y="${y(v) + 5}" text-anchor="end">${whole(v)}</text>`).join('')}
    ${ticks.map((t) => `<text x="${x(t)}" y="${h - 20}" text-anchor="${t ? 'middle' : 'start'}">${!t ? 'Launch' : w < 600 ? `${t / 60} h` : count(t / 60, 'hour')}</text>`).join('')}
    ${[...METHODS].reverse().map((q) => `<path d="${path(curves[q.key])}" fill="none" ${q.stroke} stroke-linejoin="round"/>`).join('')}
    ${ends.map((e) => `<text class="end" x="${w - m.r + 10}" y="${e.y + 5}">${e.n} ${name(e.q)}</text>`).join('')}
    <line class="cross" y1="${m.t}" y2="${h - m.b}" stroke="#fff" visibility="hidden"/></svg><div class="tip" hidden></div>`;
  const tip = box.querySelector('.tip');
  const cross = box.querySelector('.cross');
  box.onpointermove = (e) => {
    const t = Math.round(Math.max(0, Math.min(end, ((e.clientX - box.getBoundingClientRect().left - m.l) / (w - m.l - m.r)) * end)));
    const i = minutes.findIndex((v) => v >= t);
    cross.setAttribute('x1', x(t));
    cross.setAttribute('x2', x(t));
    cross.setAttribute('visibility', 'visible');
    tip.hidden = false;
    tip.replaceChildren(make('b', `${t} minutes`), ...METHODS.map((q) => make('div', `${whole(curves[q.key][i])} ${q.name}`)));
    tip.style.left = `${Math.min(w - tip.offsetWidth - 4, x(t) + 12)}px`;
  };
  box.onpointerleave = () => { tip.hidden = true; cross.setAttribute('visibility', 'hidden'); };
}
