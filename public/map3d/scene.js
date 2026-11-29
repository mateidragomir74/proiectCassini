// three.js scene of the Varna coast: dark stylised ground, the radar footprint as a luminous sheet,
// markers, HTML labels, camera. Scene convention: X east, Z south, Y up (see geo.js).
// Task 5 fills showStory(); with steps = null the radar is fully revealed and no story visuals are drawn.
import * as THREE from "three";
import { OrbitControls } from "../vendor/OrbitControls.js";
import { project, PLANE_W, RADAR_BOUNDS } from "./geo.js";
import { targetText, aisText } from "./data.js";

export const COLORS = { matched: 0x2fbf62, dark: 0xe5484d, suspect: 0xf08a24, spoofed: 0xf08a24, fixed: 0x8a5cd6, unchecked: 0x8aa0b8 };
const AIS_CYAN = 0x3cc8e8, AIS_EDGE = 0x0b6f87, MAGENTA = 0xd946c8, ABYSS = 0x03121a;
// Plain-ground stand-in used only when ground.json cannot be loaded: the area the plan names for the bake.
const FALLBACK_BOUNDS = { west: 27.42188, south: 42.55308, east: 29.35547, north: 43.70759 };

const Y_SHEET = 0.005, Y_MARK = 0.012, Y_AIS = 0.017;
const rad = (d) => (d * Math.PI) / 180;
const mercY = (lat) => Math.log(Math.tan(Math.PI / 4 + rad(lat) / 2));

export function loadTexture(url, { linear = false } = {}) {
  return new Promise((ok, fail) => {
    new THREE.TextureLoader().load(url, (t) => {
      if (linear) { t.generateMipmaps = false; t.minFilter = THREE.LinearFilter; }
      ok(t);
    }, undefined, () => fail(new Error("texture failed: " + url)));
  });
}

const GROUND_FRAG = `
  uniform sampler2D uTex; uniform float uHasTex; uniform vec2 uSize; uniform vec4 uGeo; uniform float uFade;
  varying vec2 vUv;
  void main(){
    vec3 col = uHasTex > 0.5 ? texture2D(uTex, vUv).rgb : vec3(0.024, 0.085, 0.115);
    float lon = mix(uGeo.x, uGeo.y, vUv.x);
    float my  = mix(uGeo.z, uGeo.w, vUv.y);
    float lat = degrees(atan((exp(my) - exp(-my)) * 0.5));
    vec2 g = vec2(lon, lat) / 0.25;
    vec2 fw = max(fwidth(g), vec2(1e-5));
    vec2 d = abs(fract(g - 0.5) - 0.5) / fw;
    float line = (1.0 - clamp(min(d.x, d.y), 0.0, 1.0)) * (1.0 - smoothstep(0.12, 0.45, max(fw.x, fw.y)));
    col += vec3(0.49, 0.78, 0.91) * line * 0.075;
    vec2 e = min(vUv, 1.0 - vUv) * uSize;
    float f = smoothstep(0.0, uFade, min(e.x, e.y));
    gl_FragColor = vec4(col, f * f);
  }`;

const RADAR_FRAG = `
  uniform sampler2D uMap; uniform sampler2D uMask; uniform float uHasMap; uniform float uHasMask;
  uniform vec4 uGround; uniform vec2 uSize;
  varying vec2 vUv; varying vec2 vW;
  const vec3 deep = vec3(0.012, 0.075, 0.105);
  const vec3 sea  = vec3(0.184, 0.780, 0.624);
  const vec3 foam = vec3(0.86, 0.96, 0.95);
  void main(){
    float g = uHasMap > 0.5 ? dot(texture2D(uMap, vUv).rgb, vec3(0.333)) : 0.0;
    vec3 col = mix(deep, sea * 0.75, smoothstep(0.12, 0.8, g));
    col = mix(col, foam, smoothstep(0.72, 1.0, g)) * 0.8;
    float land = 0.0;
    if (uHasMask > 0.5) {
      vec2 gu = vec2((vW.x - uGround.x) / uGround.z, 1.0 - (vW.y - uGround.y) / uGround.w);
      land = texture2D(uMask, gu).r;
    }
    float seaA = (1.0 - smoothstep(0.35, 0.65, land)) * (uHasMap > 0.5 ? 0.93 : 0.0);
    vec2 ed = min(vUv, 1.0 - vUv) * uSize;
    float e = min(ed.x, ed.y);
    float frame = 1.0 - smoothstep(0.0, 0.0032, e);
    float soft  = 1.0 - smoothstep(0.0, 0.035, e);
    col += vec3(0.49, 0.78, 0.91) * soft * 0.10;
    vec3 outc = mix(col, vec3(0.62, 0.91, 0.82), frame);
    float a = max(seaA, max(frame * 0.85, soft * 0.07));
    gl_FragColor = vec4(outc, a);
  }`;

const GLOW_FRAG = `
  uniform vec2 uSize; uniform vec2 uHalf; varying vec2 vUv;
  void main(){
    vec2 p = abs((vUv - 0.5) * uSize) - uHalf;
    float d = length(max(p, 0.0)) + min(max(p.x, p.y), 0.0);
    float a = d > 0.0 ? 0.30 * exp(-d * 17.0) : 0.05;
    gl_FragColor = vec4(0.18, 0.78, 0.62, a);
  }`;

const VERT_UV = `varying vec2 vUv; void main(){ vUv = uv; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }`;

function flatPlane(w, d) { const g = new THREE.PlaneGeometry(w, d); g.rotateX(-Math.PI / 2); return g; }

function beam(color, h, w, strength) {
  const mat = new THREE.ShaderMaterial({
    transparent: true, depthWrite: false, side: THREE.DoubleSide, blending: THREE.AdditiveBlending,
    uniforms: { uColor: { value: new THREE.Color(color) }, uK: { value: strength } },
    vertexShader: VERT_UV,
    fragmentShader: `uniform vec3 uColor; uniform float uK; varying vec2 vUv;
      void main(){ float x = abs(vUv.x - 0.5) * 2.0; float a = pow(1.0 - vUv.y, 1.7) * (1.0 - x * x) * uK; gl_FragColor = vec4(uColor, a); }`,
  });
  const g = new THREE.Group();
  for (let i = 0; i < 2; i++) {
    const q = new THREE.PlaneGeometry(w, h); q.translate(0, h / 2, 0);
    const m = new THREE.Mesh(q, mat); m.rotation.y = (i * Math.PI) / 2; m.renderOrder = 8; g.add(m);
  }
  return g;
}

const flatMat = (color, opacity = 1) => new THREE.MeshBasicMaterial({ color, transparent: true, opacity, depthWrite: false, side: THREE.DoubleSide });
function flat(geo, color, opacity, y, order) {
  const m = new THREE.Mesh(geo, flatMat(color, opacity)); m.position.y = y; m.renderOrder = order; return m;
}
function discGeo(r, seg = 40) { const g = new THREE.CircleGeometry(r, seg); g.rotateX(-Math.PI / 2); return g; }
function ringGeo(a, b, seg = 48, start = 0) { const g = new THREE.RingGeometry(a, b, seg, 1, start); g.rotateX(-Math.PI / 2); return g; }

export function createScene(host, { ground = null, groundTexture = null, maskTexture = null, reducedMotion = false, failGl = false } = {}) {
  if (failGl) throw new Error("WebGL disabled by ?fail=gl");
  let renderer;
  try {
    renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
    if (!renderer.getContext()) throw new Error("no context");
  } catch (e) { throw new Error("WebGL unavailable: " + (e && e.message)); }
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  renderer.setClearColor(0x000000, 0);
  const canvas = renderer.domElement;
  canvas.className = "m3d-canvas";
  host.prepend(canvas);
  const overlay = document.createElement("div");
  overlay.className = "m3d-labels";
  host.append(overlay);

  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(35, 1, 0.02, 30);
  const controls = new OrbitControls(camera, canvas);
  controls.enableDamping = true; controls.dampingFactor = 0.09;
  controls.minDistance = 0.25; controls.maxDistance = 3.5;
  controls.minPolarAngle = rad(5); controls.maxPolarAngle = rad(75);
  controls.screenSpacePan = false;
  controls.rotateSpeed = 0.7;

  // ---------- ground ----------
  const gb = ground?.bounds || FALLBACK_BOUNDS;
  const gNW = project(gb.west, gb.north), gSE = project(gb.east, gb.south);
  const gW = gSE.x - gNW.x, gD = gSE.z - gNW.z, gCx = (gNW.x + gSE.x) / 2, gCz = (gNW.z + gSE.z) / 2;
  const groundMat = new THREE.ShaderMaterial({
    transparent: true, depthWrite: false,
    uniforms: {
      uTex: { value: groundTexture }, uHasTex: { value: groundTexture ? 1 : 0 }, uSize: { value: new THREE.Vector2(gW, gD) },
      uGeo: { value: new THREE.Vector4(gb.west, gb.east, mercY(gb.south), mercY(gb.north)) }, uFade: { value: 0.34 },
    },
    vertexShader: VERT_UV, fragmentShader: GROUND_FRAG,
  });
  const groundMesh = new THREE.Mesh(flatPlane(gW, gD), groundMat);
  groundMesh.position.set(gCx, 0, gCz); groundMesh.renderOrder = 0;
  scene.add(groundMesh);
  if (groundTexture) groundTexture.anisotropy = renderer.capabilities.getMaxAnisotropy();

  // glow on the ground around the footprint, then the radar sheet itself
  const rW = PLANE_W, rD = 1;
  const glow = new THREE.Mesh(flatPlane(rW + 0.7, rD + 0.7), new THREE.ShaderMaterial({
    transparent: true, depthWrite: false, vertexShader: VERT_UV, fragmentShader: GLOW_FRAG,
    uniforms: { uSize: { value: new THREE.Vector2(rW + 0.7, rD + 0.7) }, uHalf: { value: new THREE.Vector2(rW / 2, rD / 2) } },
  }));
  glow.position.y = 0.002; glow.renderOrder = 1;
  scene.add(glow);

  const radarMat = new THREE.ShaderMaterial({
    transparent: true, depthWrite: false,
    uniforms: {
      uMap: { value: null }, uHasMap: { value: 0 }, uMask: { value: maskTexture }, uHasMask: { value: maskTexture ? 1 : 0 },
      uGround: { value: new THREE.Vector4(gNW.x, gNW.z, gW, gD) }, uSize: { value: new THREE.Vector2(rW, rD) },
    },
    vertexShader: `varying vec2 vUv; varying vec2 vW; void main(){ vUv = uv; vec4 w = modelMatrix * vec4(position, 1.0); vW = w.xz; gl_Position = projectionMatrix * viewMatrix * w; }`,
    fragmentShader: RADAR_FRAG,
  });
  const radar = new THREE.Mesh(flatPlane(rW, rD), radarMat);
  radar.position.y = Y_SHEET; radar.renderOrder = 2;
  scene.add(radar);

  // ---------- markers, rebuilt by setPass ----------
  const marks = new THREE.Group();
  scene.add(marks);
  let items = [];                 // pickable things: { kind, item, id, pos, text[], label?, group }
  const breathers = [];
  let counts = { targets: 0, ais: 0, platforms: 0 };
  let radarRef = null;

  // ---------- labels ----------
  const labels = [];              // { el, pos: Vector3, dx, dy, always }
  function addLabel(text, pos, cls, dx = 0, dy = -10, anchor = "-50%, -100%") {
    const el = document.createElement("div");
    el.className = "m3d-lbl " + cls; el.textContent = text;
    overlay.append(el);
    const l = { el, pos, dx, dy, anchor };
    labels.push(l); return l;
  }
  const hot = document.createElement("div");
  hot.className = "m3d-lbl hot"; hot.hidden = true; overlay.append(hot);
  const card = document.createElement("div");
  card.className = "m3d-card"; card.hidden = true; overlay.append(card);
  let hover = null, selected = null;

  const clearAll = () => {
    for (const o of [...marks.children]) {
      marks.remove(o);
      o.traverse((c) => { c.geometry?.dispose(); c.material?.dispose?.(); });
    }
    labels.splice(0).forEach((l) => l.el.remove());
    items = []; breathers.length = 0; hover = selected = null; hot.hidden = true; card.hidden = true;
  };

  function addPlaces() {
    for (const p of ground?.places || []) {
      const q = project(p.lon, p.lat);
      addLabel(p.name, new THREE.Vector3(q.x, 0, q.z), "place " + (p.kind || ""), 0, 0, "-50%, -50%");
    }
  }

  function targetMarker(t) {
    const q = project(t.lon, t.lat);
    const col = COLORS[t.class] ?? COLORS.unchecked;
    const sus = t.class === "suspect" || t.class === "spoofed";
    const fixed = t.class === "fixed";
    const r = (0.0135 + 0.009 *Math.min(t.length_m || 100, 250) / 250) * (sus ? 1.45 : 1);
    const g = new THREE.Group();
    g.position.set(q.x, Y_MARK, q.z);
    const body = new THREE.Group(); g.add(body);
    body.add(flat(discGeo(r * 1.2, fixed ? 4 : 40), ABYSS, 0.6, 0, 4));
    body.add(flat(fixed ? ringGeo(r * 0.7, r * 1.05, 4, Math.PI / 4) : ringGeo(r * 0.7, r, 48), col, 0.98, 0.0008, 5));
    if (sus) {
      body.add(flat(discGeo(r * 2.7), col, 0.16, -0.0008, 3));
      body.add(flat(ringGeo(r * 1.55, r * 1.7, 56), col, 0.85, 0.0004, 5));
    }
    const h = sus ? 0.34 : fixed ? 0.09 : 0.05;
    const b = beam(col, h, sus ? 0.011 : 0.006, sus ? 1.5 : fixed ? 0.8 : 0.55);
    g.add(b);
    marks.add(g);
    breathers.push({ obj: body, phase: Math.random() * 6.28, amp: sus ? 0.05 : 0.035 });
    const it = { kind: "target", item: t, id: t.id, pos: new THREE.Vector3(q.x, Y_MARK, q.z), text: targetText(t), group: g, r };
    if (sus) it.label = addLabel(t.id, new THREE.Vector3(q.x, Y_MARK + h + 0.012, q.z), "id", 0, -2);
    items.push(it);
  }

  function aisMarker(a) {
    const q = project(a.lon, a.lat);
    const g = new THREE.Group();
    g.position.set(q.x, Y_AIS, q.z);
    if (a.status === "no_return") {
      const sq = (s) => { const m = new THREE.PlaneGeometry(s, s); m.rotateX(-Math.PI / 2); return m; };
      g.add(flat(sq(0.0165), 0xffffff, 1, 0, 6));
      g.add(flat(sq(0.0108), MAGENTA, 1, 0.0006, 7));
    } else {
      g.add(flat(discGeo(0.0063, 24), AIS_EDGE, 0.95, 0, 6));
      g.add(flat(discGeo(0.0042, 24), AIS_CYAN, 1, 0.0006, 7));
    }
    marks.add(g);
    items.push({ kind: "ais", item: a, id: String(a.mmsi), name: a.name || String(a.mmsi), pos: new THREE.Vector3(q.x, Y_AIS, q.z), text: aisText(a), group: g });
  }

  function platformMarker(f) {
    const [lon, lat] = f.geometry.coordinates;
    const q = project(lon, lat);
    const name = f.properties?.name || f.properties?.NAME || "Infrastructure";
    const g = new THREE.Group();
    g.position.set(q.x, Y_AIS + 0.002, q.z);
    const d = (r) => { const m = new THREE.CircleGeometry(r, 4); m.rotateX(-Math.PI / 2); m.rotateY(Math.PI / 4); return m; };
    g.add(flat(d(0.0105), COLORS.fixed, 1, 0, 6));
    g.add(flat(d(0.0062), 0xd9c8f5, 1, 0.0006, 7));
    marks.add(g);
    const lbl = addLabel(name, new THREE.Vector3(q.x, Y_AIS, q.z), "platform", 14, 4, "0%, -50%");
    items.push({ kind: "platform", item: f, id: name, pos: new THREE.Vector3(q.x, Y_AIS, q.z), text: [name, String(f.properties?.source || "")].filter(Boolean), group: g, label: lbl });
  }

  // ---------- camera ----------
  const FOV_T = Math.tan(rad(35) / 2);
  const BAND_PX = 96;              // free band at the bottom for the story bar (Task 5)
  let W = 1, H = 1, baseDist = 2.2;
  const polar0 = rad(48);
  const poseOf = (target, dist, polar = polar0) => ({
    target: target.clone(), pos: new THREE.Vector3(target.x, target.y + dist * Math.cos(polar), target.z + dist * Math.sin(polar)),
  });
  function setPose(p) { controls.target.copy(p.target); camera.position.copy(p.pos); controls.update(); dirty = true; }
  let flight = null, dirty = true;
  const userCbs = [], pickCbs = [], frameCbs = [];

  function fitDist(extentX, extentZ) {
    const aspect = W / H, usable = Math.max(H - BAND_PX, 1) / H;
    return Math.min(3.4, Math.max(0.3, Math.max(extentX / (2 * FOV_T * aspect), extentZ * 0.7 / (2 * FOV_T * usable)) * 1.12));
  }
  function resize() {
    W = Math.max(host.clientWidth, 1); H = Math.max(host.clientHeight, 1);
    renderer.setSize(W, H, false);
    camera.aspect = W / H;
    camera.setViewOffset(W, H, 0, BAND_PX / 2, W, H);        // lifts the picture so the bottom band stays free
    camera.updateProjectionMatrix();
    baseDist = Math.max(2.2, fitDist(PLANE_W * 1.1, 1.0));
    dirty = true;
  }

  function flyTo(spec) {
    let pose;
    if (!spec || spec === "overview") pose = poseOf(new THREE.Vector3(0, 0, 0), baseDist);
    else {
      const pts = (spec.points || []).map(([lo, la]) => project(lo, la));
      if (!pts.length) return flyTo("overview");
      const xs = pts.map((p) => p.x), zs = pts.map((p) => p.z);
      const c = new THREE.Vector3((Math.min(...xs) + Math.max(...xs)) / 2, 0, (Math.min(...zs) + Math.max(...zs)) / 2);
      const ex = Math.max(...xs) - Math.min(...xs), ez = Math.max(...zs) - Math.min(...zs);
      pose = poseOf(c, Math.min(3.4, Math.max(0.3, fitDist(Math.max(ex, 0.31) * 1.1, Math.max(ez, 0.31)))));
    }
    if (reducedMotion || (spec && spec.ms === 0)) { flight = null; setPose(pose); return; }
    flight = { t0: performance.now(), ms: (spec && spec.ms) || 1200, fromP: camera.position.clone(), fromT: controls.target.clone(), to: pose };
  }
  function stepFlight(now) {
    if (!flight) return;
    const k = Math.min(1, (now - flight.t0) / flight.ms), e = k < 0.5 ? 4 * k * k * k : 1 - Math.pow(-2 * k + 2, 3) / 2;
    camera.position.lerpVectors(flight.fromP, flight.to.pos, e);
    controls.target.lerpVectors(flight.fromT, flight.to.target, e);
    controls.update(); dirty = true;
    if (k >= 1) flight = null;
  }
  controls.addEventListener("start", () => { flight = null; userCbs.forEach((f) => f()); });
  controls.addEventListener("change", () => { dirty = true; });

  const tmp = new THREE.Vector3();
  function clampPan() {
    const t = controls.target;
    const nx = THREE.MathUtils.clamp(t.x, gNW.x + 0.25, gSE.x - 0.25), nz = THREE.MathUtils.clamp(t.z, gNW.z + 0.25, gSE.z - 0.25);
    if (nx !== t.x || nz !== t.z) { tmp.set(nx - t.x, 0, nz - t.z); t.add(tmp); camera.position.add(tmp); }
  }

  // ---------- picking by screen distance (forgiving at a tilt) ----------
  const v = new THREE.Vector3();
  function screenOf(pos) {
    v.copy(pos).project(camera);
    return { x: (v.x * 0.5 + 0.5) * W, y: (-v.y * 0.5 + 0.5) * H, behind: v.z > 1 };
  }
  function pickAt(cx, cy) {
    let best = null, bd = 16 * 16;
    for (const it of items) {
      const s = screenOf(it.pos); if (s.behind) continue;
      const d = (s.x - cx) ** 2 + (s.y - cy) ** 2;
      const slack = it.kind === "target" ? Math.max(0, 0) : 0;
      if (d - slack < bd) { bd = d; best = it; }
    }
    return best;
  }
  const local = (e) => { const b = canvas.getBoundingClientRect(); return { x: e.clientX - b.left, y: e.clientY - b.top }; };
  let down = null;
  canvas.addEventListener("pointerdown", (e) => { down = { x: e.clientX, y: e.clientY }; });
  canvas.addEventListener("pointermove", (e) => {
    if (e.buttons) { hover = null; hot.hidden = true; return; }
    const p = local(e), it = pickAt(p.x, p.y);
    if (it !== hover) { hover = it; canvas.style.cursor = it ? "pointer" : ""; dirty = true; }
  });
  canvas.addEventListener("pointerleave", () => { if (hover) { hover = null; dirty = true; } });
  canvas.addEventListener("pointerup", (e) => {
    if (!down || Math.hypot(e.clientX - down.x, e.clientY - down.y) > 5) { down = null; return; }
    down = null;
    const p = local(e), it = pickAt(p.x, p.y);
    select(it);
  });
  function select(it) {
    selected = it;
    if (it) {
      card.replaceChildren();
      it.text.forEach((line, i) => { const d = document.createElement("div"); d.className = i ? "ln" : "hd"; d.textContent = line; card.append(d); });
      card.hidden = false;
    } else card.hidden = true;
    pickCbs.forEach((f) => (it ? f(it.kind, it.item) : f(null, null)));
    dirty = true;
  }
  const onKey = (e) => { if (e.key === "Escape" && selected) select(null); };
  window.addEventListener("keydown", onKey);

  // ---------- drawing ----------
  let t = 0;
  function placeLabels() {
    const put = (el, pos, dx, dy, anchor) => {
      const s = screenOf(pos);
      const out = s.behind || s.x < -40 || s.y < -20 || s.x > W + 40 || s.y > H + 20;
      el.style.visibility = out ? "hidden" : "visible";
      if (!out) el.style.transform = `translate3d(${s.x + dx}px, ${s.y + dy}px, 0) translate(${anchor.split(", ").join(", ")}) rotate(0.02deg)`;   // sub-pixel, no whole-pixel snapping
    };
    for (const l of labels) put(l.el, l.pos, l.dx, l.dy, l.anchor);
    const shown = hover && hover !== selected ? hover : null;
    hot.hidden = !shown;
    if (shown) { hot.textContent = shown.kind === "ais" ? shown.name : shown.id; put(hot, shown.pos, 0, -14, "-50%, -100%"); }
    if (selected && !card.hidden) {
      const s = screenOf(selected.pos);
      const cw = card.offsetWidth || 220, ch = card.offsetHeight || 80;
      const x = Math.min(Math.max(s.x + 18, 8), W - cw - 8), y = Math.min(Math.max(s.y - ch - 14, 8), H - ch - BAND_PX);
      card.style.transform = `translate3d(${x}px, ${y}px, 0) rotate(0.02deg)`;
    }
  }
  function render() {
    if (!reducedMotion) for (const b of breathers) b.obj.scale.setScalar(1 + b.amp * Math.sin(t * 1.1 + b.phase));
    renderer.render(scene, camera);
    placeLabels();
    dirty = false;
  }

  let raf = 0, last = performance.now(), disposed = false;
  function frame(now) {
    if (disposed) return;
    raf = requestAnimationFrame(frame);
    if (document.hidden) { last = now; return; }
    const dt = Math.min(Math.max(now - last, 0), 250); last = now; t += dt / 1000;
    stepFlight(performance.now());
    if (controls.update()) dirty = true;
    clampPan();
    frameCbs.forEach((f) => f(dt));
    if (!reducedMotion) dirty = true;
    if (dirty) render();
  }

  const ro = new ResizeObserver(() => { resize(); if (!flight) { /* keep user pose */ } render(); });
  ro.observe(host);
  resize();
  setPose(poseOf(new THREE.Vector3(0, 0, 0), baseDist));
  raf = requestAnimationFrame(frame);

  const api = {
    setPass(pass, layers, infra, radarTexture) {
      clearAll();
      radarRef = radarTexture || null;
      radarMat.uniforms.uMap.value = radarRef; radarMat.uniforms.uHasMap.value = radarRef ? 1 : 0;
      if (radarRef) radarRef.anisotropy = renderer.capabilities.getMaxAnisotropy();
      addPlaces();
      for (const f of infra?.features || []) if (f.geometry?.type === "Point") platformMarker(f);
      for (const a of layers?.ais || []) aisMarker(a);
      for (const tg of layers?.targets || []) targetMarker(tg);
      counts = { targets: items.filter((i) => i.kind === "target").length, ais: items.filter((i) => i.kind === "ais").length, platforms: items.filter((i) => i.kind === "platform").length };
      dirty = true; render();
    },
    showStory(steps /* , index, t */) { if (steps) return; radarMat.uniforms.uHasMap.value = radarRef ? 1 : 0; dirty = true; },
    flyTo, resetView() { flyTo("overview"); },
    onPick(cb) { pickCbs.push(cb); }, onUserCamera(cb) { userCbs.push(cb); }, onFrame(cb) { frameCbs.push(cb); },
    render, get counts() { return counts; },
    markerScreen(id) { const it = items.find((i) => i.id === id); if (!it) return null; const s = screenOf(it.pos); return { x: s.x, y: s.y }; },
    labelScreen(text) { const l = labels.find((x) => x.el.textContent === text); if (!l) return null; const s = screenOf(l.pos); return { x: s.x + l.dx, y: s.y + l.dy, transform: l.el.style.transform }; },
    select(id) { select(items.find((i) => i.id === id) || null); render(); },
    camera, controls,
    dispose() {
      disposed = true; cancelAnimationFrame(raf); ro.disconnect(); window.removeEventListener("keydown", onKey);
      controls.dispose(); clearAll();
      for (const o of [groundMesh, glow, radar]) { o.geometry.dispose(); o.material.dispose(); }
      renderer.dispose(); canvas.remove(); overlay.remove();
    },
  };
  void RADAR_BOUNDS;
  return api;
}
