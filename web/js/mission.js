// Turns a planned route into QGroundControl .plan files, one for each battery.
// Same layout as sarplanner/mission/export.py.

import { toLonLat } from './backend.js';
import { FLIGHT } from './model.js';

const round = (v, n) => Number(v.toFixed(n));

/** Safe heights for a preview flight. The Python planner sends its own. */
function heights(terrain, leg, home, ground) {
  // A waypoint at most every 100 m, the flight home included.
  const way = [{ x: home[0], y: home[1], z: ground + FLIGHT.agl }];
  for (let i = 1; i < leg.length; i++) {
    const a = leg[i - 1];
    const b = leg[i];
    const n = Math.max(1, Math.ceil(Math.hypot(b.x - a.x, b.y - a.y) / 100));
    if (a.x === b.x && a.y === b.y) continue;
    for (let j = 1; j <= n; j++) {
      const x = a.x + ((b.x - a.x) * j) / n;
      const y = a.y + ((b.y - a.y) * j) / n;
      way.push({ x, y, z: terrain.elevation(x, y) + FLIGHT.agl });
    }
  }
  // Raise both ends of any stretch that would dip under 100 m above the ground.
  for (let pass = 0; pass < 3; pass++) {
    for (let i = 1; i < way.length; i++) {
      const [a, b] = [way[i - 1], way[i]];
      let short = 0;
      for (let u = 0; u <= 1; u += 0.1) short = Math.max(short, terrain.elevation(a.x + (b.x - a.x) * u, a.y + (b.y - a.y) * u) + FLIGHT.agl - (a.z + (b.z - a.z) * u));
      a.z += short;
      b.z += short;
    }
  }
  return way;
}

export function missionFiles(terrain, plan, home) {
  const ground = plan.homeHeight ?? terrain.elevation(...home);
  const [hlon, hlat] = toLonLat(terrain, ...home).map((v) => round(v, 7));
  return plan.routes.flatMap((route, d) => {
    const cuts = [0, ...route.swaps.map((s) => s.to), Infinity];
    return cuts.slice(0, -1).map((from, k) => {
      const to = route.swaps[k]?.from ?? Infinity;
      const leg = route.points.filter((q) => q.t >= from - 1e-6 && q.t <= to + 1e-6);
      if (leg.length < 3) return null;
      const planned = leg.filter((q) => q.z != null);
      const way = planned.length ? [{ ...planned[0], x: home[0], y: home[1] }, ...planned] : heights(terrain, leg, home, ground);
      const items = way.map(({ x, y, z }, i) => {
        const [lon, lat] = toLonLat(terrain, x, y);
        return [i ? 16 : 22, [0, 0, 0, null], round(lat, 7), round(lon, 7), Math.ceil((z - ground) * 10 - 1e-6) / 10];
      });
      items.push([20, [0, 0, 0, 0], 0, 0, 0]);
      const file = {
        fileType: 'Plan', version: 1, groundStation: 'QGroundControl',
        mission: {
          version: 2, firmwareType: 12, vehicleType: 2, cruiseSpeed: FLIGHT.speed, hoverSpeed: FLIGHT.speed / 2,
          plannedHomePosition: [hlat, hlon, round(ground, 1)],
          items: items.map(([command, params, lat, lon, alt], i) => ({
            type: 'SimpleItem', autoContinue: true, command, doJumpId: i + 1, frame: 3,
            params: [...params, lat, lon, alt], Altitude: alt, AltitudeMode: 1, AMSLAltAboveTerrain: null,
          })),
        },
        geoFence: { circles: [], polygons: [], version: 2 },
        rallyPoints: { points: [], version: 2 },
      };
      const minutes = Math.round(leg[leg.length - 1].t - leg[0].t);
      return { name: `trace_drone${d + 1}_battery${k + 1}.plan`, label: `Drone ${d + 1}, battery ${k + 1}`, detail: `${items.length} steps, ${minutes} min`, text: JSON.stringify(file, null, 2) };
    }).filter(Boolean);
  });
}

/** All the files in one uncompressed .zip. */
export function zip(files) {
  const table = Uint32Array.from({ length: 256 }, (_, n) => { for (let k = 0; k < 8; k++) n = n & 1 ? 0xedb88320 ^ (n >>> 1) : n >>> 1; return n >>> 0; });
  const crc = (b) => { let c = 0xffffffff; for (const v of b) c = table[(c ^ v) & 255] ^ (c >>> 8); return (c ^ 0xffffffff) >>> 0; };
  const record = (...fields) => {
    const out = new DataView(new ArrayBuffer(fields.reduce((n, [size]) => n + size, 0)));
    let at = 0;
    for (const [size, v] of fields) { if (size === 4) out.setUint32(at, v, true); else out.setUint16(at, v, true); at += size; }
    return new Uint8Array(out.buffer);
  };
  const text = new TextEncoder();
  const body = [];
  const index = [];
  let at = 0;
  for (const f of files) {
    const name = text.encode(f.name);
    const data = text.encode(f.text);
    const facts = [[2, 20], [2, 0], [2, 0], [2, 0], [2, 0x5d99], [4, crc(data)], [4, data.length], [4, data.length], [2, name.length], [2, 0]];
    const head = record([4, 0x04034b50], ...facts);
    index.push(record([4, 0x02014b50], [2, 20], ...facts, [2, 0], [2, 0], [2, 0], [4, 0], [4, at]), name);
    body.push(head, name, data);
    at += head.length + name.length + data.length;
  }
  const size = index.reduce((n, b) => n + b.length, 0);
  return new Blob([...body, ...index, record([4, 0x06054b50], [2, 0], [2, 0], [2, files.length], [2, files.length], [4, size], [4, at], [2, 0])], { type: 'application/zip' });
}

/** Save a file. Inside Claude's page viewer that goes through its own save prompt. */
export async function save(name, data) {
  const downloads = window.claude?.use ? await window.claude.use('downloads') : null;
  // That viewer refuses .plan files, so a single mission goes out inside a zip.
  if (downloads && name.endsWith('.plan')) return downloads.save({ filename: name.replace('.plan', '.zip'), data: zip([{ name, text: data }]) });
  if (downloads) return downloads.save({ filename: name, data });
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob([data]));
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 5000);
}
