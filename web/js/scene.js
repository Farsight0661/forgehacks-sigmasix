// The 3D map: real terrain, orange elevation contours, the likelihood layer,
// flight paths and drones. One canvas draws one or two views of the same ground.

import * as THREE from '../vendor/three.module.min.js';
import { OrbitControls } from '../vendor/OrbitControls.js';
import { coverTimes, droneAt, FLIGHT } from './model.js';

THREE.ColorManagement.enabled = false; // colours below are plain screen colours

const LIFT = 1.25; // heights are drawn 1.25 times taller so valleys read
const NEVER = 9999;

const terrainVertex = `
  varying vec2 vUv; varying float vH; varying vec3 vN; varying vec3 vP;
  void main(){ vUv = uv; vH = position.y / ${LIFT.toFixed(2)}; vN = normal; vP = position;
    gl_Position = projectionMatrix * modelViewMatrix * vec4(position,1.); }`;

const terrainFragment = `
  precision highp float;
  varying vec2 vUv; varying float vH; varying vec3 vN; varying vec3 vP;
  uniform sampler2D heatA, heatB, seen, marks;
  uniform float mixAB, time, heatOn, contourOn, trailOn, sweep, fade, sharp;
  uniform vec2 centre; uniform vec4 box;
  uniform vec3 eye;
  const vec3 NEON = vec3(1., .373, .122);
  vec3 ramp(float h){
    vec3 a = vec3(.055,.27,.31), b = vec3(.07,.60,.62), c = vec3(.50,.93,.86), d = vec3(.95,1.,.98);
    return h < .4 ? mix(a,b,h/.4) : h < .75 ? mix(b,c,(h-.4)/.35) : mix(c,d,(h-.75)/.25);
  }
  // Widths are in page pixels, so lines look the same at any sharpness.
  float line(float v, float w){ float f = fwidth(v) * sharp, soft = .5 / sharp; float d = abs(fract(v - .5) - .5) / max(f, 1e-5);
    return (1. - smoothstep(w - soft, w + soft, d)) * (1. - smoothstep(.22, .6, f)); }
  void main(){
    vec3 n = normalize(vN);
    float light = clamp(dot(n, normalize(vec3(-.55,.62,-.5))), 0., 1.);
    float high = smoothstep(2450., 3900., vH);
    vec3 col = mix(vec3(.030,.043,.047), vec3(.155,.185,.190), light * (.55 + .45 * high));

    float s = texture2D(seen, vUv).r;
    float flown = smoothstep(.35, .65, s < time ? 1. : 0.);
    float h = mix(texture2D(heatA, vUv).r, texture2D(heatB, vUv).r, mixAB);
    float dc = distance(vP.xz, centre);
    h *= smoothstep(0., 500., sweep - dc) * heatOn;
    float live = h * (1. - flown * .93);
    float a = smoothstep(.035, .22, live) * .84;
    vec3 heat = ramp(clamp(live, 0., 1.)) * (.80 + .42 * light);
    col = mix(col, heat, a);
    col = mix(col, col + vec3(.052,.056,.058), flown);

    // Same detail level at any sharpness, or trail dots thin out on dense screens.
    vec4 m = texture2D(marks, vUv, log2(sharp));
    vec3 lake = vec3(.018,.055,.105);
    col = mix(col, lake, smoothstep(.35,.65,m.r));
    col = mix(col, vec3(.13,.27,.42), m.b * .55 * (1. - a) * (1. - m.r));

    float minor = line(vH / 40., .62), major = line(vH / 200., 1.05);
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
  uniform vec2 size; uniform float width, leg;
  varying float vT, vD, vS, vW;
  void main(){
    vec4 a = projectionMatrix * modelViewMatrix * vec4(position,1.);
    vec4 b = projectionMatrix * modelViewMatrix * vec4(other,1.);
    vec2 pa = a.xy / a.w * size, pb = b.xy / max(b.w,.001) * size;
    // Flights on earlier batteries shrink to a thin grey thread.
    float w = t < leg - .001 ? width * .4 : width;
    vec2 dir = normalize((pb - pa) * end + 1e-6);
    vec2 off = vec2(-dir.y, dir.x) * side * w - dir * end * w * .5;
    a.xy += off / size * a.w; a.z -= .00012 * a.w;
    vT = t; vD = d; vS = side; vW = w; gl_Position = a; }`;

const pathFragment = `
  precision highp float;
  varying float vT, vD, vS, vW; uniform float time, leg, next, spacing; uniform vec3 color;
  void main(){
    float old = step(vT, leg - .001);
    float across = abs(vS) * vW;
    float core = max(old, 1. - smoothstep(vW * .5 - .6, vW * .5 + .6, across));
    float ahead = step(time, vT);
    float gap = step(.5, fract(vD / spacing));
    float a = ahead > .5 ? .85 * gap * (1. - smoothstep(next * .4, next, vT - time)) : 1.;
    vec3 c = mix(vec3(.02,.035,.04), mix(color, vec3(.37,.43,.44), old), core);
    a *= mix(.85, 1., core);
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

export class Scene {
  constructor(canvas, terrain) {
    this.canvas = canvas;
    this.terrain = terrain;
    this.renderer = new THREE.WebGLRenderer({ canvas, antialias: true, powerPreference: 'high-performance' });
    this.sharpness = Math.min(devicePixelRatio, 2);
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
    this.buildTerrain();
    this.resize();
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
    this.never = float(1, 1, NEVER);
    const blank = float(1, 1, 0);
    this.uniforms = {
      heatA: { value: blank }, heatB: { value: blank }, seen: { value: this.never }, marks: { value: this.drawMarks() },
      mixAB: { value: 1 }, time: { value: 0 }, heatOn: { value: 1 }, contourOn: { value: 1 }, trailOn: { value: 1 },
      sweep: { value: 20000 }, fade: { value: 1 }, sharp: { value: 1 }, centre: { value: new THREE.Vector2() },
      box: { value: new THREE.Vector4() }, eye: { value: new THREE.Vector3() },
    };
    const mat = new THREE.ShaderMaterial({ vertexShader: terrainVertex, fragmentShader: terrainFragment, uniforms: this.uniforms });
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
    tex.anisotropy = 8;
    tex.wrapS = tex.wrapT = THREE.ClampToEdgeWrapping;
    return tex;
  }

  /** Swap in a new heat map; the old one melts into it. */
  setHeat(heat, centre, { sweep = false, instant = false } = {}) {
    const u = this.uniforms;
    const top = Float32Array.from(heat.p).sort()[Math.floor(heat.p.length * 0.9985)] || 1e-6;
    const tex = this.makeTexture(heat.rows, heat.cols, 0);
    for (let i = 0; i < heat.p.length; i++) tex.image.data[i] = THREE.DataUtils.toHalfFloat(Math.min(1, heat.p[i] / top) ** 0.55);
    tex.needsUpdate = true;
    const old = u.heatA.value;
    u.heatA.value = u.heatB.value;
    u.heatB.value = tex;
    if (old !== u.heatA.value) old.dispose();
    u.mixAB.value = instant ? 1 : 0;
    u.centre.value.set(...centre);
    if (sweep) u.sweep.value = 0;
  }

  setBox(box) {
    this.uniforms.box.value.set(...(box ? [box.x0, box.y0, box.x1, box.y1] : [0, 0, 0, 0]));
  }

  height(x, y) { return this.terrain.elevation(x, y) * LIFT; }

  /** Load a plan into a view: its searched-cells picture, its lines and its drones. */
  setPlan(index, plan, { color = 0xffffff, alt = FLIGHT.agl } = {}) {
    const view = (this.views[index] ??= { rect: [0, 0, 1, 1], time: 0 });
    if (view.group) {
      this.scene.remove(view.group);
      view.group.traverse((o) => o.geometry?.dispose());
      view.seen?.dispose();
    }
    Object.assign(view, { plan, alt, group: null, seen: null, drones: [], arrows: [] });
    if (!plan) return;
    // A finer grid than the maths uses, so the searched strip has smooth edges.
    const step = 24;
    const fine = { step, rows: Math.round(this.terrain.height / step), cols: Math.round(this.terrain.width / step) };
    const seen = coverTimes(fine, plan.routes);
    view.seen = this.makeTexture(fine.rows, fine.cols, NEVER);
    for (let i = 0; i < seen.length; i++) view.seen.image.data[i] = THREE.DataUtils.toHalfFloat(seen[i]);
    view.seen.minFilter = view.seen.magFilter = THREE.NearestFilter;
    view.seen.needsUpdate = true;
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
    const lift = metres * LIFT;
    const position = [], other = [], corner = [], t = [], n = [];
    let count = 0;
    let since = 120;
    for (let i = 1; i < q.length; i++) {
      const a = q[i - 1];
      const b = q[i];
      const len = Math.hypot(b.x - a.x, b.y - a.y);
      for (let s = 240 - since; s < len; s += 240) {
        const at = (m) => { const u = Math.min(1, m / len); const x = a.x + (b.x - a.x) * u; const y = a.y + (b.y - a.y) * u; return [x, this.height(x, y) + lift, y]; };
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
    const alt = metres * LIFT;
    for (let i = 0; i < q.length; i++) {
      const a = q[Math.max(0, i - 1)];
      const b = q[i];
      const len = Math.hypot(b.x - a.x, b.y - a.y);
      const n = i ? Math.max(1, Math.ceil(len / 60)) : 1;
      for (let j = i ? 1 : n; j <= n; j++) {
        const u = j / n;
        const x = a.x + (b.x - a.x) * u;
        const y = a.y + (b.y - a.y) * u;
        pts.push({ x, y, z: this.height(x, y) + alt, t: a.t + (b.t - a.t) * u, d: run + len * u });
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
      uniforms: { size: { value: new THREE.Vector2(1, 1) }, width: { value: 4 }, time: { value: 0 }, leg: { value: 0 }, next: { value: 8 }, spacing: { value: 80 }, color: { value: new THREE.Color(color) } },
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
      if (p.y < 5200 && p.x > 0 && p.z > 0 && p.x < this.terrain.width && p.z < this.terrain.height && p.y < this.height(p.x, p.z)) {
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
      u.seen.value = v.seen ?? this.never;
      u.time.value = v.time;
      for (const o of this.views) if (o.group) o.group.visible = o === v;
      if (v.group) {
        const reach = this.camera.position.distanceTo(this.controls.target);
        v.paths.forEach((p, k) => {
          p.visible = v.arrows[k].visible = L.paths && (v.only == null || v.only === k);
          const back = v.plan.routes[k].swaps.reduce((m, s) => (s.to <= v.time ? s.to : m), 0);
          p.material.uniforms.leg.value = back;
          v.arrows[k].material.uniforms.every.value = Math.max(1, Math.round((reach / (v.sparse ? 1100 : 2600)) * (900 / r.h)));
          p.material.uniforms.size.value.set(r.w / 2, r.h / 2);
          p.material.uniforms.width.value = r.w < 500 ? 2.6 : 3.6;
          p.material.uniforms.time.value = v.time;
          p.material.uniforms.next.value = v.next ?? 8;
          p.material.uniforms.spacing.value = Math.max(40, reach / 55);
        });
        v.plan.routes.forEach((route, i) => {
          const at = droneAt(route, v.time, battery);
          const d = v.drones[i];
          d.position.set(at.x, this.height(at.x, at.y) + v.alt * LIFT, at.y);
          d.visible = v.only == null || v.only === i;
          const dist = this.camera.position.distanceTo(d.position);
          d.scale.setScalar((dist * 0.62 * (v.droneSize ?? 46)) / r.h);
          if (at.state === 'flying') d.rotation.y = -at.heading;
          d.userData.spin.forEach((b, k) => { b.rotation.y += k % 2 ? 0.9 : -0.9; });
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
