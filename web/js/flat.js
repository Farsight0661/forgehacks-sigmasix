// Small flat maps for the landing page, drawn on a 2D canvas from the same data.

const cache = new Map();

/** Contour lines at one height, as a list of short segments (marching squares). */
function contour(g, level) {
  if (cache.has(level)) return cache.get(level);
  const out = [];
  const { rows, cols, step, z } = g;
  for (let r = 0; r < rows - 1; r++) {
    for (let c = 0; c < cols - 1; c++) {
      const v = [z[r * cols + c], z[r * cols + c + 1], z[(r + 1) * cols + c + 1], z[(r + 1) * cols + c]];
      const at = [[c, r], [c + 1, r], [c + 1, r + 1], [c, r + 1]];
      const hits = [];
      for (let e = 0; e < 4; e++) {
        const a = v[e];
        const b = v[(e + 1) % 4];
        if (a > level !== b > level) {
          const u = (level - a) / (b - a);
          const [p, q] = [at[e], at[(e + 1) % 4]];
          hits.push((p[0] + (q[0] - p[0]) * u + 0.5) * step, (p[1] + (q[1] - p[1]) * u + 0.5) * step);
        }
      }
      for (let k = 0; k + 3 < hits.length; k += 4) out.push(hits.slice(k, k + 4));
    }
  }
  cache.set(level, out);
  return out;
}

const RAMP = [[18, 74, 82], [16, 128, 132], [58, 190, 180], [150, 240, 222]];

export function drawFlat(canvas, terrain, { centre, span, heat, share, seen, time = 0, routes, points = [], ink = '#ff5f1f', minor = 0.45, ground = '#101719', path = '#fff', corridor }) {
  const w = canvas.clientWidth;
  const h = canvas.clientHeight;
  const dpr = Math.min(devicePixelRatio, 2);
  canvas.width = w * dpr;
  canvas.height = h * dpr;
  const g = canvas.getContext('2d');
  const k = (w * dpr) / span;
  g.fillStyle = ground;
  g.fillRect(0, 0, canvas.width, canvas.height);
  g.setTransform(k, 0, 0, k, canvas.width / 2 - centre[0] * k, canvas.height / 2 - centre[1] * k);
  const px = dpr / k;

  if (heat) {
    // Paint the heat map at its own size, then let the browser smooth it up.
    const img = new OffscreenCanvas(heat.cols, heat.rows);
    const ig = img.getContext('2d');
    const data = ig.createImageData(heat.cols, heat.rows);
    const top = share ?? Float32Array.from(heat.p).sort()[Math.floor(heat.p.length * 0.9985)];
    for (let i = 0; i < heat.p.length; i++) {
      const v = Math.min(1, heat.p[i] / top) ** 0.55;
      const done = seen && seen[i] <= time;
      const k = Math.min(2, Math.floor(v * 3));
      const c = RAMP[k].map((a, j) => a + (RAMP[k + 1][j] - a) * (v * 3 - k));
      data.data.set(done ? [140, 152, 154, 70] : [...c, Math.min(1, v * 5) * (90 + v * 165)], i * 4);
    }
    ig.putImageData(data, 0, 0);
    g.imageSmoothingQuality = 'high';
    g.drawImage(img, 0, 0, heat.cols * heat.step, heat.rows * heat.step);
  }

  g.fillStyle = '#0a1c30';
  for (const l of terrain.lakes) {
    g.beginPath();
    l.ring.forEach(([x, y], i) => (i ? g.lineTo(x, y) : g.moveTo(x, y)));
    g.fill();
  }

  g.strokeStyle = ink;
  for (let level = 2440; level < 4020; level += 40) {
    const major = level % 200 === 0;
    g.lineWidth = (major ? 1.5 : 0.8) * px;
    g.globalAlpha = major ? 0.95 : minor;
    g.beginPath();
    for (const [a, b, c, d] of contour(terrain.grid, level + 0.01)) { g.moveTo(a, b); g.lineTo(c, d); }
    g.stroke();
  }
  g.globalAlpha = 1;
  g.lineJoin = g.lineCap = 'round';

  const stroke = (pts, color, width) => {
    g.strokeStyle = color;
    g.lineWidth = width * px;
    g.beginPath();
    pts.forEach(([x, y], i) => (i ? g.lineTo(x, y) : g.moveTo(x, y)));
    g.stroke();
  };
  if (corridor) for (const line of corridor) { stroke(line, '#0b0f10', 7); stroke(line, '#fff', 3); }
  for (const r of routes ?? []) {
    const pts = [];
    for (let i = 0; i < r.points.length; i++) {
      const q = r.points[i];
      if (q.t > time) {
        const p = r.points[i - 1];
        const u = p ? (time - p.t) / (q.t - p.t || 1) : 0;
        if (p) pts.push([p.x + (q.x - p.x) * u, p.y + (q.y - p.y) * u]);
        break;
      }
      pts.push([q.x, q.y]);
    }
    stroke(pts, '#0b0f10', 5);
    stroke(pts, path, 2.4);
    const end = pts[pts.length - 1];
    if (end) points = [...points, { at: end, kind: 'drone' }];
  }
  for (const p of points) {
    const [x, y] = p.at;
    g.save();
    g.translate(x, y);
    g.scale(px, px);
    if (p.kind === 'drone') drone(g);
    else {
      g.beginPath();
      g.arc(0, 0, 6, 0, 7);
      g.fillStyle = '#0b0f10';
      g.fill();
      g.lineWidth = 3;
      g.strokeStyle = '#fff';
      g.stroke();
    }
    g.restore();
  }
}

function drone(g) {
  g.lineWidth = 6;
  for (const [color, width] of [['#0b0f10', 7], ['#fff', 3]]) {
    g.strokeStyle = color;
    g.lineWidth = width;
    g.beginPath();
    g.moveTo(-8, -8); g.lineTo(8, 8); g.moveTo(8, -8); g.lineTo(-8, 8);
    g.stroke();
  }
  for (const [x, y] of [[-9, -9], [9, -9], [-9, 9], [9, 9]]) {
    g.beginPath();
    g.arc(x, y, 5.5, 0, 7);
    g.fillStyle = '#0b0f10';
    g.fill();
    g.lineWidth = 2;
    g.stroke();
  }
  g.fillStyle = '#ff5f1f';
  g.fillRect(-4, -4, 8, 8);
}
