// Talks to the Python server when there is one, and to the in-browser stand-in when not.

import { assess, planLocally, searchBox } from './model.js';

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
  return { rows, cols, step, p };
}

/** A sar-waypoints mission as routes this page can play back. */
function readMission(terrain, m) {
  const home = fromLonLat(terrain, m.home.lon, m.home.lat);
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
      } else points.push({ x, y, t: Math.max(t, prev.t) });
    }
    const last = points[points.length - 1];
    points.push({ x: home[0], y: home[1], t: last.t + Math.hypot(last.x - home[0], last.y - home[1]) / speed / 60 });
    return { points, swaps };
  });
}

export function readPlan(terrain, reply, request) {
  const heat = readHeat(terrain, reply.heatmap);
  return {
    source: 'planner', request, heat, box: searchBox(terrain, heat, request.lastSeen),
    smart: assess(heat, readMission(terrain, reply.smart)),
    lawn: assess(heat, readMission(terrain, reply.lawnmower)),
  };
}

export async function requestPlan(terrain, request) {
  if (!live) return planLocally(terrain, request);
  const [lon, lat] = toLonLat(terrain, ...request.lastSeen);
  const [hlon, hlat] = toLonLat(terrain, ...request.home);
  const r = await fetch('/api/plan', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      area: 'demo', last_seen: { lat, lon }, home: { lat: hlat, lon: hlon }, subject: request.subject,
      hours_missing: request.hours, drones: request.drones, battery_min: request.battery,
    }),
    signal: AbortSignal.timeout(60000),
  });
  if (!r.ok) throw new Error(`The planner answered with an error (${r.status}).`);
  return readPlan(terrain, await r.json(), request);
}
