// Talks to the Python server when there is one, and to the in-browser stand-in when not.

import { FLIGHT, assess, planLocally, searchBox } from './model.js';

let live = false;

/** The TRACE server marks the files it serves with an X-Trace-Server header. */
export const noteServer = (response) => { live = response.headers.has('X-Trace-Server'); };
export const usingServer = () => live;
export const setServer = (on) => { live = on; };

export function toLonLat(terrain, x, y) {
  const { nw, ne, sw, se } = terrain.corners;
  const u = x / terrain.width;
  const v = y / terrain.height;
  return [0, 1].map((i) => (nw[i] * (1 - u) + ne[i] * u) * (1 - v) + (sw[i] * (1 - u) + se[i] * u) * v);
}

/** The reverse, by a few rounds of correcting a first guess. */
export function fromLonLat(frame, lon, lat) {
  const { nw, ne, sw } = frame.corners;
  const a = [ne[0] - nw[0], ne[1] - nw[1]];
  const b = [sw[0] - nw[0], sw[1] - nw[1]];
  const det = a[0] * b[1] - a[1] * b[0];
  let u = 0.5;
  let v = 0.5;
  for (let k = 0; k < 4; k++) {
    const [lo, la] = toLonLat(frame, u * frame.width, v * frame.height);
    const e = [lon - lo, lat - la];
    u += (e[0] * b[1] - e[1] * b[0]) / det;
    v += (a[0] * e[1] - a[1] * e[0]) / det;
  }
  return [u * frame.width, v * frame.height];
}

/** Put the server's heat map onto this page's own grid (30 m cells). */
function readHeat(terrain, h) {
  const step = 30;
  const cols = Math.floor(terrain.width / step);
  const rows = Math.floor(terrain.height / step);
  const p = new Float32Array(rows * cols);
  const frame = { corners: h.corners ?? terrain.corners, width: h.cols, height: h.rows };
  let sum = 0;
  for (let r = 0; r < rows; r++) {
    for (let c = 0; c < cols; c++) {
      const [lon, lat] = toLonLat(terrain, (c + 0.5) * step, (r + 0.5) * step);
      const [hc, hr] = fromLonLat(frame, lon, lat);
      if (hc < 0 || hr < 0 || hc >= h.cols || hr >= h.rows) continue;
      sum += p[r * cols + c] = h.values[Math.floor(hr) * h.cols + Math.floor(hc)];
    }
  }
  for (let i = 0; i < p.length; i++) p[i] /= sum;
  const all = h.values.reduce((a, b) => a + b, 0);
  const own = {
    rows: h.rows, cols: h.cols, p: Float64Array.from(h.values, (v) => v / all),
    place: (c, r) => fromLonLat(terrain, ...toLonLat(frame, c, r)),
  };
  return { rows, cols, step, p, own, inside: h.chance_inside_area ?? 1 };
}

/** A sar-waypoints mission as routes this page can play back. */
function readMission(terrain, m) {
  const home = fromLonLat(terrain, m.home.lon, m.home.lat);
  const inAir = (w) => (w.alt_agl_m == null || w.alt_agl_m > 1 ? w.alt_amsl_m : undefined);
  const speed = m.cruise_speed_mps ?? 10;
  return m.drones.map(({ waypoints }) => {
    const points = [{ x: home[0], y: home[1], t: 0 }];
    const swaps = [];
    for (const w of waypoints) {
      const [x, y] = fromLonLat(terrain, w.lon, w.lat);
      const prev = points[points.length - 1];
      const flying = Math.hypot(x - prev.x, y - prev.y) / speed / 60;
      const t = w.t_s != null ? w.t_s / 60 : prev.t + flying;
      if (w.hold_s >= 60 && Math.hypot(x - home[0], y - home[1]) < 60) {
        points.push({ x, y, t });
        swaps.push({ from: t, to: t + w.hold_s / 60 });
        points.push({ x, y, t: t + w.hold_s / 60 });
      } else points.push({ x, y, t: Math.max(t, prev.t), z: inAir(w) });
    }
    const last = points[points.length - 1];
    points.push({ x: home[0], y: home[1], t: last.t + Math.hypot(last.x - home[0], last.y - home[1]) / speed / 60 });
    return { points, swaps };
  });
}

/** Turn the planner's reply (docs/API.md) into what the screens use. */
export function readPlan(terrain, reply) {
  const q = reply.request;
  const place = (p) => fromLonLat(terrain, p.lon, p.lat);
  const request = {
    lastSeen: place(q.last_seen), home: place(reply.smart.home), subject: q.subject,
    hours: q.hours_missing, drones: q.drones, battery: q.battery_min,
  };
  const heat = readHeat(terrain, reply.heatmap);
  // A pattern that no flight can start still gets a place on screen: a drone that stays home.
  const [x, y] = request.home;
  const grounded = assess(heat, [{ points: [{ x, y, t: 0 }, { x, y, t: 0.01 }], swaps: [] }]);
  const read = (m) => m && {
    ...assess(heat, readMission(terrain, m), m.stats?.swath_m), spotChance: terrain.spotChance,
    // The planner's own curve allows for people the camera misses. Ours does not.
    byMinute: Float32Array.from(m.found_by_minute),
    byMinuteLow: m.found_by_minute_one_chance && Float32Array.from(m.found_by_minute_one_chance),
    // The same flights if the person stays where they were at launch, which is what the replay draws.
    parked: m.found_by_minute_stay_put && {
      byMinute: Float32Array.from(m.found_by_minute_stay_put),
      byMinuteLow: Float32Array.from(m.found_by_minute_stay_put_one_chance),
    },
    stats: m.stats, homeHeight: m.home.alt_amsl_m,
  };
  return {
    source: 'planner', request, heat, box: searchBox(terrain, heat, request.lastSeen), horizon: q.horizon_min,
    smart: read(reply.smart), lawn: read(reply.lawnmower) ?? grounded, square: read(reply.expanding_square),
  };
}

/** Lets a pretend person be missed the way the planner assumes: more often under trees than in the open. */
export async function loadForest(terrain) {
  const f = terrain.forest ?? await fetch('data/forest.json').then((r) => r.json());
  terrain.credit += ` Tree cover: ${f.credit}.`;
  const frame = { corners: f.corners, width: f.cols, height: f.rows };
  /** Reads a yes/no map on the planner's grid at a spot on this page's map. */
  const reader = (text) => {
    const bits = Uint8Array.from(atob(text), (c) => c.charCodeAt(0));
    return (x, y) => {
      const [c, r] = fromLonLat(frame, ...toLonLat(terrain, x, y)).map(Math.floor);
      if (c < 0 || r < 0 || c >= f.cols || r >= f.rows) return false;
      const i = r * f.cols + c;
      return ((bits[i >> 3] >> (7 - (i & 7))) & 1) === 1;
    };
  };
  const woods = reader(f.forest_bits_b64);
  terrain.spotChance = (x, y) => (woods(x, y) ? FLIGHT.seeTrees : FLIGHT.seeOpen);
  if (f.lake_bits_b64) {
    // Count as lakes what the planner does, so a narrow river can still be crossed or picked.
    const lake = reader(f.lake_bits_b64);
    const named = terrain.lakeAt;
    terrain.lakeAt = (x, y) => (lake(x, y) ? named(x, y) ?? {} : undefined);
    const { cols, step, water } = terrain.grid;
    for (let i = 0; i < water.length; i++) water[i] = lake(((i % cols) + 0.5) * step, (Math.floor(i / cols) + 0.5) * step) ? 1 : 0;
  }
}

/* The trained model's saved answers, for when no server is running. */
const shelves = new Map(); // each place's map, to its saved answers

/** Bear Lake's are listed in data/plans/index.json. Other places pass their own list. */
export async function openShelf(terrain, list) {
  const saved = list ?? await fetch('data/plans/index.json').then((r) => r.json());
  shelves.set(terrain, saved.map(({ file, request: q }) => ({
    file, subject: q.subject, hours: q.hours_missing, drones: q.drones, battery: q.battery_min,
    lastSeen: fromLonLat(terrain, q.last_seen.lon, q.last_seen.lat), home: fromLonLat(terrain, q.home.lon, q.home.lat),
  })));
}

export const shelfSize = (terrain) => shelves.get(terrain)?.length ?? 0;

const near = (p, q) => Math.hypot(p[0] - q[0], p[1] - q[1]) < 30;

/** The saved plan for exactly this request, or null. */
export async function savedPlan(terrain, request) {
  const hit = shelves.get(terrain)?.find((s) => ['subject', 'hours', 'drones', 'battery'].every((k) => s[k] === request[k])
    && near(s.lastSeen, request.lastSeen) && near(s.home, request.home));
  if (!hit) return null;
  hit.plan ??= fetch(hit.file).then((r) => r.json()).then((reply) => readPlan(terrain, reply));
  try {
    return await hit.plan;
  } catch (e) {
    hit.plan = null; // so the next try loads it again
    console.warn('No saved plan:', e.message);
    return null;
  }
}

/** Ask the server for the map around any point. The first time, it downloads it. */
export async function requestPlace(lat, lon) {
  const r = await fetch('/api/place', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ lat, lon }), signal: AbortSignal.timeout(300000),
  });
  const reply = await r.json().catch(() => ({}));
  if (!r.ok) throw Object.assign(new Error(reply.error ?? `The server answered with an error (${r.status}).`), { refused: r.status === 400 });
  return reply;
}

export async function requestPlan(terrain, request) {
  const saved = await savedPlan(terrain, request);
  if (saved) return saved;
  if (!live) return planLocally(terrain, request);
  const [lon, lat] = toLonLat(terrain, ...request.lastSeen);
  const [hlon, hlat] = toLonLat(terrain, ...request.home);
  const r = await fetch('/api/plan', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      area: terrain.id ?? 'demo', last_seen: { lat, lon }, home: { lat: hlat, lon: hlon }, subject: request.subject,
      hours_missing: request.hours, drones: request.drones, battery_min: request.battery,
    }),
    signal: AbortSignal.timeout(60000),
  });
  const reply = await r.json().catch(() => ({}));
  if (r.status === 400 && reply.error) throw Object.assign(new Error(reply.error), { refused: true });
  if (!r.ok) throw new Error(`The planner answered with an error (${r.status}).`);
  return readPlan(terrain, reply);
}
