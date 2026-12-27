// The "Where is the search?" window: a world map, coordinates, and the ready-made parks.

import { requestPlace, toLonLat } from './backend.js';

const $ = (id) => document.getElementById(id);
const NOTES = {
  train: 'The model learned from simulated people in this park, so this is not a fair test of it.',
  validation: 'This park was used to choose the model\'s settings, so this is not a fair test of it.',
  test: 'One of the three parks in the test results.',
  new: 'The model learned from US parks only. It has not been tested here.',
};
const BEAR = { name: 'Bear Lake', where: 'Rocky Mountain National Park, Colorado', lat: 40.312, lon: -105.6455 };
const [NORTH, SOUTH] = [78, -58];

export function setUpPlaces({ bear, current, canDownload, prepare, choose }) {
  const ready = new Map([['demo', bear]]); // maps this visit has already loaded
  let list = [BEAR];
  let world = null;
  let busy = null; // the load under way, so a newer choice can replace it
  let point = null; // the chosen [lon, lat]

  const say = (text, bad) => {
    $('pointNote').textContent = bad ? '' : text;
    $('pointProblem').hidden = !bad;
    $('pointProblem').textContent = bad ? text : '';
  };
  const rest = () => (canDownload()
    ? 'Click the map, or paste coordinates. A new place usually takes less than a minute to download.'
    : 'This web copy has the parks below. To search anywhere else, run TRACE on your own computer.');

  function wait(on) {
    for (const el of $('places').querySelectorAll('#pointForm input, #pointForm button, #placeList button')) el.disabled = on;
    $('pointGo').textContent = on ? 'Working' : 'Get this map';
  }

  /** Load a place, then show it. get() returns the map. */
  async function open(key, text, get) {
    const job = (busy = {});
    say(text);
    wait(true);
    try {
      if (!ready.has(key)) ready.set(key, await get());
      if (busy !== job) return;
      choose(ready.get(key));
      $('places').close();
    } catch (e) {
      console.warn(e);
      if (busy === job) say(e.name === 'TimeoutError' ? 'The download took too long. Try again.' : e.refused ? `No map for that point: ${e.message}.` : e.file ? 'That map could not be loaded. Try again.' : e.message, true);
    } finally {
      if (busy === job) { busy = null; wait(false); }
    }
  }

  const openPark = (p) => open(p.id ?? 'demo', `Loading ${p.name}`, async () => {
    try {
      const json = await fetch(`data/places/${p.id}.json`).then((r) => r.json());
      const file = `data/places/${p.id}_plan.json`;
      return await prepare(json, { short: p.name, where: p.where, note: NOTES[p.role], plans: [{ file, request: p.request }] });
    } catch (e) { throw Object.assign(e, { file: true }); }
  });

  function openPoint([lon, lat]) {
    const from = performance.now();
    const text = () => `Downloading heights, trails and woods for this spot. This usually takes less than a minute. ${Math.round((performance.now() - from) / 1000)} s`;
    const clock = setInterval(() => { if (busy) $('pointNote').textContent = text(); }, 1000);
    open(`${lat.toFixed(4)},${lon.toFixed(4)}`, text(), async () => {
      const json = await requestPlace(lat, lon);
      return prepare(json, { short: json.area_name, note: NOTES.new, untested: true });
    }).finally(() => clearInterval(clock));
  }

  /* ---------- coordinates ---------- */

  /** The typed point, or null. Both numbers may be pasted into either box, as Google Maps copies them. */
  function typed(complain) {
    for (const id of ['pLat', 'pLon']) {
      const both = $(id).value.match(/^\s*\(?\s*(-?\d+(?:\.\d+)?)\s*[,\s]\s*(-?\d+(?:\.\d+)?)\s*\)?\s*$/);
      if (both) [$('pLat').value, $('pLon').value] = [both[1], both[2]];
    }
    for (const [id, name, most] of [['pLat', 'latitude', 75], ['pLon', 'longitude', 179.8]]) {
      const v = $(id).value.trim();
      const ok = v !== '' && Math.abs(Number(v)) <= most;
      $(id).toggleAttribute('aria-invalid', false);
      if (!ok) {
        if (complain) { $(id).setAttribute('aria-invalid', 'true'); say(`The ${name} should be a number from -${most} to ${most}.`, true); $(id).focus(); }
        return null;
      }
    }
    return [Number($('pLon').value), Number($('pLat').value)];
  }
  $('pointForm').addEventListener('input', () => { point = typed(false); draw(); });
  $('pointForm').onsubmit = (e) => {
    e.preventDefault();
    point = typed(true);
    draw();
    if (point) openPoint(point);
  };

  /* ---------- the world map ---------- */

  const canvas = $('world');
  const view = { lon: -30, lat: 25, zoom: 1 }; // zoom 1 shows the whole world
  const scale = () => (canvas.clientWidth / 360) * view.zoom;
  const toScreen = ([lon, lat]) => [canvas.clientWidth / 2 + (lon - view.lon) * scale(), canvas.clientHeight / 2 - (lat - view.lat) * scale()];
  const toMap = (x, y) => [view.lon + (x - canvas.clientWidth / 2) / scale(), view.lat - (y - canvas.clientHeight / 2) / scale()];

  function clamp() {
    view.zoom = Math.max(1, Math.min(400, view.zoom));
    const w = canvas.clientWidth / 2 / scale();
    const h = canvas.clientHeight / 2 / scale();
    view.lon = Math.max(-180 + w, Math.min(180 - w, view.lon));
    view.lat = h * 2 >= NORTH - SOUTH ? (NORTH + SOUTH) / 2 : Math.max(SOUTH + h, Math.min(NORTH - h, view.lat));
  }

  function zoomBy(k, x = canvas.clientWidth / 2, y = canvas.clientHeight / 2) {
    const [lon, lat] = toMap(x, y);
    view.zoom = Math.max(1, Math.min(400, view.zoom * k));
    view.lon = lon - (x - canvas.clientWidth / 2) / scale();
    view.lat = lat + (y - canvas.clientHeight / 2) / scale();
    draw();
  }

  function draw() {
    if (!world || !canvas.clientWidth) return;
    clamp();
    const [w, h] = [canvas.clientWidth, canvas.clientHeight];
    const dpr = Math.min(devicePixelRatio, 2);
    canvas.width = w * dpr;
    canvas.height = h * dpr;
    const g = canvas.getContext('2d');
    const k = scale();
    const trace = (flat) => {
      for (let i = 0; i < flat.length; i += 2) g[i ? 'lineTo' : 'moveTo'](w / 2 + (flat[i] - view.lon) * k, h / 2 - (flat[i + 1] - view.lat) * k);
    };
    g.setTransform(dpr, 0, 0, dpr, 0, 0);
    g.fillStyle = '#1d282b';
    g.strokeStyle = '#6b7b7f';
    g.lineWidth = 0.7;
    for (const ring of world.land) { g.beginPath(); trace(ring); g.fill(); g.stroke(); }
    if (view.zoom > 2.5) {
      g.strokeStyle = '#46555a';
      g.beginPath();
      world.lines.forEach(trace);
      g.stroke();
    }
    // Names, biggest cities first, wherever they fit.
    const taken = list.map((p) => { const [x, y] = toScreen([p.lon, p.lat]); return [x - 9, y - 9, x + 9, y + 9]; });
    const clear = (b) => taken.every((q) => b[0] > q[2] || b[2] < q[0] || b[1] > q[3] || b[3] < q[1]) && taken.push(b);
    g.textBaseline = 'middle';
    if (view.zoom > 4) {
      g.font = '700 13px Overpass, sans-serif';
      g.fillStyle = '#fff';
      for (const p of list) {
        const [x, y] = toScreen([p.lon, p.lat]);
        if (clear([x + 10, y - 8, x + 14 + g.measureText(p.name).width, y + 8])) g.fillText(p.name, x + 12, y + 2);
      }
    }
    g.font = '500 12px Overpass, sans-serif';
    g.fillStyle = '#b4c0c1';
    let shown = 0;
    for (const [name, lon, lat, rank] of world.cities) {
      if (shown > 60 || rank > 1 + Math.log2(view.zoom) * 1.4) break; // sorted by rank
      const [x, y] = toScreen([lon, lat]);
      if (x < 0 || y < 0 || x > w || y > h || !clear([x - 3, y - 8, x + 10 + g.measureText(name).width, y + 8])) continue;
      g.fillRect(x - 1.5, y - 1.5, 3, 3);
      g.fillText(name, x + 6, y + 1);
      shown++;
    }
    const dot = ([x, y], r, fill, edge) => { g.beginPath(); g.arc(x, y, r, 0, 7); g.fillStyle = fill; g.fill(); g.lineWidth = 2; g.strokeStyle = edge; g.stroke(); };
    for (const p of list) dot(toScreen([p.lon, p.lat]), 5, '#fff', '#0b0f10');
    if (point) { dot(toScreen(point), 7, '#0b0f10', '#fff'); dot(toScreen(point), 2, '#fff', '#fff'); }
  }

  let drag = null;
  const spot = (e) => { const r = canvas.getBoundingClientRect(); return [e.clientX - r.left, e.clientY - r.top]; };
  canvas.onpointerdown = (e) => { canvas.setPointerCapture(e.pointerId); drag = { at: spot(e), from: { ...view }, moved: false }; };
  canvas.onpointermove = (e) => {
    if (!drag) return;
    const [x, y] = spot(e);
    const [dx, dy] = [x - drag.at[0], y - drag.at[1]];
    if (Math.hypot(dx, dy) > 5) drag.moved = true;
    if (!drag.moved) return;
    view.lon = drag.from.lon - dx / scale();
    view.lat = drag.from.lat + dy / scale();
    draw();
  };
  canvas.onpointercancel = () => { drag = null; };
  canvas.onpointerup = (e) => {
    const tap = drag && !drag.moved;
    drag = null;
    if (!tap || busy) return;
    const [x, y] = spot(e);
    const far = (p) => { const [px, py] = toScreen([p.lon, p.lat]); return Math.hypot(px - x, py - y); };
    const near = [...list].sort((a, b) => far(a) - far(b))[0];
    if (far(near) < 12) return openPark(near);
    if (!canDownload()) return;
    point = toMap(x, y);
    [$('pLon').value, $('pLat').value] = point.map((v) => v.toFixed(4));
    // One dot of a world map is many kilometres wide, so say how rough the click was.
    const km = 111 / scale();
    say(km > 1 ? `Each dot on this map is about ${Math.round(km)} km wide. Zoom in and click again to be more exact.` : 'Press Get this map to load it.');
    draw();
  };
  canvas.addEventListener('wheel', (e) => { e.preventDefault(); zoomBy(Math.exp(-e.deltaY * 0.0022), ...spot(e)); }, { passive: false });
  $('zoomIn').onclick = () => zoomBy(2, ...(point || view.zoom === 1 ? toScreen(point ?? toLonLat(current(), ...current().last_seen)) : []));
  $('zoomOut').onclick = () => zoomBy(0.5);
  addEventListener('resize', draw);

  /* ---------- opening and closing ---------- */

  const more = fetch('data/places/index.json').then((r) => r.json()).then((parks) => { list = [BEAR, ...parks]; }).catch((e) => console.warn('No other places:', e.message));

  $('placeBtn').onclick = async () => {
    $('places').showModal();
    $('pointForm').hidden = !canDownload();
    $('places').querySelector('.world').toggleAttribute('data-pick', canDownload());
    say(rest());
    await more;
    $('placeList').replaceChildren(...list.map((p) => {
      const li = document.createElement('li');
      const b = Object.assign(document.createElement('button'), { type: 'button', textContent: p.name, onclick: () => openPark(p) });
      b.setAttribute('aria-pressed', current() === ready.get(p.id ?? 'demo'));
      b.append(Object.assign(document.createElement('small'), { textContent: p.where }));
      li.append(b);
      return li;
    }));
    world ??= await fetch('data/world.json').then((r) => r.json()).catch(() => ({ land: [], lines: [], cities: [] }));
    draw();
  };
  $('placesClose').onclick = () => $('places').close();
  $('places').addEventListener('close', () => { if (busy) { busy = null; wait(false); } });
}
