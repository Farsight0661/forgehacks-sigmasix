// Makes the stand-in web/data/benchmark.json from the in-browser sample planner.
// Run with:  node web/tools/sample_benchmark.mjs
// The Python batch test overwrites this file with real results ("sample": false).

import { readFileSync, writeFileSync } from 'node:fs';
import { drawPerson, foundAt, planLocally, prepareTerrain, random } from '../js/model.js';

const path = (p) => new URL(`../data/${p}`, import.meta.url);
const terrain = prepareTerrain(JSON.parse(readFileSync(path('terrain.json'))));
const rnd = random(2026);
const HORIZON = 180;
const runs = [];
for (const hours of [1, 3, 6, 12]) {
  for (const subject of ['hiker', 'child', 'elderly']) {
    for (let k = 0; k < 5; k++) {
      let lastSeen;
      do lastSeen = [1800 + rnd() * (terrain.width - 3600), 1800 + rnd() * (terrain.height - 3600)];
      while (terrain.lakeAt(...lastSeen));
      const home = [lastSeen[0] + 120, lastSeen[1] + 120];
      const plan = planLocally(terrain, { lastSeen, home, subject, hours, drones: 1, battery: 25 });
      for (let i = 0; i < 20; i++) {
        const who = drawPerson(plan.heat, rnd);
        const cut = (t) => (t != null && t <= HORIZON ? t : null);
        runs.push({ hours, a: cut(foundAt(plan.smart, who)), b: cut(foundAt(plan.lawn, who)) });
      }
    }
  }
}
const median = (list) => {
  const v = list.map((t) => t ?? Infinity).sort((x, y) => x - y)[Math.floor(list.length / 2)];
  return Number.isFinite(v) ? Number(v.toFixed(1)) : null;
};
const minutes = Array.from({ length: HORIZON + 1 }, (_, i) => i);
const found = (key) => minutes.map((m) => Number((runs.filter((r) => r[key] != null && r[key] <= m).length / runs.length).toFixed(4)));
const out = {
  sample: true, n: runs.length, horizon_min: HORIZON, minutes, found_smart: found('a'), found_lawnmower: found('b'),
  median_min_smart: median(runs.map((r) => r.a)), median_min_lawnmower: median(runs.map((r) => r.b)),
  faster_share: runs.filter((r) => (r.a ?? Infinity) < (r.b ?? Infinity)).length / runs.length,
  groups: [1, 3, 6, 12].map((h) => {
    const g = runs.filter((r) => r.hours === h);
    return { label: h === 1 ? '1 hour' : `${h} hours`, median_min_smart: median(g.map((r) => r.a)), median_min_lawnmower: median(g.map((r) => r.b)) };
  }),
  notes: 'Each search drops a simulated lost person on real Bear Lake terrain. Both flights use one drone, a 25-minute battery, a 3-minute battery swap and the same search box, for up to 3 hours. In this sample the people are placed using the same map TRACE plans with, which favours TRACE.',
};
writeFileSync(path('benchmark.json'), JSON.stringify(out));
console.log(out.n, out.median_min_smart, out.median_min_lawnmower, out.faster_share, out.groups);
