// The rough in-browser stand-in for the Python back end.
//
// It lets the page work with no server running. Everything it makes is labelled
// as sample output on screen. When the Python server answers, or the request is the one
// saved in web/data/plan.json, the page uses those results and not these.
//
// Coordinates everywhere: metres east (x) and south (y) of the map's north-west corner.

// swath: metres of ground the camera sees. seeOpen, seeTrees: chance that one pass spots someone.
// Keep these the same as DroneSpec in sarplanner/planner/flight.py.
export const FLIGHT = { speed: 10, swath: 150, agl: 100, swapMin: 3, horizonMin: 240, seeOpen: 0.85, seeTrees: 0.5 };

export const SUBJECTS = {
  hiker: { label: 'Hiker', reach: 1.0, cap: 9, trail: 2.4, roam: 0.55 },
  child: { label: 'Child', reach: 0.45, cap: 4, trail: 1.0, roam: 0.8 },
  elderly: { label: 'Elderly', reach: 0.38, cap: 3, trail: 1.6, roam: 0.7 },
};

/** Turn terrain.json into fast lookups plus a coarser grid for the maths. */
export function prepareTerrain(json) {
  const bytes = Uint8Array.from(atob(json.elevation_dm_b64), (c) => c.charCodeAt(0));
  const elev = Float32Array.from(new Uint16Array(bytes.buffer), (v) => v / 10);
  const { rows, cols, cell_size_m: cell } = json;
  const width = cols * cell;
  const height = rows * cell;
  const at = (r, c) => elev[Math.min(rows - 1, Math.max(0, r)) * cols + Math.min(cols - 1, Math.max(0, c))];
  const elevation = (x, y) => {
    const fc = x / cell - 0.5;
    const fr = y / cell - 0.5;
    const c = Math.floor(fc);
    const r = Math.floor(fr);
    const u = fc - c;
    const v = fr - r;
    return (at(r, c) * (1 - u) + at(r, c + 1) * u) * (1 - v) + (at(r + 1, c) * (1 - u) + at(r + 1, c + 1) * u) * v;
  };

  const step = 60;
  const gc = Math.floor(width / step);
  const gr = Math.floor(height / step);
  const n = gc * gr;
  const z = new Float32Array(n);
  const slope = new Float32Array(n);
  const water = new Uint8Array(n);
  for (let i = 0; i < n; i++) {
    const x = ((i % gc) + 0.5) * step;
    const y = (Math.floor(i / gc) + 0.5) * step;
    z[i] = elevation(x, y);
    const dx = (elevation(x + 30, y) - elevation(x - 30, y)) / 60;
    const dy = (elevation(x, y + 30) - elevation(x, y - 30)) / 60;
    slope[i] = (Math.atan(Math.hypot(dx, dy)) * 180) / Math.PI;
    if (json.lakes.some((l) => inRing(l.ring, x, y))) water[i] = 1;
  }
  const near = (lines) => distanceField(lines, gr, gc, step);
  return {
    ...json, elev, width, height, elevation,
    grid: { rows: gr, cols: gc, step, z, slope, water, dTrail: near(json.trails), dRoad: near(json.roads), dStream: near(json.streams) },
    lakeAt: (x, y) => json.lakes.find((l) => inRing(l.ring, x, y)),
  };
}

export function inRing(ring, x, y) {
  let inside = false;
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
    const [xi, yi] = ring[i];
    const [xj, yj] = ring[j];
    if (yi > y !== yj > y && x < ((xj - xi) * (y - yi)) / (yj - yi) + xi) inside = !inside;
  }
  return inside;
}

/** Metres from each cell to the nearest line, good to about a cell, capped at 900. */
function distanceField(lines, rows, cols, step) {
  const d = new Float32Array(rows * cols).fill(900);
  const reach = 8;
  for (const line of lines) {
    for (const [x, y] of walk(line, step / 2)) {
      const c0 = Math.floor(x / step);
      const r0 = Math.floor(y / step);
      for (let r = Math.max(0, r0 - reach); r <= Math.min(rows - 1, r0 + reach); r++) {
        for (let c = Math.max(0, c0 - reach); c <= Math.min(cols - 1, c0 + reach); c++) {
          const m = Math.hypot((c + 0.5) * step - x, (r + 0.5) * step - y);
          if (m < d[r * cols + c]) d[r * cols + c] = m;
        }
      }
    }
  }
  return d;
}

function* walk(line, every) {
  for (let i = 1; i < line.length; i++) {
    const [ax, ay] = line[i - 1];
    const [bx, by] = line[i];
    const k = Math.max(1, Math.ceil(Math.hypot(bx - ax, by - ay) / every));
    for (let j = 0; j < k; j++) yield [ax + ((bx - ax) * j) / k, ay + ((by - ay) * j) / k];
  }
  if (line.length) yield line[line.length - 1];
}

/** Hours of walking from the last-seen point to every cell (Dijkstra on terrain cost). */
function walkingHours(g, x, y) {
  const n = g.rows * g.cols;
  const hours = new Float32Array(n).fill(Infinity);
  const start = Math.floor(y / g.step) * g.cols + Math.floor(x / g.step);
  const heap = [[0, start]];
  hours[start] = 0;
  const push = (item) => {
    let i = heap.push(item) - 1;
    while (i && heap[(i - 1) >> 1][0] > heap[i][0]) {
      const p = (i - 1) >> 1;
      [heap[p], heap[i]] = [heap[i], heap[p]];
      i = p;
    }
  };
  const pop = () => {
    const top = heap[0];
    const last = heap.pop();
    if (heap.length) {
      heap[0] = last;
      for (let i = 0; ;) {
        let k = 2 * i + 1;
        if (k >= heap.length) break;
        if (k + 1 < heap.length && heap[k + 1][0] < heap[k][0]) k++;
        if (heap[k][0] >= heap[i][0]) break;
        [heap[k], heap[i]] = [heap[i], heap[k]];
        i = k;
      }
    }
    return top;
  };
  while (heap.length) {
    const [h, i] = pop();
    if (h > hours[i]) continue;
    const r = Math.floor(i / g.cols);
    const c = i % g.cols;
    for (let dr = -1; dr <= 1; dr++) {
      for (let dc = -1; dc <= 1; dc++) {
        if (!dr && !dc) continue;
        const rr = r + dr;
        const cc = c + dc;
        if (rr < 0 || cc < 0 || rr >= g.rows || cc >= g.cols) continue;
        const j = rr * g.cols + cc;
        if (g.water[j]) continue;
        const m = g.step * Math.hypot(dr, dc);
        const grade = (g.z[j] - g.z[i]) / m;
        const onTrail = g.dTrail[j] < 60 || g.dRoad[j] < 60;
        // Tobler's hiking function, much slower off trail.
        const kmh = 6 * Math.exp(-3.5 * Math.abs(grade + 0.05)) * (onTrail ? 1 : 0.42);
        const next = h + m / 1000 / Math.max(kmh, 0.05);
        if (next < hours[j]) {
          hours[j] = next;
          push([next, j]);
        }
      }
    }
  }
  return hours;
}

let walkCache = {};

/** Chance the person is in each grid cell. Adds up to 1. */
export function predict(terrain, { lastSeen, subject, hours }) {
  const g = terrain.grid;
  const s = SUBJECTS[subject];
  const key = lastSeen.map(Math.round).join();
  if (walkCache.key !== key || walkCache.g !== g) walkCache = { key, g, hours: walkingHours(g, ...lastSeen) };
  const walked = walkCache.hours;
  const typical = 0.16 + 0.34 * s.reach * Math.min(hours, s.cap) ** s.roam;
  const p = new Float32Array(g.rows * g.cols);
  let sum = 0;
  for (let i = 0; i < p.length; i++) {
    if (g.water[i] || walked[i] > hours * 1.4 + 0.2) continue;
    let w = Math.exp(-((walked[i] / typical) ** 1.25));
    w *= 0.35 + s.trail * Math.exp(-g.dTrail[i] / 90) + 0.8 * Math.exp(-g.dStream[i] / 100);
    w *= Math.exp(-g.slope[i] / 26);
    p[i] = w;
    sum += w;
  }
  for (let i = 0; i < p.length; i++) p[i] /= sum;
  return { rows: g.rows, cols: g.cols, step: g.step, p };
}

/** Smallest square around the last-seen point that holds 95% of the likelihood. */
export function searchBox(terrain, heat, [x, y]) {
  const { cols, step, p } = heat;
  const rings = new Float32Array(400);
  for (let i = 0; i < p.length; i++) {
    const dx = Math.abs(((i % cols) + 0.5) * step - x);
    const dy = Math.abs((Math.floor(i / cols) + 0.5) * step - y);
    rings[Math.floor(Math.max(dx, dy) / step)] += p[i];
  }
  let sum = 0;
  let k = 0;
  while (k < 399 && sum < 0.95) sum += rings[k++];
  const half = Math.max(k * step, 450);
  return {
    x0: Math.max(0, x - half), y0: Math.max(0, y - half),
    x1: Math.min(terrain.width, x + half), y1: Math.min(terrain.height, y + half),
  };
}

/** Square kilometres that hold half of everyone, or null when half or more may have walked off the map. */
export const areaForHalf = (heat) => ((heat.inside ?? 1) > 0.5 ? areaForShare(heat, 0.5 / (heat.inside ?? 1)) : null);

/** Square kilometres you must cover, hottest ground first, to reach a share of the likelihood. */
function areaForShare({ p, step }, share) {
  const sorted = Float32Array.from(p).sort().reverse();
  let sum = 0;
  let k = 0;
  while (sum < share && k < sorted.length) sum += sorted[k++];
  return (k * step * step) / 1e6;
}

const metres = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1]);

/** One drone's flight, with a trip home and a battery swap whenever it runs low. */
class Flight {
  constructor(home, batteryMin) {
    this.home = home;
    this.limit = batteryMin * 60 * 0.92; // keep 8% in reserve
    this.points = [{ x: home[0], y: home[1], t: 0 }];
    this.t = 0;
    this.used = 0;
    this.swaps = [];
  }
  get pos() {
    const q = this.points[this.points.length - 1];
    return [q.x, q.y];
  }
  canReach(p) {
    return this.used + (metres(this.pos, p) + metres(p, this.home)) / FLIGHT.speed <= this.limit;
  }
  go(p) {
    const s = metres(this.pos, p) / FLIGHT.speed;
    this.t += s;
    this.used += s;
    this.points.push({ x: p[0], y: p[1], t: this.t / 60 });
  }
  swap() {
    this.go(this.home);
    this.swaps.push({ from: this.t / 60, to: this.t / 60 + FLIGHT.swapMin });
    this.t += FLIGHT.swapMin * 60;
    this.used = 0;
    this.points.push({ x: this.home[0], y: this.home[1], t: this.t / 60 });
  }
}

const done = (flights) => flights.map((f) => {
  if (metres(f.pos, f.home) > 1) f.go(f.home);
  return { points: f.points, swaps: f.swaps };
});

/** Fly to wherever the most unsearched likelihood is for the distance flown. */
export function planSmart(terrain, heat, box, { home, drones, battery }) {
  const sw = FLIGHT.swath;
  const nx = Math.max(1, Math.round((box.x1 - box.x0) / sw));
  const ny = Math.max(1, Math.round((box.y1 - box.y0) / sw));
  const mass = new Float32Array(nx * ny);
  const { cols, step, p } = heat;
  for (let i = 0; i < p.length; i++) {
    const c = Math.floor((((i % cols) + 0.5) * step - box.x0) / sw);
    const r = Math.floor(((Math.floor(i / cols) + 0.5) * step - box.y0) / sw);
    if (c >= 0 && r >= 0 && c < nx && r < ny) mass[r * nx + c] += p[i];
  }
  let left = mass.reduce((a, b) => a + b, 0);
  const centre = (i) => [box.x0 + ((i % nx) + 0.5) * sw, box.y0 + (Math.floor(i / nx) + 0.5) * sw];
  const cellAt = (x, y) => {
    const c = Math.floor((x - box.x0) / sw);
    const r = Math.floor((y - box.y0) / sw);
    return c < 0 || r < 0 || c >= nx || r >= ny ? -1 : r * nx + c;
  };
  const along = (a, b, visit) => {
    const k = Math.max(1, Math.ceil(metres(a, b) / (sw * 0.8)));
    let last = -1;
    for (let j = 1; j <= k; j++) {
      const i = cellAt(a[0] + ((b[0] - a[0]) * j) / k, a[1] + ((b[1] - a[1]) * j) / k);
      if (i >= 0 && i !== last) visit((last = i));
    }
  };
  const flights = Array.from({ length: drones }, () => new Flight(home, battery));
  const floor = 0.02 / (nx * ny);
  for (let guard = 0; left > 0.01 && guard < 6000; guard++) {
    const f = flights.reduce((a, b) => (b.t < a.t ? b : a));
    if (f.t > FLIGHT.horizonMin * 60) break;
    const others = flights.filter((o) => o !== f).map((o) => o.pos);
    const from = f.pos;
    let best = -1;
    let bestScore = 0;
    for (let i = 0; i < mass.length; i++) {
      if (mass[i] <= floor) continue;
      const to = centre(i);
      const d = metres(from, to);
      if (d < 1) { mass[i] = 0; continue; }
      if (!f.canReach(to)) continue;
      let gain = 0;
      if (d < sw * 1.6) gain = mass[i];
      else along(from, to, (j) => { gain += mass[j]; });
      let score = gain / (d + 40);
      if (others.some((o) => metres(o, to) < 450)) score *= 0.35; // keep the drones apart
      if (score > bestScore) { bestScore = score; best = i; }
    }
    if (best < 0) {
      if (f.used < 1) break;
      f.swap();
      continue;
    }
    const to = centre(best);
    along(from, to, (j) => { left -= mass[j]; mass[j] = 0; });
    f.go(to);
  }
  return done(flights);
}

/** Back-and-forth lines over the same box, split into strips when there are several drones. */
export function planLawnmower(terrain, box, { home, drones, battery }) {
  const sw = FLIGHT.swath;
  const flights = Array.from({ length: drones }, () => new Flight(home, battery));
  const lines = Math.max(1, Math.round((box.y1 - box.y0) / sw));
  flights.forEach((f, k) => {
    const from = Math.round((lines * k) / drones);
    const to = Math.round((lines * (k + 1)) / drones);
    outer: for (let l = from; l < to; l++) {
      const y = box.y0 + (l + 0.5) * sw;
      const n = Math.ceil((box.x1 - box.x0) / 300);
      for (let j = 0; j <= n; j++) {
        const u = (l - from) % 2 ? 1 - j / n : j / n;
        const p = [box.x0 + sw / 2 + u * (box.x1 - box.x0 - sw), y];
        if (!f.canReach(p)) f.swap();
        if (!f.canReach(p) || f.t > FLIGHT.horizonMin * 60) break outer;
        f.go(p);
      }
    }
  });
  return done(flights);
}

/** First minute each cell is seen from above. Unseen cells hold 9999. */
export function coverTimes(heat, routes, swath = FLIGHT.swath) {
  const { rows, cols, step } = heat;
  const seen = new Float32Array(rows * cols).fill(9999);
  const reach = swath / 2 + 4; // a little over, so rounding leaves no gaps between strips
  const k = Math.ceil(reach / step);
  for (const { points } of routes) {
    for (let i = 1; i < points.length; i++) {
      const a = points[i - 1];
      const b = points[i];
      const n = Math.max(1, Math.ceil(metres([a.x, a.y], [b.x, b.y]) / (swath / 4)));
      for (let j = 0; j <= n; j++) {
        const u = j / n;
        const x = a.x + (b.x - a.x) * u;
        const y = a.y + (b.y - a.y) * u;
        const t = a.t + (b.t - a.t) * u;
        const c0 = Math.floor(x / step);
        const r0 = Math.floor(y / step);
        for (let r = Math.max(0, r0 - k); r <= Math.min(rows - 1, r0 + k); r++) {
          for (let c = Math.max(0, c0 - k); c <= Math.min(cols - 1, c0 + k); c++) {
            const q = r * cols + c;
            if (t < seen[q] && Math.hypot((c + 0.5) * step - x, (r + 0.5) * step - y) <= reach) seen[q] = t;
          }
        }
      }
    }
  }
  return seen;
}

/** Everything the screens need to know about one set of routes. */
export function assess(heat, routes, swath) {
  const seen = coverTimes(heat, routes, swath);
  const end = Math.max(...routes.map((r) => r.points[r.points.length - 1].t));
  const byMinute = new Float32Array(Math.ceil(end) + 1);
  for (let i = 0; i < seen.length; i++) if (seen[i] < 9999) byMinute[Math.min(byMinute.length - 1, Math.ceil(seen[i]))] += heat.p[i];
  for (let i = 1; i < byMinute.length; i++) byMinute[i] += byMinute[i - 1];
  const distance = routes.reduce((sum, r) => sum + r.points.reduce((d, q, i, a) => (i ? d + Math.hypot(q.x - a[i - 1].x, q.y - a[i - 1].y) : 0), 0), 0);
  return { routes, seen, end, byMinute, distance };
}

export const shareAt = (plan, t, curve = plan.byMinute) => {
  const i = Math.max(0, Math.min(curve.length - 1, t));
  const a = Math.floor(i);
  const b = Math.min(curve.length - 1, a + 1);
  return curve[a] + (curve[b] - curve[a]) * (i - a);
};

/** "31–38": both ends as whole numbers out of 100, or one number when they round to the same. */
export function range(low, high, dash = '–') {
  const [a, b] = [low, high].map((v) => Math.round(v * 100));
  return a === b ? `${b}` : `${a}${dash}${b}`;
}

/** The chance found by minute t. The low end gives one chance to spot someone under trees, the high end a new one each pass. */
export const rangeAt = (plan, t) => `${range(shareAt(plan, t, plan.byMinuteLow), shareAt(plan, t))}%`;

/** Where a drone is at minute t: position, heading, battery left and whether it is swapping. */
export function droneAt(route, t, battery) {
  const q = route.points;
  let hi = q.length - 1;
  if (t >= q[hi].t) return { x: q[hi].x, y: q[hi].y, heading: 0, state: 'landed', i: hi, battery: 0 };
  let lo = 0;
  while (hi - lo > 1) {
    const mid = (lo + hi) >> 1;
    if (q[mid].t <= t) lo = mid;
    else hi = mid;
  }
  const a = q[lo];
  const b = q[hi];
  const u = b.t > a.t ? (t - a.t) / (b.t - a.t) : 0;
  const swap = route.swaps.find((s) => t >= s.from && t < s.to);
  const since = route.swaps.reduce((m, s) => (s.to <= t ? s.to : m), 0);
  return {
    x: a.x + (b.x - a.x) * u, y: a.y + (b.y - a.y) * u,
    heading: Math.atan2(b.y - a.y, b.x - a.x), state: swap ? 'swapping' : 'flying', i: lo,
    battery: swap ? 0 : Math.max(0, 1 - (t - since) / battery),
  };
}

/** Repeatable random numbers. */
export function random(seed) {
  let s = seed >>> 0;
  return () => {
    s = (s + 0x6d2b79f5) >>> 0;
    let t = Math.imul(s ^ (s >>> 15), 1 | s);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

/** A pretend lost person, placed at random according to the heat map. */
export function drawPerson(heat, rnd) {
  // The planner's own cells when we have them: a very likely one, moved by half a cell, would change the odds.
  const from = heat.own ?? heat;
  let u = rnd();
  let i = 0;
  while (i < from.p.length - 1 && (u -= from.p[i]) > 0) i++;
  const c = (i % from.cols) + rnd();
  const r = Math.floor(i / from.cols) + rnd();
  const [x, y] = heat.own ? heat.own.place(c, r) : [c * heat.step, r * heat.step];
  const cell = Math.min(heat.rows - 1, Math.floor(y / heat.step)) * heat.cols + Math.min(heat.cols - 1, Math.floor(x / heat.step));
  return { cell, x, y, luck: 1 - rnd() };
}

/**
 * The opening example for the side-by-side, and the odds to show beside it.
 *
 * The odds come from 4,000 random people. When TRACE is often the only one to find
 * someone, the example is one of those; otherwise it is someone both find. Either way it
 * is the person nearest that group's median times, and at least `apart` metres from the last-seen point.
 */
export function pickExample(plan, other, rnd, apart = 300) {
  const everyone = Array.from({ length: 4000 }, () => drawPerson(plan.heat, rnd))
    .map((who) => ({ who, a: foundAt(plan.smart, who), b: foundAt(other, who) }));
  const alone = everyone.filter((q) => q.a != null && q.b == null);
  const both = everyone.filter((q) => q.a != null && q.b != null);
  const otherAlone = everyone.filter((q) => q.a == null && q.b != null);
  const once = everyone.filter((q) => foundAt(plan.smart, q.who, true) == null && foundAt(other, q.who, true) != null);
  const middle = (list) => [...list].sort((x, y) => x - y)[list.length >> 1];
  const odds = {
    alone: alone.length / 4000, both: both.length / 4000, other: otherAlone.length / 4000, otherOnce: once.length / 4000,
    lead: both.length ? middle(both.map((q) => q.b - q.a)) : 0,
  };
  const [sx, sy] = plan.request.lastSeen;
  const away = (q) => Math.hypot(q.who.x - sx, q.who.y - sy) >= apart;
  const enough = (alone.length + both.length + otherAlone.length) / 4;
  const group = [alone.length >= enough ? alone : both, both, alone, otherAlone].map((g) => g.filter(away)).find((g) => g.length);
  if (!group) return { person: drawPerson(plan.heat, rnd), odds };
  const off = ['a', 'b'].map((k) => {
    const m = middle(group.map((q) => q[k] ?? 0)) || 1;
    return (q) => ((q[k] ?? 0) - m) / m;
  });
  const [example] = group.sort((x, y) => Math.hypot(...off.map((f) => f(x))) - Math.hypot(...off.map((f) => f(y))));
  return { person: example.who, odds };
}

/**
 * How brightly to draw each cell, 0 to 1, by share of the likelihood: the likeliest ground
 * that adds up to half is bright, the next 30% is dim, and the rest is nearly clear.
 */
export function glow({ p }) {
  const order = Uint32Array.from(p.keys()).sort((i, j) => p[j] - p[i]);
  const out = new Float32Array(p.length);
  let sum = 0;
  for (const i of order) {
    out[i] = sum < 0.5 ? 1 - 0.9 * sum : sum < 0.8 ? 0.4 - (sum - 0.5) * 0.9 : Math.max(0, 0.09 - (sum - 0.8) * 0.6);
    sum += p[i];
    if (sum > 0.96) break;
  }
  return out;
}

/** Every minute a drone gets a fresh look at a spot: again only after a minute out of view. */
function looksAt(plan, { x, y }) {
  const times = [];
  for (const { points } of plan.routes) {
    let last = -Infinity;
    for (let i = 1; i < points.length; i++) {
      const a = points[i - 1];
      const b = points[i];
      const dx = b.x - a.x;
      const dy = b.y - a.y;
      const len = dx * dx + dy * dy;
      if (!len) continue;
      // The stretch of this leg within camera reach of the spot.
      const mid = ((x - a.x) * dx + (y - a.y) * dy) / len;
      const off = ((plan.stats?.swath_m ?? FLIGHT.swath) / 2) ** 2 - (a.x + mid * dx - x) ** 2 - (a.y + mid * dy - y) ** 2;
      if (off < 0) continue;
      const half = Math.sqrt(off / len);
      const from = Math.max(0, mid - half);
      const to = Math.min(1, mid + half);
      if (from > to) continue;
      const t = a.t + (b.t - a.t) * from;
      if (t - last > 1) times.push(t);
      last = a.t + (b.t - a.t) * to;
    }
  }
  return times.sort((p, q) => p - q);
}

const answers = new WeakMap(); // plan, then person, to the minutes they are in view

/**
 * The minute a plan finds a person, or null. Real plans can fly over someone and miss them.
 * With `once`, someone under trees who is missed on the first pass is never found.
 */
export function foundAt(plan, person, once = false) {
  if (!plan.spotChance) return plan.seen[person.cell] < 9999 ? plan.seen[person.cell] : null;
  if (!answers.has(plan)) answers.set(plan, new WeakMap());
  const known = answers.get(plan);
  if (!known.has(person)) known.set(person, looksAt(plan, person));
  // The same luck for every plan, as in scripts/run_benchmark.py.
  const chance = plan.spotChance(person.x, person.y);
  const misses = Math.floor(Math.log(person.luck) / Math.log(1 - chance));
  if (once && misses && chance === FLIGHT.seeTrees) return null;
  return known.get(person)[misses] ?? null;
}

/** The whole preview pipeline for one request. */
export function planLocally(terrain, request) {
  const heat = predict(terrain, request);
  const box = searchBox(terrain, heat, request.lastSeen);
  return {
    source: 'sample', request, heat, box,
    smart: assess(heat, planSmart(terrain, heat, box, request)),
    lawn: assess(heat, planLawnmower(terrain, box, request)),
  };
}
