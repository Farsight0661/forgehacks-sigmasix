// The 3D map: real terrain, orange elevation contours, the likelihood layer,
// flight paths and drones. One canvas draws one or two views of the same ground.

import * as THREE from '../vendor/three.module.min.js';
import { OrbitControls } from '../vendor/OrbitControls.js';
import { glow, droneAt, FLIGHT } from './model.js';

THREE.ColorManagement.enabled = false; // colours below are plain screen colours

const LIFT = 1.25; // heights are drawn 1.25 times taller so valleys read
const FINER = 3; // smoothed pictures have this many cells for each cell of data, each way

/** Smooth curves through a grid (a cubic B-spline), on a finer grid. For drawing only. */
function smooth(data, rows, cols) {
  const steps = Array.from({ length: FINER }, (_, i) => {
    const q = (i + 0.5) / FINER - 0.5;
    const f = q - Math.floor(q);
    const g = 1 - f;
    return { from: Math.floor(q) - 1, w: [g ** 3, 4 - 6 * f * f + 3 * f ** 3, 4 - 6 * g * g + 3 * g ** 3, f ** 3].map((v) => v / 6) };
  });
  const pass = (src, n, across, stride, jump) => { // n cells in a line, across lines
    const out = new Float32Array(src.length * FINER);
    const [s2, j2] = stride === 1 ? [1, jump * FINER] : [stride, jump];
    for (let a = 0; a < across; a++) {
      const row = a * jump;
      for (let i = 0; i < n; i++) {
        for (let k = 0; k < FINER; k++) {
          const { from, w } = steps[k];
          const c = i + from;
          const at = (m) => src[row + (m < 0 ? 0 : m >= n ? n - 1 : m) * stride];
          out[a * j2 + (i * FINER + k) * s2] = w[0] * at(c) + w[1] * at(c + 1) + w[2] * at(c + 2) + w[3] * at(c + 3);
        }
      }
    }
    return out;
  };
  const wide = pass(data, cols, rows, 1, cols);
  return pass(wide, rows, cols * FINER, cols * FINER, 1);
}

/** Heights where the ground starts to get lighter and where it is lightest. Bear Lake's were chosen by eye. */
function lightRange(t) {
  if (!t.id) return [2450, 3900];
  const low = t.elev.reduce((a, b) => Math.min(a, b));
  return [low, Math.max(t.top, low + 400)];
}

const terrainVertex = `
  varying vec2 vUv; varying vec3 vN; varying vec3 vP;
  void main(){ vUv = uv; vN = normal; vP = position;
    gl_Position = projectionMatrix * modelViewMatrix * vec4(position,1.); }`;

const terrainFragment = `
  precision highp float; precision highp sampler2D;
  varying vec2 vUv; varying vec3 vN; varying vec3 vP;
  uniform sampler2D heatA, heatB, seen, marks, elev;
  uniform mat3 placeA, placeB; uniform float cell;
  uniform vec2 heights;
  uniform float mixAB, time, heatOn, contourOn, trailOn, sweep, fade, sharp, shown;
  uniform vec2 centre; uniform vec4 box;
  uniform vec3 eye;
  const vec3 NEON = vec3(1., .373, .122);
  vec3 ramp(float h){
    vec3 a = vec3(.055,.27,.31), b = vec3(.07,.60,.62), c = vec3(.50,.93,.86), d = vec3(.95,1.,.98);
    return h < .4 ? mix(a,b,h/.4) : h < .75 ? mix(b,c,(h-.4)/.35) : mix(c,d,(h-.75)/.25);
  }
  // Widths are in page pixels, so lines look the same at any sharpness.
  float line(float v, float f, float w){ float soft = .5 / sharp; float d = abs(fract(v - .5) - .5) / max(f, 1e-5);
    return (1. - smoothstep(w - soft, w + soft, d)) * (1. - smoothstep(.22, .6, f)); }
  // Height from the smoothed grid: the triangles alone give contours corners.
  float ground(vec2 xz){
    #ifdef BLENDS
    return texture2D(elev, xz / cell / vec2(textureSize(elev, 0))).r;
    #else
    vec2 q = xz / cell - .5, f = fract(q);
    ivec2 last = textureSize(elev, 0) - 1, k = ivec2(floor(q));
    return mix(mix(texelFetch(elev, clamp(k, ivec2(0), last), 0).r, texelFetch(elev, clamp(k + ivec2(1, 0), ivec2(0), last), 0).r, f.x),
      mix(texelFetch(elev, clamp(k + ivec2(0, 1), ivec2(0), last), 0).r, texelFetch(elev, clamp(k + ivec2(1), ivec2(0), last), 0).r, f.x), f.y);
    #endif
  }
  float likely(sampler2D map, mat3 place){ return texture2D(map, (place * vec3(vP.xz, 1.)).xy).r; }
  // The picture holds how far inside the searched strip each place is, so its edge is clean at any zoom.
  float searched(){
    float inner = texture2D(seen, vUv).r - .5, blur = clamp(fwidth(inner), .01, .4);
    return smoothstep(-blur, blur, inner);
  }
  void main(){
    float vH = ground(vP.xz);
    // Metres of height each pixel spans, so every contour is equally thick.
    float climb = length(vec2(dFdx(vH), dFdy(vH))) * sharp;
    vec3 n = normalize(vN);
    float light = clamp(dot(n, normalize(vec3(-.55,.62,-.5))), 0., 1.);
    float high = smoothstep(heights.x, heights.y, vH);
    vec3 col = mix(vec3(.030,.043,.047), vec3(.155,.185,.190), light * (.55 + .45 * high));

    float flown = shown > 0. ? searched() * shown : 0.;
    float h = likely(heatB, placeB);
    if (mixAB < 1.) h = mix(likely(heatA, placeA), h, mixAB);
    float dc = distance(vP.xz, centre);
    h *= smoothstep(0., 500., sweep - dc) * heatOn;
    float live = h * (1. - flown * .93);
    float a = smoothstep(.02, .62, live) * .84;
    vec3 heat = ramp(clamp(live, 0., 1.)) * (.80 + .42 * light);
    col = mix(col, heat, a);
    col = mix(col, col + vec3(.052,.056,.058), flown);

    // Same detail level at any sharpness, or trail dots thin out on dense screens.
    vec4 m = texture2D(marks, vUv, log2(sharp));
    vec3 lake = vec3(.018,.055,.105);
    col = mix(col, lake, smoothstep(.35,.65,m.r));
    col = mix(col, vec3(.13,.27,.42), m.b * .55 * (1. - a) * (1. - m.r));

    float minor = line(vH / 40., climb / 40., .62), major = line(vH / 200., climb / 200., 1.05);
    float ink = max(minor * .40, major * .95) * contourOn * (1. - smoothstep(.35,.65,m.r));
    ink *= mix(1., .62, a);
    col = mix(col, NEON, ink);
    col += NEON * major * .10 * contourOn * (1. - a);

    col = mix(col, vec3(.90,.84,.68), m.g * .8 * trailOn);

    vec2 e = min(vP.xz - box.xy, box.zw - vP.xz);
    float inside = min(e.x, e.y);
    float fw = fwidth(inside) * sharp;
    float edge = 1. - smoothstep(fw * .3, fw * 1.2, abs(inside));
    col = mix(col, vec3(.93), edge * .6 * step(1., box.z));

    float ring = 1. - smoothstep(0., 130., abs(dc - sweep));
    col += vec3(.55,.95,.90) * ring * .55 * step(sweep, 8800.);

    float rim = min(min(vUv.x, 1. - vUv.x), min(vUv.y, 1. - vUv.y));
    float far = smoothstep(0., .07, rim) ;
    float haze = smoothstep(1.15, 2.6, distance(eye, vP) / fade) * .92;
    gl_FragColor = vec4(mix(vec3(.043,.059,.063), pow(col, vec3(.90)), far * (1. - haze)), 1.);
  }`;

const pathVertex = `
  attribute vec3 other; attribute float side, end, t, d;
  uniform vec2 size; uniform float width, leg, time, tail;
  varying float vT, vD, vS, vW;
  void main(){
    vec4 a = projectionMatrix * modelViewMatrix * vec4(position,1.);
    vec4 b = projectionMatrix * modelViewMatrix * vec4(other,1.);
    vec2 pa = a.xy / a.w * size, pb = b.xy / max(b.w,.001) * size;
    // Flights on earlier batteries shrink to a thin grey thread.
    float w = t < leg - .001 ? width * .4 : width;
    // On the home page the line tapers off behind the drone, so only one stretch of it shows.
    w *= 1. - .8 * smoothstep(tail * .3, tail, time - t);
    vec2 dir = normalize((pb - pa) * end + 1e-6);
    vec2 off = vec2(-dir.y, dir.x) * side * w - dir * end * w * .5;
    a.xy += off / size * a.w; a.z -= .00012 * a.w;
    vT = t; vD = d; vS = side; vW = w; gl_Position = a; }`;

const pathFragment = `
  precision highp float;
  varying float vT, vD, vS, vW; uniform float time, leg, next, spacing, tail, shown; uniform vec3 color;
  void main(){
    float old = step(vT, leg - .001);
    float across = abs(vS) * vW;
    float core = max(old, 1. - smoothstep(vW * .5 - .6, vW * .5 + .6, across));
    float ahead = step(time, vT);
    float gap = step(.5, fract(vD / spacing));
    float a = ahead > .5 ? .85 * gap * (1. - smoothstep(next * .4, next, vT - time)) : 1.;
    vec3 c = mix(vec3(.02,.035,.04), mix(color, vec3(.37,.43,.44), old), core);
    a *= mix(.85, 1., core) * step(time - vT, tail) * shown;
    if (a < .02) discard;
    gl_FragColor = vec4(c, a);
  }`;

// Small arrowheads that ride the line and show which way the drone flew.
const arrowVertex = `
  attribute vec3 other; attribute vec2 corner; attribute float t, n;
  uniform vec2 size; uniform float width, leg, time, every;
  varying float vShade;
  void main(){
    vec4 a = projectionMatrix * modelViewMatrix * vec4(position,1.);
    vec4 b = projectionMatrix * modelViewMatrix * vec4(other,1.);
    vec2 dir = normalize(b.xy / b.w * size - a.xy / a.w * size + 1e-6);
    float outer = step(1.5, abs(corner.x));
    vec2 c = corner; c.x -= sign(c.x) * outer;
    float show = step(leg, t) * step(t, time) * step(mod(n, every), .5);
    vec2 off = (dir * c.x + vec2(-dir.y, dir.x) * c.y) * width * mix(2.3, 3.5, outer) * show;
    a.xy += off / size * a.w; a.z -= mix(.00030, .00020, outer) * a.w;
    vShade = outer; gl_Position = a; }`;
const arrowFragment = `
  precision highp float; varying float vShade;
  void main(){ gl_FragColor = vec4(mix(vec3(1.), vec3(.02,.035,.04), vShade), 1.); }`;

/**
 * The ground searched so far, as a picture that grows with the drones. For drawing only.
 * Each dot holds its distance from the edge of the searched strip: 128 is on the edge, more is inside.
 */
class Swept {
  constructor(terrain, routes, swath = FLIGHT.swath) {
    this.routes = routes;
    this.cols = Math.round(terrain.width / 12);
    this.rows = Math.round(terrain.height / 12);
    this.dx = terrain.width / this.cols;
    this.dy = terrain.height / this.rows;
    this.reach = swath / 2 + 7; // a little over, so no hairline gaps show between strips
    this.data = new Uint8Array(this.rows * this.cols);
    this.texture = new THREE.DataTexture(this.data, this.cols, this.rows, THREE.RedFormat);
    this.texture.minFilter = this.texture.magFilter = THREE.LinearFilter;
    this.texture.needsUpdate = true;
    this.time = 0;
    this.next = routes.map(() => 1); // the leg each drone is on
  }

  show(time) {
    if (time === this.time) return;
    if (time < this.time) {
      this.data.fill(0);
      this.time = 0;
      this.next.fill(1);
    }
    this.routes.forEach(({ points }, k) => {
      let i = this.next[k];
      for (; i < points.length && points[i - 1].t < time; i++) {
        const a = points[i - 1];
        const b = points[i];
        const long = b.t - a.t || 1;
        this.sweep(a, b, Math.max(0, (this.time - a.t) / long), Math.min(1, (time - a.t) / long));
        if (b.t > time) break;
      }
      this.next[k] = i;
    });
    this.time = time;
    this.texture.needsUpdate = true;
  }

  /** Add the part of a leg from share u to share v, in short pieces so each touches few dots. */
  sweep(a, b, u, v) {
    const { cols, rows, dx, dy, reach, data } = this;
    const wide = reach + 32;
    const lx = b.x - a.x;
    const ly = b.y - a.y;
    const n = Math.max(1, Math.ceil((Math.hypot(lx, ly) * (v - u)) / 150));
    for (let j = 0; j < n; j++) {
      const from = u + ((v - u) * j) / n;
      const x = a.x + lx * from;
      const y = a.y + ly * from;
      const ex = (lx * (v - u)) / n;
      const ey = (ly * (v - u)) / n;
      const square = ex * ex + ey * ey || 1;
      const c0 = Math.max(0, Math.floor((Math.min(x, x + ex) - wide) / dx));
      const c1 = Math.min(cols - 1, Math.ceil((Math.max(x, x + ex) + wide) / dx));
      const r0 = Math.max(0, Math.floor((Math.min(y, y + ey) - wide) / dy));
      const r1 = Math.min(rows - 1, Math.ceil((Math.max(y, y + ey) + wide) / dy));
      for (let r = r0; r <= r1; r++) {
        for (let c = c0; c <= c1; c++) {
          const px = (c + 0.5) * dx - x;
          const py = (r + 0.5) * dy - y;
          const s = Math.max(0, Math.min(1, (px * ex + py * ey) / square));
          const gap = Math.sqrt((px - ex * s) ** 2 + (py - ey * s) ** 2);
          const value = Math.max(0, Math.min(255, 128 + (reach - gap) * 4));
          if (value > data[r * cols + c]) data[r * cols + c] = value;
        }
      }
    }
  }
}

/**
 * Where to draw a drone: its place averaged over the minutes either side of now. For drawing only.
 * Sped up, the planner's 100 m legs turn several times a second, which looks like shaking.
 */
function glide(route, t, minutes) {
  const N = 12;
  const start = route.points[0].t;
  let x = 0, y = 0, east = 0, south = 0, sum = 0;
  for (let k = -N; k <= N; k++) {
    const p = droneAt(route, Math.max(start, t + (minutes * k) / (N + 1)), 1);
    const w = N + 1 - Math.abs(k);
    x += p.x * w;
    y += p.y * w;
    east += p.x * Math.sign(k) * w;
    south += p.y * Math.sign(k) * w;
    sum += w;
  }
  return { x: x / sum, y: y / sum, east: east / sum, south: south / sum };
}

export class Scene {
  constructor(canvas, terrain) {
    this.canvas = canvas;
    this.terrain = terrain;
    this.renderer = new THREE.WebGLRenderer({ canvas, antialias: true, powerPreference: 'high-performance' });
    // Fine lines look rough at one dot per pixel, so ordinary screens start with extra. Pace takes over from there.
    this.sharpness = Math.min(devicePixelRatio * 1.5, Math.max(1, Math.min(devicePixelRatio, 2)) * 1.5, 2);
    this.renderer.setPixelRatio(this.sharpness);
    this.renderer.setClearColor(0x0b0f10, 1);
    this.renderer.outputColorSpace = THREE.LinearSRGBColorSpace;
    this.scene = new THREE.Scene();
    this.scene.add(new THREE.HemisphereLight(0xffffff, 0x55636a, 2.4));
    const sun = new THREE.DirectionalLight(0xffffff, 2);
    sun.position.set(-3, 5, -3);
    this.scene.add(sun);
    this.camera = new THREE.PerspectiveCamera(34, 1, 60, 40000);
    this.controls = new OrbitControls(this.camera, canvas);
    Object.assign(this.controls, { enableDamping: true, dampingFactor: 0.1, maxPolarAngle: 1.36, minDistance: 1100, maxDistance: 15000, zoomToCursor: true, keyPanSpeed: 60 });
    this.controls.listenToKeyEvents(canvas);
    canvas.addEventListener('keydown', (e) => {
      const by = { '+': 0.85, '=': 0.85, '-': 1.18 }[e.key];
      if (by && this.controls.enabled) this.camera.position.sub(this.controls.target).multiplyScalar(by).add(this.controls.target);
    });
    this.views = [{ plan: null, time: 0, rect: [0, 0, 1, 1] }];
    this.layers = { heat: true, contours: true, paths: true, trails: true };
    this.ray = new THREE.Raycaster();
    this.flight = null;
    this.dt = 0;
    this.still = false; // true holds the rotors, for people who ask for less motion
    this.buildTerrain();
    this.resize();
  }

  /** Show a different place. The caller sets its heat map and plans afterwards. */
  setTerrain(terrain) {
    this.views.forEach((_, i) => this.setPlan(i, null));
    this.scene.remove(this.ground);
    this.ground.geometry.dispose();
    this.ground.material.dispose();
    const { heatA, heatB, marks, elev } = this.uniforms;
    for (const tex of new Set([heatA.value, heatB.value, marks.value, elev.value, this.never])) tex.dispose();
    this.terrain = terrain;
    this.buildTerrain();
  }

  buildTerrain() {
    const t = this.terrain;
    const geo = new THREE.PlaneGeometry(t.width, t.height, t.cols - 1, t.rows - 1);
    geo.rotateX(-Math.PI / 2);
    geo.translate(t.width / 2, 0, t.height / 2);
    const pos = geo.attributes.position;
    for (let i = 0; i < pos.count; i++) pos.setY(i, t.elev[i] * LIFT);
    geo.computeVertexNormals();
    const uv = geo.attributes.uv; // make v run north to south, like every grid and picture here
    for (let i = 0; i < uv.count; i++) uv.setY(i, 1 - uv.getY(i));

    const float = (rows, cols, fill) => {
      const tex = new THREE.DataTexture(new Uint16Array(rows * cols).fill(THREE.DataUtils.toHalfFloat(fill)), cols, rows, THREE.RedFormat, THREE.HalfFloatType);
      tex.minFilter = tex.magFilter = THREE.LinearFilter;
      tex.needsUpdate = true;
      return tex;
    };
    this.makeTexture = float;
    // Exact numbers, read cell by cell in the shader.
    const exact = (rows, cols, data) => {
      const tex = new THREE.DataTexture(data, cols, rows, THREE.RedFormat, THREE.FloatType);
      tex.needsUpdate = true;
      return tex;
    };
    this.exactTexture = exact;
    this.never = new THREE.DataTexture(new Uint8Array(1), 1, 1, THREE.RedFormat);
    this.never.needsUpdate = true;
    const blank = float(1, 1, 0);
    const whole = new THREE.Matrix3().scale(1 / t.width, 1 / t.height);
    this.uniforms = {
      heatA: { value: blank }, heatB: { value: blank }, seen: { value: this.never }, marks: { value: this.drawMarks() },
      elev: { value: exact(t.rows * FINER, t.cols * FINER, smooth(t.elev, t.rows, t.cols)) }, cell: { value: t.width / t.cols / FINER }, placeA: { value: whole }, placeB: { value: whole },
      mixAB: { value: 1 }, time: { value: 0 }, shown: { value: 1 }, heatOn: { value: 1 }, contourOn: { value: 1 }, trailOn: { value: 1 },
      sweep: { value: 20000 }, fade: { value: 1 }, sharp: { value: 1 }, centre: { value: new THREE.Vector2() },
      box: { value: new THREE.Vector4() }, heights: { value: new THREE.Vector2(...lightRange(t)) }, eye: { value: new THREE.Vector3() },
    };
    // Most graphics cards can blend between exact heights themselves, which is quicker.
    const blends = this.renderer.extensions.has('OES_texture_float_linear');
    const elev = this.uniforms.elev.value;
    if (blends) elev.minFilter = elev.magFilter = THREE.LinearFilter;
    const mat = new THREE.ShaderMaterial({ vertexShader: terrainVertex, fragmentShader: terrainFragment, uniforms: this.uniforms, defines: blends ? { BLENDS: 1 } : {} });
    this.ground = new THREE.Mesh(geo, mat);
    this.scene.add(this.ground);
  }

  /** Lakes in red, trails in green, streams in blue: one picture the shader reads. */
  drawMarks() {
    const t = this.terrain;
    const size = Math.min(4096, this.renderer.capabilities.maxTextureSize);
    const c = document.createElement('canvas');
    c.width = c.height = size;
    const g = c.getContext('2d');
    g.fillRect(0, 0, size, size);
    g.scale(size / t.width, size / t.height);
    g.globalCompositeOperation = 'lighter';
    g.lineJoin = g.lineCap = 'round';
    const trace = (line) => line.forEach(([x, y], i) => (i ? g.lineTo(x, y) : g.moveTo(x, y)));
    const strokes = (lines, color, width, dash = []) => {
      g.strokeStyle = color;
      g.lineWidth = width;
      g.setLineDash(dash);
      for (const l of lines) { g.beginPath(); trace(l); g.stroke(); }
    };
    strokes(t.streams, '#00f', 10);
    g.fillStyle = '#f00';
    for (const l of t.lakes) { g.beginPath(); trace(l.ring); g.fill(); }
    strokes(t.roads, '#0f0', 15);
    strokes(t.trails, '#0f0', 7.5, [9, 19]);
    const tex = new THREE.CanvasTexture(c);
    tex.flipY = false;
    tex.anisotropy = 4;
    tex.wrapS = tex.wrapT = THREE.ClampToEdgeWrapping;
    return tex;
  }

  /** Swap in a new heat map; the old one melts into it. */
  setHeat(heat, centre, { sweep = false, instant = false } = {}) {
    const u = this.uniforms;
    // The planner's own cells when there are some: copying them to this page's grid gives ragged edges.
    const map = heat.own ?? heat;
    const light = glow(map);
    // Trails are one cell wide, so lift each cell above its neighbours first or smoothing dims them.
    const { rows, cols } = map;
    const crisp = light.map((v, i) => {
      const c = i % cols;
      const near = ((c ? light[i - 1] : v) + (c < cols - 1 ? light[i + 1] : v) + (light[i - cols] ?? v) + (light[i + cols] ?? v)) / 4;
      return Math.max(0, v + (v - near) * 0.7);
    });
    const fine = smooth(crisp, rows, cols);
    const tex = this.makeTexture(rows * FINER, cols * FINER, 0);
    for (let i = 0; i < fine.length; i++) if (fine[i] > 0.001) tex.image.data[i] = THREE.DataUtils.toHalfFloat(fine[i]);
    tex.needsUpdate = true;
    const old = u.heatA.value;
    u.heatA.value = u.heatB.value;
    u.heatB.value = tex;
    u.placeA.value = u.placeB.value;
    // From metres on the ground to a place in the picture, from three of its corners.
    const [o, e, s] = heat.own ? [[0, 0], [map.cols, 0], [0, map.rows]].map((q) => map.place(...q)) : [[0, 0], [heat.cols * heat.step, 0], [0, heat.rows * heat.step]];
    u.placeB.value = new THREE.Matrix3().set(e[0] - o[0], s[0] - o[0], o[0], e[1] - o[1], s[1] - o[1], o[1], 0, 0, 1).invert();
    if (old !== u.heatA.value) old.dispose();
    u.mixAB.value = instant ? 1 : 0;
    u.centre.value.set(...centre);
    if (sweep) u.sweep.value = 0;
  }

  setBox(box) {
    this.uniforms.box.value.set(...(box ? [box.x0, box.y0, box.x1, box.y1] : [0, 0, 0, 0]));
  }

  /** Where a view's drone is drawn, as a ground position and metres above it. */
  drone(view, k) {
    const { x, y, z } = view.drones[k].position;
    return { at: [x, z], up: (y - this.height(x, z)) / LIFT };
  }

  height(x, y) { return this.terrain.elevation(x, y) * LIFT; }

  /** Where a flight is drawn above the ground. High ones level out small bumps, as a drone would. */
  over(x, y, metres) {
    const here = this.height(x, y);
    if (metres < 60) return here + metres * LIFT;
    let sum = here;
    for (const r of [70, 140]) for (let k = 0; k < 8; k++) sum += this.height(x + r * Math.cos((k * Math.PI) / 4), y + r * Math.sin((k * Math.PI) / 4));
    return Math.max(sum / 17 + metres * LIFT, here + metres * LIFT * 0.5);
  }

  /** Load a plan into a view: its searched-cells picture, its lines and its drones. */
  setPlan(index, plan, { color = 0xffffff, alt = FLIGHT.agl } = {}) {
    const view = (this.views[index] ??= { rect: [0, 0, 1, 1], time: 0 });
    if (view.group) {
      this.scene.remove(view.group);
      view.group.traverse((o) => o.geometry?.dispose());
      view.seen?.dispose();
    }
    Object.assign(view, { plan, alt, group: null, swept: null, seen: null, drones: [], arrows: [] });
    if (!plan) return;
    view.swept = new Swept(this.terrain, plan.routes, plan.stats?.swath_m);
    view.seen = view.swept.texture;
    view.group = new THREE.Group();
    view.paths = plan.routes.map((r) => {
      const mesh = this.buildPath(r, color, alt);
      const arrows = this.buildArrows(r, alt, mesh.material.uniforms);
      view.group.add(mesh, arrows);
      view.arrows.push(arrows);
      return mesh;
    });
    view.drones = plan.routes.map(() => {
      const d = buildDrone();
      view.group.add(d);
      return d;
    });
    this.scene.add(view.group);
  }

  buildArrows(route, metres, shared) {
    const q = route.points;
    const position = [], other = [], corner = [], t = [], n = [];
    let count = 0;
    let since = 120;
    for (let i = 1; i < q.length; i++) {
      const a = q[i - 1];
      const b = q[i];
      const len = Math.hypot(b.x - a.x, b.y - a.y);
      for (let s = 240 - since; s < len; s += 240) {
        const at = (m) => { const u = Math.min(1, m / len); const x = a.x + (b.x - a.x) * u; const y = a.y + (b.y - a.y) * u; return [x, this.over(x, y, metres), y]; };
        const here = at(s);
        const there = [here[0] + ((b.x - a.x) / len) * 30, here[1], here[2] + ((b.y - a.y) / len) * 30];
        // Two triangles: a dark one behind (corner x beyond 1.5) and a white one on top.
        for (const c of [[-1.8, -0.9], [2.1, 0], [-1.8, 0.9], [-0.8, -0.9], [1.1, 0], [-0.8, 0.9]]) {
          position.push(...here);
          other.push(...there);
          corner.push(...c);
          t.push(a.t + (b.t - a.t) * (s / len));
          n.push(count);
        }
        count++;
      }
      since = (since + len) % 240;
    }
    const geo = new THREE.BufferGeometry();
    for (const [name, arr, k] of [['position', position, 3], ['other', other, 3], ['corner', corner, 2], ['t', t, 1], ['n', n, 1]]) geo.setAttribute(name, new THREE.Float32BufferAttribute(arr, k));
    const mesh = new THREE.Mesh(geo, new THREE.ShaderMaterial({
      vertexShader: arrowVertex, fragmentShader: arrowFragment, side: THREE.DoubleSide, uniforms: { ...shared, every: { value: 2 } },
    }));
    mesh.frustumCulled = false;
    mesh.renderOrder = 3;
    return mesh;
  }

  buildPath(route, color, metres) {
    const pts = [];
    let run = 0;
    const q = route.points;
    for (let i = 0; i < q.length; i++) {
      const a = q[Math.max(0, i - 1)];
      const b = q[i];
      const len = Math.hypot(b.x - a.x, b.y - a.y);
      const n = i ? Math.max(1, Math.ceil(len / 60)) : 1;
      for (let j = i ? 1 : n; j <= n; j++) {
        const u = j / n;
        const x = a.x + (b.x - a.x) * u;
        const y = a.y + (b.y - a.y) * u;
        pts.push({ x, y, z: this.over(x, y, metres), t: a.t + (b.t - a.t) * u, d: run + len * u });
      }
      run += len;
    }
    const N = pts.length - 1;
    const f = (k) => new Float32Array(N * 4 * k);
    const position = f(3), other = f(3), side = f(1), end = f(1), t = f(1), d = f(1);
    const index = new Uint32Array(N * 6);
    for (let i = 0; i < N; i++) {
      for (let v = 0; v < 4; v++) {
        const k = i * 4 + v;
        const own = pts[i + (v >> 1)];
        const far = pts[i + 1 - (v >> 1)];
        position.set([own.x, own.z, own.y], k * 3);
        other.set([far.x, far.z, far.y], k * 3);
        side[k] = v & 1 ? 1 : -1;
        end[k] = v >> 1 ? -1 : 1;
        t[k] = own.t;
        d[k] = own.d;
      }
      index.set([0, 1, 2, 2, 1, 3].map((o) => i * 4 + o), i * 6);
    }
    const geo = new THREE.BufferGeometry();
    for (const [name, arr, k] of [['position', position, 3], ['other', other, 3], ['side', side, 1], ['end', end, 1], ['t', t, 1], ['d', d, 1]]) geo.setAttribute(name, new THREE.BufferAttribute(arr, k));
    geo.setIndex(new THREE.BufferAttribute(index, 1));
    const mesh = new THREE.Mesh(geo, new THREE.ShaderMaterial({
      vertexShader: pathVertex, fragmentShader: pathFragment, transparent: true, side: THREE.DoubleSide, depthWrite: false,
      uniforms: { size: { value: new THREE.Vector2(1, 1) }, width: { value: 4 }, time: { value: 0 }, leg: { value: 0 }, next: { value: 8 }, spacing: { value: 80 }, tail: { value: 1e6 }, shown: { value: 1 }, color: { value: new THREE.Color(color) } },
    }));
    mesh.frustumCulled = false;
    mesh.renderOrder = 2;
    return mesh;
  }

  /** Move the camera so it looks at a spot. heading 0 looks north; tilt 0 is straight down. */
  look({ x, y, distance, tilt = 0.8, heading = 0, seconds = 0, shift = [0, 0] }) {
    const target = new THREE.Vector3(x, this.height(x, y), y);
    const pol = Math.max(0.001, tilt);
    const position = target.clone().add(new THREE.Vector3(
      Math.sin(pol) * Math.sin(heading), Math.cos(pol), Math.sin(pol) * Math.cos(heading)).multiplyScalar(distance));
    const to = { target, position, shift };
    if (!seconds) {
      this.flight = null;
      this.controls.target.copy(target);
      this.camera.position.copy(position);
      this.shift = shift;
      this.camera.lookAt(target);
      return;
    }
    this.flight = { from: { target: this.controls.target.clone(), position: this.camera.position.clone(), shift: this.shift ?? [0, 0] }, to, t: 0, seconds };
  }

  setSharpness(v) {
    this.sharpness = v;
    this.renderer.setPixelRatio(this.sharpness);
  }

  resize() {
    const w = this.canvas.clientWidth || 1;
    const h = this.canvas.clientHeight || 1;
    if (w === this.w && h === this.h) return;
    this.w = w;
    this.h = h;
    this.renderer.setSize(w, h, false);
  }

  /** Pixel rectangle of a view, top-left origin. */
  rect(view) {
    const [x, y, w, h] = view.rect;
    return { x: x * this.w, y: y * this.h, w: w * this.w, h: h * this.h };
  }

  frameCamera(view) {
    const r = this.rect(view);
    this.camera.aspect = r.w / r.h;
    // shift slides the picture sideways so a side panel never covers the subject.
    const [sx, sy] = this.shift ?? [0, 0];
    this.camera.setViewOffset(r.w, r.h, -sx * r.w, -sy * r.h, r.w, r.h);
    this.camera.updateProjectionMatrix();
    return r;
  }

  /** Where a ground position lands on screen in a view, or null when it is off screen. */
  project(view, x, y, up = 0) {
    const r = this.frameCamera(view);
    const v = new THREE.Vector3(x, this.height(x, y) + up * LIFT, y).project(this.camera);
    if (v.z > 1 || Math.abs(v.x) > 1.02 || Math.abs(v.y) > 1.02) return null;
    return { x: r.x + ((v.x + 1) / 2) * r.w, y: r.y + ((1 - v.y) / 2) * r.h, depth: v.z };
  }

  /** The ground position under a pixel. */
  pick(px, py) {
    const view = this.views.find((v) => { const r = this.rect(v); return px >= r.x && px <= r.x + r.w && py >= r.y && py <= r.y + r.h; });
    if (!view) return null;
    const r = this.frameCamera(view);
    this.camera.updateMatrixWorld();
    this.ray.setFromCamera(new THREE.Vector2(((px - r.x) / r.w) * 2 - 1, 1 - ((py - r.y) / r.h) * 2), this.camera);
    // March along the ray: far quicker than testing 340,000 triangles.
    const { origin, direction } = this.ray.ray;
    let last = 0;
    for (let s = 0; s < 30000; s += 40) {
      const p = origin.clone().addScaledVector(direction, s);
      if (p.y < this.terrain.top * LIFT + 1 && p.x > 0 && p.z > 0 && p.x < this.terrain.width && p.z < this.terrain.height && p.y < this.height(p.x, p.z)) {
        for (let k = 0, lo = last, hi = s; k < 8; k++) {
          const mid = (lo + hi) / 2;
          p.copy(origin).addScaledVector(direction, mid);
          if (p.y < this.height(p.x, p.z)) hi = mid; else lo = mid;
        }
        return [p.x, p.z];
      }
      last = s;
    }
    return null;
  }

  step(dt) {
    this.dt = dt;
    const u = this.uniforms;
    u.mixAB.value = Math.min(1, u.mixAB.value + dt * 3.2);
    if (u.sweep.value < 20000) u.sweep.value += dt * (2600 + u.sweep.value * 1.6);
    if (this.flight) {
      const f = this.flight;
      f.t = Math.min(1, f.t + dt / f.seconds);
      const e = f.t < 0.5 ? 4 * f.t ** 3 : 1 - (-2 * f.t + 2) ** 3 / 2;
      this.controls.target.lerpVectors(f.from.target, f.to.target, e);
      this.camera.position.lerpVectors(f.from.position, f.to.position, e);
      this.shift = f.from.shift.map((a, i) => a + (f.to.shift[i] - a) * e);
      this.camera.lookAt(this.controls.target);
      if (f.t >= 1) this.flight = null;
    } else this.controls.update();
    const floor = this.height(Math.min(this.terrain.width, Math.max(0, this.camera.position.x)), Math.min(this.terrain.height, Math.max(0, this.camera.position.z))) + 260;
    if (this.camera.position.y < floor) this.camera.position.y = floor;
  }

  render(battery = 25) {
    const u = this.uniforms;
    const L = this.layers;
    const gl = this.renderer;
    u.heatOn.value = L.heat ? 1 : 0;
    u.contourOn.value = L.contours ? 1 : 0;
    u.trailOn.value = L.trails ? 1 : 0;
    u.sharp.value = this.sharpness;
    u.eye.value.copy(this.camera.position);
    u.fade.value = this.camera.position.distanceTo(this.controls.target);
    gl.setScissorTest(true);
    for (const v of this.views) {
      const r = this.frameCamera(v);
      gl.setViewport(r.x, this.h - r.y - r.h, r.w, r.h);
      gl.setScissor(r.x, this.h - r.y - r.h, r.w, r.h);
      v.swept?.show(v.time);
      u.seen.value = v.seen ?? this.never;
      u.time.value = v.time;
      u.shown.value = v.shown ?? 1;
      for (const o of this.views) if (o.group) o.group.visible = o === v;
      if (v.group) {
        const reach = this.camera.position.distanceTo(this.controls.target);
        v.paths.forEach((p, k) => {
          p.visible = L.paths && (v.only == null || v.only === k);
          v.arrows[k].visible = p.visible && !v.sparse;
          p.material.uniforms.tail.value = v.tail ?? 1e6;
          p.material.uniforms.shown.value = v.shown ?? 1;
          const back = v.plan.routes[k].swaps.reduce((m, s) => (s.to <= v.time ? s.to : m), 0);
          p.material.uniforms.leg.value = back;
          v.arrows[k].material.uniforms.every.value = Math.max(1, Math.round((reach / 2600) * (900 / r.h)));
          p.material.uniforms.size.value.set(r.w / 2, r.h / 2);
          p.material.uniforms.width.value = v.sparse ? 2.4 : r.w < 500 ? 2.6 : 3.6;
          p.material.uniforms.time.value = v.time;
          p.material.uniforms.next.value = v.next ?? 8;
          p.material.uniforms.spacing.value = Math.max(40, reach / 55);
        });
        // Round corners by at most about 12 pixels, so a drone never looks off its line.
        const near = Math.min(v.glide ?? 0.3, (reach / r.h) * 0.05);
        v.plan.routes.forEach((route, i) => {
          const at = droneAt(route, v.time, battery);
          const d = v.drones[i];
          const { x, y, east, south } = glide(route, v.time, near);
          d.position.set(x, this.over(x, y, v.alt), y);
          d.visible = v.only == null || v.only === i;
          const dist = this.camera.position.distanceTo(d.position);
          d.scale.setScalar((dist * 0.62 * (v.droneSize ?? 46) * Math.max(0.001, v.shown ?? 1)) / r.h);
          if (at.state === 'flying' && Math.hypot(east, south) > 5) {
            // Turn into a corner instead of snapping round it.
            const aim = -Math.atan2(south, east) - d.rotation.y;
            const turn = Math.atan2(Math.sin(aim), Math.cos(aim));
            const most = 4 * this.dt;
            d.rotation.y += this.dt && d.userData.flown ? Math.max(-most, Math.min(most, turn * (1 - Math.exp(-6 * this.dt)))) : turn;
            d.userData.flown = true;
          }
          if (!this.still) d.userData.spin.forEach((b, k) => { b.rotation.y += (k % 2 ? 24 : -24) * this.dt; });
        });
      }
      gl.render(this.scene, this.camera);
    }
    gl.setScissorTest(false);
  }
}

/** A small quadcopter, one unit wide. Nose points along +x. */
function buildDrone() {
  const g = new THREE.Group();
  const shell = new THREE.MeshLambertMaterial({ color: 0xf4f6f4 });
  const dark = new THREE.MeshLambertMaterial({ color: 0x20282b });
  const neon = new THREE.MeshBasicMaterial({ color: 0xff5f1f });
  const add = (geo, mat, x, y, z, ry = 0) => {
    const m = new THREE.Mesh(geo, mat);
    m.position.set(x, y, z);
    m.rotation.y = ry;
    g.add(m);
    return m;
  };
  add(new THREE.BoxGeometry(0.44, 0.15, 0.27), shell, 0, 0.02, 0);
  add(new THREE.BoxGeometry(0.14, 0.12, 0.2), neon, 0.24, 0.02, 0);
  add(new THREE.SphereGeometry(0.06, 12, 8), dark, 0.13, -0.08, 0);
  g.userData.spin = [];
  for (const [i, a] of [Math.PI / 4, -Math.PI / 4, (3 * Math.PI) / 4, (-3 * Math.PI) / 4].entries()) {
    const x = Math.cos(a) * 0.42;
    const z = Math.sin(a) * 0.42;
    add(new THREE.BoxGeometry(0.42, 0.05, 0.08), shell, x / 2, 0.03, z / 2, -a);
    add(new THREE.CylinderGeometry(0.04, 0.04, 0.09, 10), i < 2 ? neon : dark, x, 0.06, z);
    const disc = add(new THREE.CylinderGeometry(0.2, 0.2, 0.012, 24), new THREE.MeshBasicMaterial({ color: 0x0b0f10, transparent: true, opacity: 0.55, depthWrite: false }), x, 0.11, z);
    add(new THREE.TorusGeometry(0.2, 0.02, 6, 28).rotateX(Math.PI / 2), shell, x, 0.12, z);
    g.userData.spin.push(add(new THREE.BoxGeometry(0.38, 0.015, 0.035), shell, x, 0.13, z, i));
    disc.renderOrder = 4;
  }
  g.traverse((o) => { if (o.isMesh) { o.renderOrder = Math.max(3, o.renderOrder); } });
  return g;
}
