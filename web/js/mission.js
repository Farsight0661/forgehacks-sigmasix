// Turns a planned route into QGroundControl .plan files, one for each battery.
// Same layout as sarplanner/mission/export.py.

import { toLonLat } from './backend.js';
import { FLIGHT } from './model.js';

const round = (v, n) => Number(v.toFixed(n));

export function missionFiles(terrain, plan, home) {
  const ground = terrain.elevation(...home);
  const [hlon, hlat] = toLonLat(terrain, ...home).map((v) => round(v, 7));
  return plan.routes.flatMap((route, d) => {
    const cuts = [0, ...route.swaps.map((s) => s.to), Infinity];
    return cuts.slice(0, -1).map((from, k) => {
      const to = route.swaps[k]?.from ?? Infinity;
      const leg = route.points.filter((q) => q.t >= from - 1e-6 && q.t <= to + 1e-6);
      if (leg.length < 3) return null;
      const items = [[22, [0, 0, 0, null], hlat, hlon, FLIGHT.agl]];
      for (let i = 1; i < leg.length - 1; i++) {
        const a = leg[i - 1];
        const b = leg[i];
        const n = Math.max(1, Math.ceil(Math.hypot(b.x - a.x, b.y - a.y) / 100));
        for (let j = 1; j <= n; j++) {
          const x = a.x + ((b.x - a.x) * j) / n;
          const y = a.y + ((b.y - a.y) * j) / n;
          let top = -Infinity; // clear the highest ground nearby, not only the ground below
          for (const dx of [-80, 0, 80]) for (const dy of [-80, 0, 80]) top = Math.max(top, terrain.elevation(x + dx, y + dy));
          const [lon, lat] = toLonLat(terrain, x, y);
          items.push([16, [0, 0, 0, null], round(lat, 7), round(lon, 7), round(top + FLIGHT.agl - ground, 1)]);
        }
      }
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

/** Save one file. Inside Claude's page viewer that goes through its own save prompt. */
export async function save(file) {
  const downloads = window.claude?.use ? await window.claude.use('downloads') : null;
  if (downloads) return downloads.save({ filename: file.name, data: file.text });
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob([file.text], { type: 'application/json' }));
  a.download = file.name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 5000);
}
