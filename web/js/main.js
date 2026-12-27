import { Scene } from './scene.js';
import { drawFlat } from './flat.js';
import { showResults } from './results.js';
import { missionFiles, save, zip } from './mission.js';
import { Pace } from './pace.js';
import { setUpPlaces } from './places.js';
import { fromLonLat, loadForest, noteServer, openShelf, requestPlan, savedPlan, setServer, shelfSize, toLonLat, usingServer } from './backend.js';
import { SUBJECTS, areaForHalf, drawPerson, droneAt, foundAt, inRing, pickExample, planLocally, predict, prepareTerrain, random, rangeAt, shareAt } from './model.js';

const $ = (id) => document.getElementById(id);
const phone = matchMedia('(max-width: 900px)');
const still = matchMedia('(prefers-reduced-motion: reduce)');
// Why the chances are ranges. Nobody has measured which end is closer to the truth.
const RANGE = 'The low number is if a second look through trees never helps. The high number is if every look is a new chance.';
const VIEWS = ['home', 'plan', 'compare', 'results'];
const NAMED = ['Bear Lake', 'Emerald Lake', 'Bierstadt Lake', 'Mills Lake', 'The Loch', 'Sprague Lake', 'Fern Lake', 'Cub Lake', 'Odessa Lake', 'Dream Lake', 'Lake Haiyaha', 'Nymph Lake', 'Sky Pond', 'Spruce Lake', 'Two Rivers Lake'];

const answer = await fetch('data/terrain.json');
noteServer(answer);
const bear = prepareTerrain(await answer.json()); // Bear Lake, which the landing page always shows
await loadForest(bear).catch((e) => console.warn('No woods map:', e.message));
await openShelf(bear).catch((e) => console.warn('No saved plans:', e.message));
const usual = (t) => ({ lastSeen: t.last_seen, home: t.home, subject: 'hiker', hours: 3, drones: 1, battery: 25 });
bear.saved = await savedPlan(bear, usual(bear));

const middle = ({ ring }) => [0, 1].map((k) => ring.reduce((s, q) => s + q[k], 0) / ring.length);
const size = ({ ring }) => Math.abs(ring.reduce((s, [x, y], i) => { const [u, v] = ring[(i + 1) % ring.length]; return s + x * v - u * y; }, 0) / 2);
/** Lakes worth a label: chosen by hand at Bear Lake, elsewhere the biggest ones with names. */
function labelled(t) {
  const names = t === bear ? NAMED : [...new Set(t.lakes.filter((l) => l.name && inRing(l.ring, ...middle(l))).sort((a, b) => size(b) - size(a)).map((l) => l.name))].slice(0, 14);
  return names.map((name) => {
    const l = t.lakes.find((k) => k.name === name);
    const [x, y] = l ? middle(l) : [];
    return l && { name, x, y };
  }).filter(Boolean);
}
let terrain = bear; // the map on screen
let lakes = labelled(bear);

const state = {
  view: '', place: bear, // the map being planned on
  lastSeen: [...terrain.last_seen], home: [...terrain.home],
  plan: null,        // the newest plan, for Plan and Compare
  hero: null,        // the landing page's own demo plan
  rival: 'square',   // what Compare shows beside TRACE: 'square', or 'lawn' for the lawnmower
  person: null, seed: 11, time: 0, playing: false, heat: null,
};

const RIVALS = { lawn: { name: 'Lawnmower grid', short: 'grid' }, square: { name: 'Standard spiral', short: 'spiral' } };
const rivalKey = () => (state.plan?.[state.rival] ? state.rival : 'lawn');
/** This plan's chances for the person Compare draws, who never moves. Plan's own chances let them walk on. */
const parked = (plan) => ({ ...plan, ...plan.parked });
const rival = () => state.plan[rivalKey()];

let scene = null;
try {
  scene = new Scene($('map'), terrain);
} catch (e) {
  console.warn('3D map unavailable:', e.message);
  $('noweb').hidden = false;
}
$('credit').textContent = terrain.credit;
$('loading').remove();

/* ---------- the form ---------- */

const form = $('form');
const read = () => ({
  lastSeen: state.lastSeen, home: state.home, subject: form.elements.subject.value,
  hours: Number($('hours').value), drones: Number(form.elements.drones.value), battery: Number($('battery').value),
});
const hoursText = (h) => (h === 0.5 ? '30 minutes' : h === 1 ? '1 hour' : `${h} hours`);

function problem(text, action) {
  const p = $('problem');
  p.hidden = !text;
  p.textContent = text ?? '';
  if (action) {
    const b = Object.assign(document.createElement('button'), { type: 'button', className: 'text', textContent: action.label, onclick: action.run });
    p.append(document.createElement('br'), b);
  }
}

/** Redraw the likelihood map as soon as any answer changes. */
async function preview() {
  const r = read();
  $('hours').style.setProperty('--at', `${((r.hours - 0.5) / 11.5) * 100}%`);
  $('hoursOut').textContent = hoursText(r.hours);
  const asked = (state.asked = {});
  const here = state.place;
  const trained = await savedPlan(here, r);
  if (state.asked !== asked) return; // the answers changed again while this loaded
  state.heat = trained?.heat ?? predict(here, r);
  state.guess = !trained;
  const half = areaForHalf(state.heat);
  const size = half && `${half.toFixed(1)} km²`;
  $('areaOut').textContent = half == null ? 'They may have left this map. More than half of simulated people like this do.'
    : trained ? `The trained model expects half of people like this within about ${size}.`
    : `Quick estimate: half of people like this end up within ${size}.${usingServer() || shelfSize(here) < 2 ? '' : ' Plans from the trained model are saved here for the starting point, 1 drone, and 1, 3 or 6 hours.'}`;
  showGuess();
  if (state.view === 'plan' && !state.plan) scene?.setHeat(state.heat, r.lastSeen);
}
const showGuess = () => { $('guess').hidden = !(state.view === 'plan' && !state.plan && state.guess); };

function showPoint() {
  const [lon, lat] = toLonLat(state.place, ...state.lastSeen);
  $('lat').value = lat.toFixed(5);
  $('lon').value = lon.toFixed(5);
  $('lat').removeAttribute('aria-invalid');
  $('lon').removeAttribute('aria-invalid');
}

let movingHome = false;
function pickHome(on) {
  movingHome = on;
  $('moveHome').setAttribute('aria-pressed', on);
  $('moveHome').textContent = on ? 'Cancel' : 'Move launch point';
  $('where').textContent = on ? 'Click the map where the drones take off.' : 'Click the map to move it.';
}
$('moveHome').onclick = () => pickHome(!movingHome);

function moveLastSeen(x, y) {
  const lake = terrain.lakeAt(x, y);
  if (lake) return problem(`That point is in ${lake.name ?? 'a lake'}. Pick a spot on land.`);
  problem();
  if (movingHome) {
    state.home = [x, y];
    return pickHome(false);
  }
  state.lastSeen = [x, y];
  showPoint();
  preview();
}

/** Check the typed coordinates. Returns true when they are a usable spot, and moves the pin there. */
function checkPoint(focus) {
  const bad = (id, text) => {
    $(id).setAttribute('aria-invalid', 'true');
    problem(text);
    if (focus) $(id).focus();
    return false;
  };
  $('lat').removeAttribute('aria-invalid');
  $('lon').removeAttribute('aria-invalid');
  // A little inside the map's edges, which are slightly slanted.
  const { nw, ne, sw, se } = state.place.corners;
  const inside = (a, b) => [Math.ceil((a + 0.0015) * 1000) / 1000, Math.floor((b - 0.0015) * 1000) / 1000];
  const limits = [['lat', 'latitude', ...inside(Math.max(sw[1], se[1]), Math.min(nw[1], ne[1]))], ['lon', 'longitude', ...inside(Math.max(nw[0], sw[0]), Math.min(ne[0], se[0]))]];
  for (const [id, name, low, high] of limits) {
    const text = $(id).value.trim();
    if (!text) return bad(id, `Type the ${name} of the last place seen, or click the map.`);
    const v = Number(text);
    if (Number.isNaN(v)) return bad(id, `The ${name} should be a number, such as ${((low + high) / 2).toFixed(5)}.`);
    if (v < low || v > high) return bad(id, `That ${name} is off this map. Use a number from ${low} to ${high}, or change the place above.`);
  }
  const at = fromLonLat(terrain, Number($('lon').value), Number($('lat').value));
  const lake = terrain.lakeAt(...at);
  if (lake) return bad('lat', `That point is in ${lake.name ?? 'a lake'}. Pick a spot on land.`);
  problem();
  if (Math.hypot(at[0] - state.lastSeen[0], at[1] - state.lastSeen[1]) > 3) {
    state.lastSeen = at;
    preview();
  }
  return true;
}
for (const id of ['lat', 'lon']) $(id).addEventListener('change', () => { pickHome(false); checkPoint(false); });
form.addEventListener('input', (e) => { if (!['lat', 'lon'].includes(e.target.id)) preview(); });

const wait = (ms) => new Promise((r) => setTimeout(r, still.matches ? 0 : ms));

async function plan(e) {
  e?.preventDefault();
  if (!checkPoint(true)) return;
  const r = read();
  if (!(r.battery >= 10 && r.battery <= 60)) {
    $('battery').setAttribute('aria-invalid', 'true');
    $('battery').focus();
    return problem('Battery time must be from 10 to 60 minutes.');
  }
  $('battery').removeAttribute('aria-invalid');
  problem();
  const button = $('planBtn');
  button.disabled = true;
  button.textContent = 'Planning';
  const say = (t) => { $('busy').hidden = false; $('busy').lastElementChild.textContent = t; };
  try {
    say('Scoring the ground');
    scene?.setHeat(state.heat, r.lastSeen, { sweep: !still.matches });
    await wait(700);
    say(r.drones > 1 ? `Planning ${r.drones} flights` : 'Planning the flight');
    const here = state.place;
    const [answer] = await Promise.all([requestPlan(here, r), wait(700)]);
    if (here !== state.place) return; // they moved to another place meanwhile
    use(answer);
    state.borrowed = false;
    showDone();
    play(!still.matches);
    if (phone.matches) scrollTo({ top: 0, behavior: 'smooth' });
  } catch (err) {
    console.warn(err);
    if (err.refused) problem(`The planner can't plan this: ${err.message}.`);
    else problem('The planner did not answer. Check that the TRACE server is still running, then try again.', {
      label: 'Use the preview planner instead', run: () => { setServer(false); plan(); },
    });
  } finally {
    $('busy').hidden = true;
    button.disabled = false;
    button.textContent = 'Plan drone flights';
  }
}
form.addEventListener('submit', plan);

/** Make a plan the current one everywhere. */
function use(answer) {
  state.plan = answer;
  $('chip').hidden = answer.source !== 'sample';
  state.time = still.matches ? 20 : 0;
  state.only = null;
  example();
  load();
}

/** Compare's opening person, and the odds that go with this pair of plans. */
// The lawnmower view shows the whole map, so its person has to be further off to keep the pins apart.
function example() {
  Object.assign(state, pickExample(state.plan, rival(), random(2026), rivalKey() === 'lawn' ? 1500 : 800));
  state.typical = true;
}

function newPerson() {
  state.typical = false;
  const p = state.plan;
  const rnd = random(state.seed++);
  // Any draw is allowed, including ones the other flight finds first. Only people neither flight finds are redrawn.
  for (let k = 0; k < 40; k++) {
    state.person = drawPerson(p.heat, rnd);
    if (foundAt(p.smart, state.person) != null || foundAt(rival(), state.person) != null) break;
  }
}

function showDone() {
  const { request: r, smart, box } = state.plan;
  document.body.toggleAttribute('data-done', true);
  form.hidden = true;
  $('done').hidden = false;
  $('doneTitle').textContent = r.drones > 1 ? `${r.drones} drone flights ready` : 'Drone flight ready';
  $('recap').textContent = `${SUBJECTS[r.subject].label}, missing ${hoursText(r.hours)}, ${state.place.short ?? 'Bear Lake'}.`;
  const real = smart.stats;
  const facts = real ? [
    [state.place.untested ? `The model's own guess at the chance found in ${hoursText(state.plan.horizon / 60)}. Untested here` : `Chance found in ${hoursText(state.plan.horizon / 60)}`, rangeAt(smart, state.plan.horizon)],
    ['Batteries used', real.batteries],
    ['Height above ground', `${Math.round(real.min_clearance_m)}–${Math.round(real.max_height_above_ground_m)} m`],
  ] : [
    ['Likelihood checked in 30 min', `${Math.round(shareAt(smart, 30) * 100)}%`],
    ['Whole box searched in', `${Math.round(smart.end)} min`],
    ['Search box area', `${(((box.x1 - box.x0) * (box.y1 - box.y0)) / 1e6).toFixed(1)} km²`],
    ['Height above ground', 'About 100 m'],
  ];
  $('facts').replaceChildren(...facts.map(([k, v]) => {
    const d = document.createElement('div');
    d.append(Object.assign(document.createElement('dt'), { textContent: k }), Object.assign(document.createElement('dd'), { textContent: v }));
    return d;
  }));
  $('fleetList').innerHTML = smart.routes.map((_, i) => `<li><button type="button" aria-pressed="false"><svg aria-hidden="true"><use href="#quad"/></svg><span>Drone ${i + 1}</span><small></small><i></i></button></li>`).join('');
  $('fleetHint').hidden = smart.routes.length < 2;
  [...$('fleetList').children].forEach((li, i) => {
    li.firstChild.onclick = () => { state.only = state.only === i ? null : i; showOnly(state.only); };
    li.onpointerenter = () => showOnly(i);
    li.onpointerleave = () => showOnly(state.only);
  });
  $('source').textContent = state.plan.source === 'sample' ? 'Sample plan from the simple preview model in this page, not the trained one.' : `Planned with the trained model. The chances are right only if its map is right.${smart.parked ? ' They allow for the person walking on during the search.' : ''}${smart.byMinuteLow ? ` ${RANGE}` : ''}${state.place.note ? ` ${state.place.note}` : ''}`;
  $('doneTitle').focus({ preventScroll: true });
}

/** Show one drone's route alone, or all of them. */
function showOnly(i) {
  if (scene) scene.views[0].only = i;
  [...$('fleetList').children].forEach((li, k) => li.firstChild.setAttribute('aria-pressed', state.only === k));
}

function clearPlan() {
  state.borrowed = false;
  document.body.removeAttribute('data-done');
  state.plan = null;
  $('done').hidden = true;
  form.hidden = false;
}
$('change').onclick = () => {
  clearPlan();
  play(false);
  load();
  $('lat').focus({ preventScroll: true });
};

/* ---------- saving mission files ---------- */

const BEFORE = $('beforeText').textContent;
$('exportBtn').onclick = () => {
  const high = state.plan.smart.stats?.max_height_above_ground_m;
  $('beforeText').textContent = state.place === bear ? BEFORE : `Take off from the launch point on the map, because every height is measured from there. The files are made for QGroundControl and PX4 drones, but not yet tested in the app or on a real drone. ${high ? `This plan goes up to ${Math.round(high)} metres above the ground. ` : ''}The US and many other countries normally cap drones at about 120. Check the local rules first. Many parks do not allow drones without permission.`;
  const files = missionFiles(state.place, state.plan.smart, state.plan.request.home);
  $('fileNote').textContent = '';
  $('fileList').replaceChildren(...files.map((f) => {
    const li = document.createElement('li');
    const text = document.createElement('span');
    text.append(f.label, Object.assign(document.createElement('small'), { textContent: f.detail }));
    const b = Object.assign(document.createElement('button'), { type: 'button', className: 'quiet', textContent: 'Save' });
    b.setAttribute('aria-label', `Save ${f.label}`);
    b.onclick = async () => {
      try { await save(f.name, f.text); $('fileNote').textContent = `Saved ${f.name}`; } catch { $('fileNote').textContent = `${f.name} was not saved.`; }
    };
    li.append(text, b);
    return li;
  }));
  $('saveAll').textContent = `Save all ${files.length} as a zip`;
  $('saveAll').onclick = async () => {
    try { await save('trace_mission.zip', zip(files)); $('fileNote').textContent = 'Saved trace_mission.zip'; } catch { $('fileNote').textContent = 'The zip was not saved.'; }
  };
  $('files').showModal();
};

/* ---------- playback ---------- */

function play(on) {
  state.playing = on;
  $('play').toggleAttribute('data-on', on);
  $('play').setAttribute('aria-label', on ? 'Pause' : 'Play');
}
const finish = () => (state.view === 'compare' ? Math.min(compareEnd() + 6, Math.max(state.plan.smart.end, rival().end)) : state.plan.smart.end);
const compareEnd = () => Math.max(foundAt(state.plan.smart, state.person) ?? state.plan.smart.end, foundAt(rival(), state.person) ?? rival().end);

$('play').onclick = () => {
  if (!state.playing && state.time >= finish() - 0.01) state.time = 0;
  play(!state.playing);
};
$('scrub').oninput = () => { state.time = Number($('scrub').value); };
$('again').onclick = () => { newPerson(); aim(0.8); state.time = still.matches ? compareEnd() + 1 : 0; drawCurve(); play(!still.matches); };

/** The scrub bar's backdrop: chance found so far, with battery swaps marked. */
function drawCurve() {
  const svg = $('curve');
  if (!state.plan || !svg.clientWidth) return;
  const w = svg.clientWidth;
  const h = svg.clientHeight;
  const end = finish();
  $('scrub').max = end;
  const line = (p, curve) => Array.from({ length: 121 }, (_, i) => `${((i / 120) * w).toFixed(1)} ${(h - 14 - shareAt(p, (end * i) / 120, curve) * (h - 20)).toFixed(1)}`).join('L');
  const compare = state.view === 'compare';
  const smart = compare ? parked(state.plan.smart) : state.plan.smart;
  const step = [5, 10, 15, 30, 60].find((s) => (end / s) * 62 < w) ?? 60;
  svg.innerHTML = `
    <path d="M0 ${h - 14}L${line(smart, smart.byMinuteLow)}L${w} ${h - 14}Z" fill="#7fe9d6" opacity=".28"/>
    <path d="M${line(smart)}" fill="none" stroke="#7fe9d6" stroke-width="2"/>
    ${smart.byMinuteLow ? `<path d="M${line(smart, smart.byMinuteLow)}" fill="none" stroke="#7fe9d6" stroke-width="1"/>` : ''}
    ${compare ? `<path d="M${line(parked(rival()))}" fill="none" stroke="#a9b6b8" stroke-width="2" stroke-dasharray="5 4"/>` : state.plan.smart.routes.flatMap((r) => r.swaps).map((s) => `<rect x="${(s.from / end) * w}" y="${h - 14}" width="${Math.max(3, ((s.to - s.from) / end) * w)}" height="4" fill="#ffd23f"/>`).join('')}
    ${Array.from({ length: Math.floor(end / step) + 1 }, (_, i) => i * step).filter((m) => m && (m / end) * w < w - 24).map((m) => `<text x="${(m / end) * w}" y="${h - 1}" fill="#b4c0c1" font-size="11.5" text-anchor="middle">${m}</text>`).join('')}`;
}

function readouts() {
  const t = state.time;
  if (state.plan && (state.view === 'plan' || state.view === 'compare')) {
    $('nowT').textContent = `${Math.floor(t)} min`;
    $('scrub').value = t;
    $('scrub').setAttribute('aria-valuetext', `${Math.floor(t)} minutes`);
  }
  if (state.view === 'plan' && state.plan) {
    $('nowP').textContent = `${rangeAt(state.plan.smart, t)} ${state.plan.smart.stats ? 'chance found by now' : 'of likelihood checked'}`;
    [...$('fleetList').children].forEach((li, i) => {
      const at = droneAt(state.plan.smart.routes[i], t, state.plan.request.battery);
      li.querySelector('small').textContent = at.state === 'flying' ? `Battery ${Math.round(at.battery * 100)}%` : at.state === 'swapping' ? 'Swapping battery' : 'Landed';
      li.querySelector('i').style.setProperty('--at', `${at.battery * 100}%`);
    });
  }
  if (state.view === 'compare' && state.plan) {
    $('nowP').textContent = state.typical ? 'Example person' : 'Random person';
    const a = foundAt(state.plan.smart, state.person);
    const b = foundAt(rival(), state.person);
    const { short } = RIVALS[rivalKey()];
    const show = (el, found, plan) => {
      const hit = found != null && t >= found;
      const over = !hit && t >= plan.end;
      el.toggleAttribute('data-found', hit);
      el.querySelector('.clock').textContent = `${Math.floor(hit ? found : t)} min`;
      el.querySelector('.state').textContent = hit ? 'Person found' : over ? (phone.matches ? 'Not found' : 'Search ended, not found') : 'Still searching';
    };
    show($('sideA'), a, state.plan.smart);
    show($('sideB'), b, rival());
    const first = Math.min(a ?? Infinity, b ?? Infinity);
    let text = '';
    if (t >= first) {
      const both = a != null && b != null && t >= Math.max(a, b);
      const gap = Math.floor(b) - Math.floor(a);
      if (both) text = gap > 0 ? `TRACE found them ${gap} min sooner` : gap < 0 ? `The ${short} found them ${-gap} min sooner this time` : 'Both found them in the same minute';
      else text = a === first ? `TRACE found them first. The ${short} is still searching, ${Math.floor(t) - Math.floor(a)} min behind` : `The ${short} found them first this time. TRACE is still searching, ${Math.floor(t) - Math.floor(b)} min behind`;
      if (t >= compareEnd() && !both) text = a === first ? 'Only TRACE found them' : `Only the ${short} found them`;
    }
    if ($('verdict').textContent !== text) $('verdict').textContent = text;
    const spoken = text.split('. ')[0]; // screen readers hear each change once, not every minute
    if ($('said').textContent !== spoken) $('said').textContent = spoken;
  }
}

/* ---------- what the 3D map shows on each screen ---------- */

const landscape = () => scene.w / scene.h;

function load() {
  if (!scene) return;
  const v = state.view;
  if (v === 'home') {
    clearSecond();
    scene.views[0].only = null;
    scene.views[0].rect = [0, 0, 1, 1];
    scene.setHeat(state.hero.heat, state.hero.request.lastSeen, { instant: true });
    scene.setPlan(0, state.hero.smart);
    scene.setBox(null);
    scene.views[0].droneSize = 46;
    Object.assign(scene.views[0], { next: 0.01, sparse: true, tail: 4, glide: 0.3 });
  }
  if (v === 'plan') {
    clearSecond();
    Object.assign(scene.views[0], { next: 10, sparse: false, tail: undefined, shown: 1 });
    scene.views[0].rect = [0, 0, 1, 1];
    scene.views[0].droneSize = phone.matches ? 40 : 54;
    scene.setPlan(0, state.plan?.smart ?? null);
    scene.views[0].only = state.plan ? state.only : null;
    scene.setHeat(state.plan?.heat ?? state.heat, state.plan?.request.lastSeen ?? state.lastSeen);
    scene.setBox(state.plan?.smart.stats ? null : state.plan?.box ?? null);
    showGuess();
  }
  if (v === 'compare') {
    scene.setHeat(state.plan.heat, state.plan.request.lastSeen);
    // Drawn on the ground here, so a line that misses someone looks like a miss.
    scene.setPlan(0, state.plan.smart, { alt: 22 });
    scene.setPlan(1, rival(), { alt: 22 });
    scene.views[0].only = null;
    const tall = phone.matches;
    // On a phone each map has its status above it, with the odds (58) and the search switch (44) between them. See trace.css.
    const [h, bar] = [scene.h, 40];
    const each = (h - 2 * bar - 58 - 44) / 2;
    scene.views[0].rect = tall ? [0, bar / h, 1, each / h] : [0, 0, 0.5, 1];
    scene.views[1].rect = tall ? [0, 1 - each / h, 1, each / h] : [0.5, 0, 0.5, 1];
    for (const k of scene.views) Object.assign(k, { droneSize: tall ? 34 : 48, next: 5, sparse: false, tail: undefined, shown: 1 });
    scene.setBox(state.plan.smart.stats ? null : state.plan.box);
  }
  $('player').hidden = !(state.plan && (v === 'plan' || v === 'compare'));
  $('again').hidden = v !== 'compare';
  if (state.plan) showRival();
  drawCurve();
}

/** Say which search pattern is on the right, and offer the other when there is one. */
function showRival() {
  const key = rivalKey();
  const { alone, both, other, lead } = state.odds;
  const [a, b, o] = [alone, both, other].map((v) => Math.round(v * 100));
  const { short } = RIVALS[key];
  // With few people found by both, the time between them is mostly chance, so leave it out.
  const speed = b < 10 ? '' : Math.abs(lead) < 1 ? ' (about equally fast)' : ` (${lead > 0 ? 'TRACE' : `the ${short}`} typically ${Math.round(Math.abs(lead))} min sooner)`;
  $('assume').textContent = `Of 100 simulated people here, only TRACE finds ${a}, only the ${short} finds ${o}, both find ${b}${speed}, and neither finds ${100 - a - b - o}.`;
  const { horizon } = state.plan;
  const [smart, second] = [state.plan.smart, rival()].map(parked);
  if (smart.byMinuteLow) {
    const [low, lowOther] = [smart, second].map((p) => Math.round(shareAt(p, horizon, p.byMinuteLow) * 100));
    const gap = low - lowOther;
    const lows = Math.abs(gap) < 2 ? 'they are about level' : `${gap > 0 ? 'TRACE' : `the ${short}`} finds ${Math.abs(gap)} more`;
    $('assume').textContent = `Of 100 simulated people ${smart.parked ? 'who stay put ' : ''}here, TRACE finds ${rangeAt(smart, horizon).slice(0, -1)}, the ${short} ${rangeAt(second, horizon).slice(0, -1)}. This replay shows the high number. At the low number, ${lows}.`;
  }
  if (state.place.untested) $('assume').textContent += ' TRACE is untested here.';
  $('sideB').querySelector('h2').textContent = RIVALS[key].name;
  $('rivals').hidden = !state.plan.square || !state.plan.lawn;
  for (const b of $('rivals').children) b.setAttribute('aria-pressed', b.dataset.rival === key);
}
for (const b of $('rivals').children) {
  b.onclick = () => {
    state.rival = b.dataset.rival;
    example();
    state.time = still.matches ? compareEnd() + 1 : 0;
    load();
    aim(0.8);
    play(!still.matches);
  };
}

function clearSecond() {
  if (scene.views[1]) {
    scene.setPlan(1, null);
    scene.views.length = 1;
  }
}

/** The rectangle that holds these flights, with some margin. With a person, only up to when each finds them. */
function flown(plans, person) {
  const points = plans.flatMap((p) => {
    const until = (person && foundAt(p, person)) ?? Infinity;
    return p.routes.flatMap((r) => r.points.filter((q) => q.t <= until));
  });
  if (person) points.push(person);
  const [xs, ys] = [points.map((q) => q.x), points.map((q) => q.y)];
  const edge = 400;
  return { x0: Math.min(...xs) - edge, x1: Math.max(...xs) + edge, y0: Math.min(...ys) - edge, y1: Math.max(...ys) + edge };
}

function aim(seconds) {
  if (!scene) return;
  const [x, y] = state.plan?.request.lastSeen ?? state.lastSeen;
  if (still.matches) seconds = 0;
  const box = state.plan?.smart.stats ? state.view === 'compare' ? flown([state.plan.smart, rival()], state.person) : flown([state.plan.smart]) : state.plan?.box;
  const size = box ? Math.max(box.x1 - box.x0, box.y1 - box.y0) : 4600;
  const cx = box ? (box.x0 + box.x1) / 2 : x;
  const cy = box ? (box.y0 + box.y1) / 2 : y;
  if (state.view === 'home') scene.look({ x: x - 250, y: y - 100, distance: phone.matches ? 7600 : 5600, tilt: 1.02, heading: 0.55, seconds, shift: phone.matches ? [0, -0.2] : [0.19, 0.03] });
  if (state.view === 'plan') scene.look({ x: cx, y: cy, distance: Math.min(13500, size * (phone.matches ? 2.3 : 2.0) * Math.max(1, 1.25 / landscape())), tilt: 0.62, heading: 0.25, seconds, shift: phone.matches ? [0, 0] : [180 / scene.w, -0.03] });
  if (state.view === 'compare') {
    // Never pull back past the edges of the map, and slide it so no empty ground shows.
    const pane = scene.rect(scene.views[0]);
    const half = Math.tan((scene.camera.fov * Math.PI) / 360);
    const wide = pane.w / pane.h;
    const reach = Math.min(terrain.width, terrain.height) * 0.48;
    const distance = Math.min(size * (phone.matches ? 2.2 : 2.3), (reach / half) * Math.max(1, 1 / wide));
    const within = (v, span, seen) => (seen * 2 >= span ? span / 2 : Math.max(seen, Math.min(span - seen, v)));
    const seen = distance * half;
    // When the whole map shows, leave room below it so a drone on the last row is in view.
    const down = size > 6000 ? (phone.matches ? -0.04 : -0.1) : phone.matches ? 0.1 : 0;
    scene.look({ x: within(cx, terrain.width, seen * wide), y: within(cy, terrain.height, seen), distance, tilt: 0.16, heading: 0, seconds, shift: [0, down] });
  }
}

function go(name = location.hash.slice(1)) {
  const want = VIEWS.includes(name) ? name : 'home';
  if (want === state.view) return;
  const first = !state.view;
  state.view = want;
  document.body.dataset.view = want;
  for (const v of VIEWS) $(`v-${v}`).hidden = v !== want;
  for (const a of document.querySelectorAll('.bar nav a')) {
    if (a.hash === `#${want}`) a.setAttribute('aria-current', 'page');
    else a.removeAttribute('aria-current');
  }
  document.title = { home: 'TRACE drone search planner', plan: 'Plan a search, TRACE', compare: 'Compare, TRACE', results: 'Results, TRACE' }[want];
  scrollTo(0, 0);
  if (want !== 'results') show(want === 'home' ? bear : state.place);
  if (want === 'compare' && !state.plan) {
    use(terrain.saved ?? planLocally(terrain, read()));
    state.borrowed = true; // made for this screen only, so the planner still opens on its form
  }
  if (want === 'plan' && state.borrowed) clearPlan();
  if (want === 'plan') preview();
  if (want === 'compare') state.time = still.matches ? compareEnd() + 1 : 0;
  $('speed').value = want === 'compare' ? '5' : '1';
  scene?.resize();
  load();
  aim(first ? 0 : 1.5);
  play((want === 'compare' || (want === 'plan' && !!state.plan)) && !still.matches);
  if (want === 'home') drawHome();
  if (scene) scene.controls.enabled = want === 'plan' || want === 'compare';
}
addEventListener('hashchange', () => go());
// Switch screens on the click itself, so this works even where the page address cannot change.
document.addEventListener('click', (e) => {
  const name = e.target.closest?.('a[href^="#"]')?.hash.slice(1);
  if (!VIEWS.includes(name) || e.ctrlKey || e.metaKey || e.shiftKey) return;
  e.preventDefault();
  go(name);
  try { if (location.hash !== `#${name}`) location.hash = name; } catch { /* the screen has already changed */ }
});

/* ---------- choosing a place ---------- */

/** Put a place's map on screen. load() and aim() then fill it in. */
function show(t) {
  if (t === terrain) return;
  terrain = t;
  lakes = labelled(t);
  scene?.setTerrain(t);
  $('map').setAttribute('aria-label', `3D map of ${t.short ?? 'Bear Lake'}. Drag to turn, scroll to zoom, click to set a point. Coordinates can also be typed in the panel.`);
}

setUpPlaces({
  bear, current: () => state.place, canDownload: usingServer,
  /** A map file as the page uses it, with its saved plans when it has some. */
  async prepare(json, { short, where, note, untested, plans }) {
    const t = Object.assign(prepareTerrain(json), { short, where, note, untested });
    await loadForest(t);
    if (plans) await openShelf(t, plans);
    t.saved = await savedPlan(t, usual(t));
    return t;
  },
  choose(t) {
    if (t === state.place) return;
    clearPlan();
    play(false);
    Object.assign(state, { place: t, lastSeen: [...t.last_seen], home: [...t.home], person: null, only: null, time: 0 });
    pickHome(false);
    problem();
    showPoint();
    $('chip').hidden = true;
    $('placeName').textContent = t.short ?? 'Bear Lake';
    $('placeNote').hidden = !t.note;
    $('placeNote').textContent = t.note ?? '';
    $('placeCredit').textContent = t === bear ? '' : t.credit;
    state.heat = t.saved?.heat ?? predict(t, read());
    if (state.view === 'plan') {
      show(t);
      load();
      aim(0);
    }
    preview();
  },
});

/* ---------- map buttons ---------- */

for (const b of document.querySelectorAll('[data-layer]')) {
  b.onclick = () => {
    const on = b.getAttribute('aria-pressed') !== 'true';
    b.setAttribute('aria-pressed', on);
    if (scene) scene.layers[b.dataset.layer] = on;
  };
}
let flat = false;
$('tilt').onclick = () => {
  if (!scene) return;
  flat = !flat;
  $('tilt').textContent = flat ? 'Tilted view' : 'Top view';
  const c = scene.controls.target;
  scene.look({ x: c.x, y: c.z, distance: scene.camera.position.distanceTo(c), tilt: flat ? 0 : 0.62, heading: flat ? 0 : 0.25, seconds: still.matches ? 0 : 0.9, shift: scene.shift });
};
let down = null;
$('map').addEventListener('pointerdown', (e) => { down = [e.clientX, e.clientY]; });
$('map').addEventListener('pointerup', (e) => {
  if (!scene || !down || state.view !== 'plan' || state.plan || Math.hypot(e.clientX - down[0], e.clientY - down[1]) > 5) return;
  const r = $('map').getBoundingClientRect();
  const at = scene.pick(e.clientX - r.left, e.clientY - r.top);
  if (at && at.every((v) => v > 150) && at[0] < terrain.width - 150 && at[1] < terrain.height - 150) moveLastSeen(...at);
  else problem('That point is off this map. Click on the terrain.');
});

/* ---------- labels that float over the map ---------- */

const pins = new Map();
function pin(key, kind, text, at, view, up = 0) {
  const p = scene.project(view, ...at, up);
  let el = pins.get(key);
  if (!el) {
    el = document.createElement('div');
    el.append(document.createElement('span'));
    $('pins').append(el);
    pins.set(key, el);
  }
  el.used = !!p;
  if (!p) return null;
  if (el.className !== kind) el.className = kind;
  if (el.firstChild.textContent !== text) el.firstChild.textContent = text;
  el.style.transform = `translate(${p.x.toFixed(1)}px, ${p.y.toFixed(1)}px)`;
  return p;
}

function drawPins() {
  for (const el of pins.values()) el.used = false;
  const home = state.view === 'home';
  const plan = home ? state.hero : state.plan;
  const r = plan?.request ?? read();
  const dist = scene.camera.position.distanceTo(scene.controls.target);
  scene.views.forEach((v, i) => {
    const box = scene.rect(v);
    const taken = [];
    const left = !home && state.view === 'plan' && !phone.matches ? 360 : 0;
    const add = (key, kind, text, at, up) => {
      const p = pin(`${i}${key}`, kind, text, at, v, up);
      if (p) {
        const w = text.length * 8 + 20;
        const low = /home|below/.test(kind);
        if (kind.startsWith('pin-drone')) taken.push([p.x - 28, p.y - 34, p.x + 26 + w, p.y + 24]);
        else taken.push([p.x - w / 2, p.y - (low ? 12 : 48), p.x + w / 2, p.y + (low ? 48 : 14)]);
      }
      return p;
    };
    const side = state.view === 'compare';
    if (side && !phone.matches) { // the time card, and the switch on the right
      taken.push([box.x, box.y, box.x + 300, box.y + 168]);
      if (i) taken.push([box.x + box.w - 320, box.y, box.x + box.w, box.y + 72]);
    }
    add('seen', side ? 'pin-tag pin-below' : 'pin-tag', 'Last seen', r.lastSeen);
    const launch = Math.hypot(r.home[0] - r.lastSeen[0], r.home[1] - r.lastSeen[1]);
    if (!home && !side && launch > 60) add('home', 'pin-tag pin-home', 'Launch', r.home);
    if (side) {
      const f = foundAt(i ? rival() : state.plan.smart, state.person);
      const hit = f != null && state.time >= f;
      add('person', `pin-tag pin-person${hit ? ' found' : ''}`, hit ? 'Found' : 'Lost person', [state.person.x, state.person.y]);
    }
    // On a phone these would cover the launch point, and the list below says the same.
    if (v.plan && !phone.matches && (home || state.view === 'plan')) {
      v.plan.routes.forEach((route, k) => {
        const at = droneAt(route, v.time, r.battery);
        if (at.state === 'flying' && (v.only == null || v.only === k)) add(`drone${k}`, 'pin-drone', home ? `Drone ${k + 1}` : `Drone ${k + 1}, ${Math.round(at.battery * 100)}%`, ...Object.values(scene.drone(v, k)));
      });
    }
    if (!home && plan && !plan.smart.stats) add('box', 'pin-box', 'Search box', [plan.box.x0 + 60, plan.box.y1 - 60]);
    for (const l of lakes) {
      const p = scene.project(v, l.x, l.y);
      const w = l.name.length * 7.5;
      const room = p && p.x > box.x + left + 8 && p.x + w < box.x + box.w && p.y > box.y + 60 && p.y < box.y + box.h - (side ? 84 : 110)
        && !(home && p.x < box.w * 0.45) && taken.every((q) => p.x > q[2] || p.x + w < q[0] || p.y > q[3] || p.y + 16 < q[1]);
      if (room && dist < 14600) { pin(`${i}${l.name}`, 'pin-lake', l.name, [l.x, l.y], v); taken.push([p.x - 6, p.y - 6, p.x + w + 6, p.y + 22]); }
    }
  });
  for (const el of pins.values()) el.hidden = !el.used;
}

/* ---------- landing page pictures ---------- */

let homeDrawn = 0;
const MISSING = [['hiker', 'Hiker'], ['elderly', 'Elderly person']];
async function drawHome() {
  if (homeDrawn === innerWidth) return;
  homeDrawn = innerWidth;
  const base = { lastSeen: bear.last_seen, home: bear.home, hours: 3, drones: 1, battery: 25 };
  const maps = await Promise.all(MISSING.map(([subject]) => savedPlan(bear, { ...base, subject })));
  const trained = maps.every(Boolean);
  const centre = [bear.last_seen[0] - 100, bear.last_seen[1] + 150];
  $('spreadNote').textContent = trained ? 'From the trained model, 3 hours after each was last seen near Bear Lake.' : 'Quick estimate from the simple preview model, 3 hours after each was last seen near Bear Lake.';
  $('spread').replaceChildren(...MISSING.map(([subject, name], k) => {
    const heat = trained ? maps[k].heat : predict(bear, { ...base, subject });
    const d = document.createElement('div');
    const c = Object.assign(document.createElement('canvas'), { className: 'flat' });
    c.setAttribute('role', 'img');
    c.setAttribute('aria-label', `${name}: likelihood map 3 hours after they were last seen`);
    const p = document.createElement('p');
    p.append(Object.assign(document.createElement('b'), { textContent: name }));
    d.append(c, p);
    requestAnimationFrame(() => drawFlat(c, bear, { centre, span: 5400, heat, points: [{ at: bear.last_seen }] }));
    return d;
  }));
  const p = state.hero;
  const { lastSeen } = p.request;
  $('pair').replaceChildren(...[['TRACE', p.smart], ['Standard spiral', p.square], ['Lawnmower grid', p.lawn]].filter(([, plan]) => plan).map(([name, plan]) => {
    const d = document.createElement('div');
    const c = Object.assign(document.createElement('canvas'), { className: 'flat' });
    c.setAttribute('role', 'img');
    c.setAttribute('aria-label', `${name} after 60 minutes`);
    const t = document.createElement('p');
    t.append(Object.assign(document.createElement('span'), { textContent: name }));
    d.append(c, t);
    requestAnimationFrame(() => drawFlat(c, bear, { centre: lastSeen, span: 6400, heat: p.heat, seen: plan.seen, time: 60, routes: plan.routes, minor: 0.3, points: [{ at: lastSeen }] }));
    return d;
  }));
  $('pairNote').textContent = `Where each search has been 1 hour after launch. Grey ground has been searched.${p.smart.stats ? '' : ' Sample plan.'} Simulated.`;
  requestAnimationFrame(() => drawFlat($('corridor'), bear, { centre: [5900, 3500], span: 5000, corridor: bear.roads, minor: 0.4 }));
}

/* ---------- start ---------- */

showPoint();
state.hero = bear.saved ?? planLocally(bear, { lastSeen: bear.last_seen, home: bear.home, subject: 'hiker', hours: 3, drones: 1, battery: 25 });
{
  const { subject, hours, drones } = state.hero.request;
  $('heroNote').textContent = `${bear.saved ? 'Planned by the trained model' : 'Sample plan'}: ${drones} drone${drones > 1 ? 's' : ''}, ${SUBJECTS[subject].label.toLowerCase()} missing ${hoursText(hours)}, Bear Lake, Colorado`;
  $('chip').hidden = !!bear.saved;
}
state.heat = state.hero.heat;
preview();
const results = (name) => fetch(`data/${name}.json`).then((r) => r.json());
results('benchmark').then(async (b) => showResults(b, b.stay_put && await results('benchmark_12h').catch(() => null))).catch((e) => { console.warn(e); $('resTitle').textContent = 'No test results yet'; });
go();

addEventListener('resize', () => { scene?.resize(); load(); if (state.view === 'home') drawHome(); });

let heroTime = bear.saved ? (still.matches ? 33 : 26) : 9; // moments when the flight line reads clearly
let heroShown = 1;
let then = performance.now();
let rested = 0;
let drew = false;
const plain = Math.min(devicePixelRatio, 2);
const pace = new Pace({ start: scene?.sharpness ?? 1, plain, full: Math.max(plain, Math.min(plain * 2, 2)) });
document.addEventListener('visibilitychange', () => { pace.reset(); then = performance.now(); });
function frame(now) {
  const dt = Math.min(0.1, (now - then) / 1000);
  // Changing sharpness clears the picture, so it has to come before drawing.
  if (scene && drew) {
    const sharpness = pace.frame(now - then - rested);
    if (sharpness !== scene.sharpness) scene.setSharpness(sharpness);
  } else pace.reset();
  then = now;
  drew = advance(dt);
  rested = pace.rest;
  if (rested) setTimeout(() => requestAnimationFrame(frame), rested);
  else requestAnimationFrame(frame);
}
/** Move everything on by dt seconds. True when the 3D map was drawn. */
function advance(dt) {
  if (state.playing && state.plan) {
    state.time = Math.min(finish(), state.time + dt * Number($('speed').value));
    if (state.time >= finish()) play(false);
  }
  readouts();
  if (!scene || state.view === 'results' || (state.view === 'home' && scrollY > innerHeight)) return false;
  if (state.view === 'home') {
    const { smart } = state.hero;
    // Hurry through battery swaps, so there is nearly always a drone in the air. Speed up and slow down gently.
    const idle = Math.min(...smart.routes.map((r) => {
      const s = r.swaps.find((q) => heroTime >= q.from && heroTime < q.to);
      return s ? Math.min(heroTime - s.from, s.to - heroTime) : 0;
    }));
    if (!still.matches) {
      // At the end, fade the flight out and start again.
      const over = heroTime >= Math.min(120, smart.end - 2);
      heroShown = Math.max(0, Math.min(1, heroShown + (over ? -dt : dt) * 1.2));
      if (!over) heroTime += dt * Math.min(6, 0.4 + 4 * idle);
      else if (!heroShown) heroTime = 4;
    }
    Object.assign(scene.views[0], { time: heroTime, shown: heroShown });
  } else if (state.plan) {
    const minutes = Math.max(0.15, 0.3 * Number($('speed').value));
    scene.views.forEach((v, i) => {
      v.glide = minutes;
      const f = state.view === 'compare' ? foundAt(i ? rival() : state.plan.smart, state.person) : null;
      v.time = f != null ? Math.min(f, state.time) : state.time;
    });
  } else scene.views[0].time = 0;
  scene.resize();
  scene.still = still.matches;
  scene.step(dt);
  scene.render(state.plan?.request.battery ?? 25);
  drawPins();
  return true;
}
requestAnimationFrame(frame);

// For filming and testing: step the clock by hand from the console.
window.trace = { heroAt: (t) => { heroTime = t; }, state, scene, advance, use, load, aim, setServer, get terrain() { return terrain; } };
