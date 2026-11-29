// three.js scene of the Varna coast: dark stylised ground, the radar footprint as a luminous sheet,
// markers, HTML labels, camera. Scene convention: X east, Z south, Y up (see geo.js).
// showStory(steps, index, t) is a pure function of its arguments; steps = null shows the radar fully revealed, no story visuals.
import * as THREE from "three";
import { OrbitControls } from "../vendor/OrbitControls.js";
import { project, PLANE_W, unitsPerKm, haversineKm } from "./geo.js?v=20261129e";
import { targetText, aisText } from "./data.js?v=20261129e";

export const COLORS = { matched: 0x2fbf62, dark: 0xe5484d, suspect: 0xf08a24, spoofed: 0xf08a24, fixed: 0x8a5cd6, unchecked: 0x8aa0b8 };
const ORANGE = 0xf08a24, ZONE = 0x7b3fc4, ZONE_EDGE = 0xa57be0;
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
  uniform vec4 uGround; uniform vec2 uSize; uniform float uReveal; uniform float uAsc; uniform float uDim;
  varying vec2 vUv; varying vec2 vW;
  const vec3 deep = vec3(0.012, 0.075, 0.105);
  const vec3 sea  = vec3(0.184, 0.780, 0.624);
  const vec3 foam = vec3(0.86, 0.96, 0.95);
  void main(){
    float g = uHasMap > 0.5 ? dot(texture2D(uMap, vUv).rgb, vec3(0.333)) : 0.0;
    vec3 col = mix(deep, sea * 0.75, smoothstep(0.12, 0.8, g));
    col = mix(col, foam, smoothstep(0.72, 1.0, g)) * 0.92;
    float land = 0.0;
    if (uHasMask > 0.5) {
      vec2 gu = vec2((vW.x - uGround.x) / uGround.z, 1.0 - (vW.y - uGround.y) / uGround.w);
      land = texture2D(uMask, gu).r;
    }
    // sweep: s runs 0..1 from the edge the satellite entered; the bright edge sits at uReveal
    float sw = uAsc > 0.5 ? vUv.y : 1.0 - vUv.y;
    float dd = uReveal * 1.02 - sw;
    float rev = smoothstep(0.0, 0.004, dd);
    float on = smoothstep(0.0, 0.02, uReveal) * (1.0 - smoothstep(0.96, 1.0, uReveal));
    float line = (1.0 - smoothstep(0.0, 0.0022, abs(dd))) * on;
    float trail = exp(-max(dd, 0.0) * 30.0) * rev * on;
    col += vec3(0.10, 0.34, 0.30) * trail;
    float seaA = (1.0 - smoothstep(0.35, 0.65, land)) * (uHasMap > 0.5 ? 0.93 : 0.0) * rev;
    vec2 ed = min(vUv, 1.0 - vUv) * uSize;
    float e = min(ed.x, ed.y);
    float frame = 1.0 - smoothstep(0.0, 0.0032, e);
    float soft  = 1.0 - smoothstep(0.0, 0.035, e);
    col += vec3(0.49, 0.78, 0.91) * soft * 0.10;
    vec3 outc = mix(col, vec3(0.62, 0.91, 0.82), frame);
    outc = mix(outc, vec3(0.86, 1.0, 0.95), line);
    float a = max(max(seaA, max(frame * 0.85, soft * 0.07)), line * 0.95);
    gl_FragColor = vec4(outc, a * uDim);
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

function ribbon(curve, width) {
  const n = curve.length, pos = [], uv = [], idx = [], cum = [0];
  for (let i = 1; i < n; i++) cum.push(cum[i - 1] + curve[i].distanceTo(curve[i - 1]));
  for (let i = 0; i < n; i++) {
    const a = curve[Math.max(0, i - 1)], b = curve[Math.min(n - 1, i + 1)];
    const dx = b.x - a.x, dz = b.z - a.z, l = Math.hypot(dx, dz) || 1, nx = -dz / l * width / 2, nz = dx / l * width / 2;
    pos.push(curve[i].x + nx, curve[i].y, curve[i].z + nz, curve[i].x - nx, curve[i].y, curve[i].z - nz);
    uv.push(cum[i] / cum[n - 1], 0, cum[i] / cum[n - 1], 1);
    if (i < n - 1) { const k = i * 2; idx.push(k, k + 1, k + 2, k + 1, k + 3, k + 2); }
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3)); g.setAttribute("uv", new THREE.Float32BufferAttribute(uv, 2)); g.setIndex(idx);
  return { geo: g, len: cum[n - 1] };
}


// Flat ribbon along a polyline with a dash pattern (dash = length of one period in scene units, duty = filled share).
// uGrow (0..1) draws it from its start; head adds the bright growing tip.
function lineMesh(pts, { width = 0.003, color = 0xffffff, dash = 0, duty = 0.6, alpha = 1, head = false, order = 9, grow = 1 } = {}) {
  const rb = ribbon(pts, width);
  const mat = new THREE.ShaderMaterial({
    transparent: true, depthWrite: false, side: THREE.DoubleSide,
    uniforms: { uGrow: { value: grow }, uLen: { value: rb.len }, uColor: { value: new THREE.Color(color) }, uDash: { value: dash }, uDuty: { value: duty }, uAlpha: { value: alpha }, uHead: { value: head ? 1 : 0 } },
    vertexShader: VERT_UV,
    fragmentShader: `uniform float uGrow; uniform float uLen; uniform vec3 uColor; uniform float uDash; uniform float uDuty; uniform float uAlpha; uniform float uHead; varying vec2 vUv;
      void main(){
        float u = vUv.x; if (u > uGrow) discard;
        float d = uDash > 0.0 ? step(fract(u * uLen / uDash), uDuty) : 1.0;
        float edge = 1.0 - pow(abs(vUv.y - 0.5) * 2.0, 3.0);
        float h = uHead * exp(-(uGrow - u) * uLen * 55.0);
        gl_FragColor = vec4(mix(uColor, vec3(1.0, 0.93, 0.8), h * 0.7), (d * 0.95 + h * 0.35) * edge * uAlpha);
      }`,
  });
  const m = new THREE.Mesh(rb.geo, mat); m.renderOrder = order; m.frustumCulled = false; m.userData.len = rb.len;
  return m;
}
const flatLine = (a, b, y = 0.02) => [new THREE.Vector3(a.x, y, a.z), new THREE.Vector3(b.x, y, b.z)];
function arcCurve(a, b, n = 72, h0 = 0.075) {
  const c = [];
  for (let i = 0; i <= n; i++) { const u = i / n; c.push(new THREE.Vector3(a.x + (b.x - a.x) * u, 0.024 + h0 * 4 * u * (1 - u), a.z + (b.z - a.z) * u)); }
  return c;
}
const squareGeo = (s) => { const m = new THREE.PlaneGeometry(s, s); m.rotateX(-Math.PI / 2); return m; };
const ll = ([lon, lat]) => project(lon, lat);
const hhmm = (iso) => { const d = new Date(iso); return isNaN(d) ? "" : d.toISOString().slice(11, 16); };

export function createScene(host, { ground = null, groundTexture = null, maskTexture = null, reducedMotion = false, failGl = false, onError = null } = {}) {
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
      uReveal: { value: 1 }, uAsc: { value: 1 }, uDim: { value: 1 },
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
  // one group per layer switch; each keeps its own children across setPass
  const layerG = {};
  for (const k of ["targets", "ais", "infra", "zones", "links"]) { layerG[k] = new THREE.Group(); marks.add(layerG[k]); }
  const layerOn = { radar: true, targets: true, ais: true, links: true, infra: true, zones: true };
  let storyActive = false, cases = [], pinLabel = null;
  const hiLabels = [];
  const hiG = new THREE.Group(), pinG = new THREE.Group();
  scene.add(hiG, pinG);
  const storyG = new THREE.Group();
  scene.add(storyG);
  let items = [];                 // pickable things: { kind, item, id, pos, text[], label?, group, vy, setLit? }
  const breathers = [];
  let counts = { targets: 0, ais: 0, platforms: 0 };
  let radarRef = null;

  // ---------- labels ----------
  const labels = [];              // { el, pos: Vector3, dx, dy, ax, ay, a, w, h, place }
  function addLabel(text, pos, cls, dx = 0, dy = -10, ax = -0.5, ay = -1, into = labels) {
    const el = document.createElement("div");
    el.className = "m3d-lbl " + cls; if (text != null) el.textContent = text;
    overlay.append(el);
    const l = { el, pos, dx, dy, ax, ay, a: 1, w: 0, h: 0, place: cls.startsWith("place") };
    into.push(l); if (into !== labels) labels.push(l);
    return l;
  }
  const hot = document.createElement("div");
  hot.className = "m3d-lbl hot"; hot.hidden = true; overlay.append(hot);
  const card = document.createElement("div");
  card.className = "m3d-card"; card.hidden = true; overlay.append(card);
  let hover = null, selected = null;

  const disposeTree = (o) => o.traverse((c) => { c.geometry?.dispose(); c.material?.dispose?.(); });
  let sb = null;                  // story objects, built lazily by showStory for one steps array
  const storyLabels = [];
  function disposeStory() {
    for (const o of [...storyG.children]) { storyG.remove(o); disposeTree(o); }
    for (const l of storyLabels.splice(0)) { l.el.remove(); const i = labels.indexOf(l); if (i >= 0) labels.splice(i, 1); }
    sb = null;
  }
  const clearAll = () => {
    for (const g of [...Object.values(layerG), hiG, pinG]) for (const o of [...g.children]) { g.remove(o); disposeTree(o); }
    disposeStory();
    labels.splice(0).forEach((l) => l.el.remove()); hiLabels.length = 0; pinLabel = null;
    items = []; breathers.length = 0; cases = []; hover = selected = null; hot.hidden = true; card.hidden = true;
  };

  function addPlaces() {
    for (const p of ground?.places || []) {
      const q = project(p.lon, p.lat);
      addLabel(p.name, new THREE.Vector3(q.x, 0, q.z), "place " + (p.kind || ""), 0, 0, -0.5, -0.5);
    }
  }

  // fade a whole group: stores each material's own opacity once, then scales it
  function fade(obj, k) {
    obj.visible = k > 0.002;
    obj.traverse((c) => {
      const m = c.material; if (!m) return;
      const u = m.uniforms && m.uniforms.uK;
      if (m.userData.o0 === undefined) m.userData.o0 = u ? u.value : m.opacity;
      if (u) u.value = m.userData.o0 * k; else m.opacity = m.userData.o0 * k;
    });
  }

  function targetMarker(t) {
    const q = project(t.lon, t.lat);
    const sus = t.class === "suspect" || t.class === "spoofed" || t.class === "dark";
    const litScale = t.class === "spoofed" ? 1.6 : t.class === "dark" ? 1.3 : 1.45;
    const fixed = t.class === "fixed";
    const r0 = 0.0135 + 0.009 * Math.min(t.length_m || 100, 250) / 250;
    const g = new THREE.Group();
    g.position.set(q.x, Y_MARK, q.z);
    // one wrapper per look: a suspect target has a plain look (before the story names it) and a lit look
    const look = (col, r, tall, wide, strength, glowRing) => {
      const w = new THREE.Group(), body = new THREE.Group(); w.add(body);
      body.add(flat(discGeo(r * 1.2, fixed ? 4 : 40), ABYSS, 0.6, 0, 4));
      // thin dark outline on both edges of the ring (about a third of its stroke), under the coloured ring
      const o = (fixed ? 0.35 : 0.3) * r * 0.35, ri = r * 0.7, ro = fixed ? r * 1.05 : r;
      body.add(flat(fixed ? ringGeo(ri - o, ro + o, 4, Math.PI / 4) : ringGeo(ri - o, ro + o, 48), ABYSS, 0.85, 0.0004, 5));
      body.add(flat(fixed ? ringGeo(ri, ro, 4, Math.PI / 4) : ringGeo(ri, ro, 48), col, 0.98, 0.0008, 6));
      if (glowRing) {
        body.add(flat(discGeo(r * 2.7), col, 0.16, -0.0008, 3));
        body.add(flat(ringGeo(r * 1.55, r * 1.7, 56), col, 0.85, 0.0004, 5));
      }
      w.add(beam(col, tall, wide, strength));
      breathers.push({ obj: body, phase: Math.random() * 6.28, amp: glowRing ? 0.05 : 0.035 });
      g.add(w); return w;
    };
    const it = { kind: "target", item: t, id: t.id, pos: new THREE.Vector3(q.x, Y_MARK, q.z), text: targetText(t), group: g, r: r0, vy: 0.5 - q.z, lit: 1 };
    if (sus) {
      const plain = look(COLORS.unchecked, r0, 0.05, 0.006, 0.55, false);
      const lit = look(COLORS[t.class], r0 * litScale, 0.34, 0.011, 1.5, true);
      it.label = addLabel(t.id, new THREE.Vector3(q.x, Y_MARK, q.z), "id", 0, -2);
      it.label.worldR = r0 * litScale * 1.75; it.label.owner = "targets";          // sits just above the lit ring at any zoom
      it.litR = r0 * litScale; it.setLit = (k) => { it.lit = k; fade(lit, k); fade(plain, 1 - k); it.label.a = k; };
      it.setLit(1);
    } else look(COLORS[t.class] ?? COLORS.unchecked, r0, fixed ? 0.09 : 0.05, 0.006, fixed ? 0.8 : 0.55, false);
    layerG.targets.add(g); it.layer = layerG.targets;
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
      g.add(flat(discGeo(0.0075, 24), ABYSS, 0.85, -0.0004, 6));
      g.add(flat(discGeo(0.0063, 24), AIS_EDGE, 0.95, 0, 6));
      g.add(flat(discGeo(0.0042, 24), AIS_CYAN, 1, 0.0006, 7));
    }
    layerG.ais.add(g);
    items.push({ kind: "ais", item: a, id: String(a.mmsi), name: a.name || String(a.mmsi), pos: new THREE.Vector3(q.x, Y_AIS, q.z), text: aisText(a), group: g, layer: layerG.ais, vy: 0.5 - q.z });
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
    layerG.infra.add(g);
    const lbl = addLabel(name, new THREE.Vector3(q.x, Y_AIS, q.z), "platform", -14, 0, -1, -0.5); lbl.owner = "infra";
    items.push({ kind: "platform", item: f, id: name, pos: new THREE.Vector3(q.x, Y_AIS, q.z), text: [name, String(f.properties?.source || "")].filter(Boolean), group: g, layer: layerG.infra, label: lbl, vy: 0.5 - q.z });
  }


  // ---------- database cases, zones, suspect links (the end state of a pass) ----------
  const dropLabel = (l) => { if (!l) return; l.el.remove(); const i = labels.indexOf(l); if (i >= 0) labels.splice(i, 1); };
  function makeFix(lonlat, withPulses = true, R = 0.0125) {
    const q = ll(lonlat);
    const fg = new THREE.Group(); fg.position.set(q.x, 0.02, q.z); fg.renderOrder = 9;
    fg.add(flat(discGeo(R * 1.1, 40), ABYSS, 0.45, -0.0004, 8));
    fg.add(flat(ringGeo(R * 0.58, R * 0.9, 56), ORANGE, 1, 0, 9));
    fg.add(flat(ringGeo(R * 0.92, R * 1.04, 56), 0xffffff, 1, 0.0004, 10));
    const pulses = withPulses ? [0, 1].map(() => { const m = flat(ringGeo(0.96, 1, 72), ORANGE, 0.5, -0.0006, 8); m.scale.setScalar(R); fg.add(m); return m; }) : [];
    return { g: fg, pulses, R, pos: new THREE.Vector3(q.x, 0.02, q.z) };
  }
  // hollow orange square with a white core: the position a vessel's AIS claims
  function claimShape(q) {
    const g = new THREE.Group(); g.position.set(q.x, Y_AIS + 0.002, q.z);
    const o = 0.0009;
    g.add(flat(squareGeo(0.0215), ABYSS, 0.5, -0.0006, 6));
    g.add(flat(ringGeo(0.0082 - o, 0.0117 + o, 4, Math.PI / 4), ABYSS, 0.9, 0, 6));
    g.add(flat(ringGeo(0.0082, 0.0117, 4, Math.PI / 4), ORANGE, 1, 0.0006, 7));
    const core = new THREE.CircleGeometry(0.0034, 4); core.rotateX(-Math.PI / 2); core.rotateY(Math.PI / 4);
    g.add(flat(core, 0xffffff, 1, 0.0012, 8));
    g.scale.setScalar(1.35);
    return g;
  }
  const targetLL = (layers, id, fallback) => {
    const t = (layers?.targets || []).find((x) => x.id === id);
    if (t) return project(t.lon, t.lat);
    return fallback ? project(fallback.lon, fallback.lat) : null;
  };
  function caseVisual(c, layers) {
    const A = c.ais_position; if (!A) return;
    const qa = project(A.lon, A.lat), ev = c.sar_evidence?.contradicted_by || {};
    const qt = targetLL(layers, ev.target, c.radar_position);
    const track = (c.ais_track || []).filter((p) => p && isFinite(p.lon) && isFinite(p.lat)).map((p) => { const q = project(p.lon, p.lat); return new THREE.Vector3(q.x, 0.016, q.z); });
    if (track.length > 1) {
      track.push(new THREE.Vector3(qa.x, 0.016, qa.z));
      layerG.links.add(lineMesh(track, { width: 0.0046, color: ABYSS, dash: 0.014, duty: 0.6, alpha: 0.55, order: 7 }));
      layerG.links.add(lineMesh(track, { width: 0.0024, color: AIS_CYAN, dash: 0.014, duty: 0.6, alpha: 0.95, order: 8 }));
    }
    if (qt) layerG.links.add(lineMesh(flatLine(qa, qt), { width: 0.0048, color: 0xff9a35, dash: 0.0125, duty: 0.45, order: 9 }));
    const g = claimShape(qa); layerG.links.add(g);
    const lbl = addLabel("AIS claim: " + (c.name || c.mmsi), new THREE.Vector3(qa.x, Y_AIS, qa.z), "story reach", 16, 0, 0, -0.5); lbl.owner = "links";
    items.push({ kind: "claim", item: c, id: "claim:" + c.id, hot: (c.name || c.mmsi) + ": AIS claims it is here", pos: new THREE.Vector3(qa.x, Y_AIS, qa.z), group: g, layer: layerG.links, vy: 0.5 - qa.z,
      text: [(c.name || "") + " (MMSI " + c.mmsi + ")", "AIS position at the pass. The radar sees no ship here.", "Score " + c.risk_score + " (" + c.risk_tier + ")"] });
  }
  function zoneVisual(z) {
    const q = ll(z.centre), R = z.radius_km * unitsPerKm(z.centre[1]);
    const g = new THREE.Group();
    const disc = flat(discGeo(R, 128), ZONE, 0.13, 0.008, 3); disc.position.set(q.x, 0.008, q.z); g.add(disc);
    const edge = []; for (let i = 0; i <= 160; i++) { const a = i / 160 * Math.PI * 2; edge.push(new THREE.Vector3(q.x + R * Math.cos(a), 0.009, q.z + R * Math.sin(a))); }
    g.add(lineMesh(edge, { width: 0.0034, color: ZONE_EDGE, dash: 0.034, duty: 0.58, alpha: 0.95, order: 4 }));
    layerG.zones.add(g);
    const lbl = addLabel("GNSS interference zone", new THREE.Vector3(q.x, 0.009, q.z - R), "platform", 0, -4, -0.5, -1); lbl.owner = "zones";
    items.push({ kind: "zone", item: z, id: String(z.id), hot: "GNSS interference zone", hitR: R, pos: new THREE.Vector3(q.x, 0.009, q.z), group: g, layer: layerG.zones, vy: 0.5 - q.z,
      text: ["GNSS interference zone", (z.vessels || []).length + " vessels, " + hhmm(z.start) + "-" + hhmm(z.end) + " UTC, penalties waived"] });
  }
  function linkVisual(k) {
    const a = ll(k.from), b = ll(k.to);
    layerG.links.add(lineMesh(arcCurve(a, b), { width: 0.0042, color: 0xff9a35, dash: 0.024, duty: 0.62, order: 9 }));
    layerG.links.add(makeFix(k.from, false).g);
  }

  function applyLayers() {
    const on = layerOn;
    radar.visible = glow.visible = on.radar;
    layerG.targets.visible = on.targets; layerG.ais.visible = on.ais; layerG.infra.visible = on.infra; layerG.zones.visible = on.zones;
    layerG.links.visible = on.links && !storyActive;
    for (const l of labels) if (l.owner) l.off = l.owner === "links" ? !(on.links && !storyActive) : !on[l.owner];
    dirty = true;
  }

  // ---------- camera ----------
  const FOV_T = Math.tan(rad(35) / 2);
  let W = 1, H = 1;
  const ins = { top: 90, bottom: 124, side: 24 };   // px kept free: legend, story bar, margins
  const polar0 = rad(40);
  const poseOf = (target, dist, polar = polar0) => ({
    target: target.clone(), pos: new THREE.Vector3(target.x, target.y + dist * Math.cos(polar), target.z + dist * Math.sin(polar)),
  });
  function setPose(p) { controls.target.copy(p.target); camera.position.copy(p.pos); controls.update(); dirty = true; }
  let flight = null, dirty = true, userMoved = false, curSpec = "overview";
  const userCbs = [], pickCbs = [], frameCbs = [];

  // Pose (north up) whose view of the points fits the free part of the canvas, centred in it.
  const fitCam = new THREE.PerspectiveCamera(35, 1, 0.02, 30), fv = new THREE.Vector3();
  function fitPose(pts, minDist = 0.3) {
    fitCam.aspect = W / H; fitCam.updateProjectionMatrix();
    const ux0 = 2 * ins.side / W - 1, ux1 = 2 * (W - ins.side) / W - 1, uy1 = 1 - 2 * ins.top / H, uy0 = 1 - 2 * (H - ins.bottom) / H;
    let tx = (Math.min(...pts.map((p) => p.x)) + Math.max(...pts.map((p) => p.x))) / 2;
    let tz = (Math.min(...pts.map((p) => p.z)) + Math.max(...pts.map((p) => p.z))) / 2, d = 1.6;
    for (let i = 0; i < 40; i++) {
      fitCam.position.set(tx, d * Math.cos(polar0), tz + d * Math.sin(polar0)); fitCam.lookAt(tx, 0, tz); fitCam.updateMatrixWorld();
      let x0 = 9, x1 = -9, y0 = 9, y1 = -9;
      for (const p of pts) { fv.set(p.x, 0, p.z).project(fitCam); x0 = Math.min(x0, fv.x); x1 = Math.max(x1, fv.x); y0 = Math.min(y0, fv.y); y1 = Math.max(y1, fv.y); }
      const sc = Math.max((x1 - x0) / (ux1 - ux0), (y1 - y0) / (uy1 - uy0));
      const cx = (x0 + x1) / 2 - (ux0 + ux1) / 2, cy = (y0 + y1) / 2 - (uy0 + uy1) / 2;
      tx += cx * d * FOV_T * (W / H); tz -= cy * d * FOV_T / Math.sin(polar0);
      d = Math.min(3.4, Math.max(minDist, d * (1 + (sc - 1) * 0.8)));
    }
    return poseOf(new THREE.Vector3(tx, 0, tz), d);
  }
  const FOOT = [[-PLANE_W / 2, -0.5], [PLANE_W / 2, -0.5], [PLANE_W / 2, 0.5], [-PLANE_W / 2, 0.5]].map(([x, z]) => ({ x: x * 1.015, z: z * 1.015 }));
  const MIN_EXT = 0.31;
  function poseFor(spec) {
    if (!spec || spec === "overview" || spec.overview) return fitPose(FOOT, 1.2);
    const pts = (spec.points || []).map(([lo, la]) => project(lo, la));
    if (!pts.length) return fitPose(FOOT, 1.2);
    const xs = pts.map((p) => p.x), zs = pts.map((p) => p.z);
    const cx = (Math.min(...xs) + Math.max(...xs)) / 2, cz = (Math.min(...zs) + Math.max(...zs)) / 2;
    const ex = Math.max(MIN_EXT, Math.max(...xs) - Math.min(...xs)), ez = Math.max(MIN_EXT, Math.max(...zs) - Math.min(...zs));
    return fitPose([...pts, { x: cx - ex / 2, z: cz - ez / 2 }, { x: cx + ex / 2, z: cz + ez / 2 }], 0.3);
  }
  function resize() {
    W = Math.max(host.clientWidth, 1); H = Math.max(host.clientHeight, 1);
    renderer.setSize(W, H, false);
    camera.aspect = W / H; camera.updateProjectionMatrix();
    refit();
  }
  function refit() { if (!userMoved && !flight) setPose(poseFor(curSpec)); dirty = true; }

  function flyTo(spec, o = {}) {
    curSpec = spec || "overview"; userMoved = false;
    const pose = poseFor(curSpec);
    if (reducedMotion || o.cut || (spec && spec.ms === 0)) { flight = null; setPose(pose); return; }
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
  controls.addEventListener("start", () => { flight = null; userMoved = true; userCbs.forEach((f) => f()); });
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
  const ray = new THREE.Raycaster(), flatY = new THREE.Plane(new THREE.Vector3(0, 1, 0), 0), hitP = new THREE.Vector3();
  const shown = (it) => it.group.visible && (!it.layer || it.layer.visible);
  function pickAt(cx, cy) {
    let best = null, bd = 16 * 16;
    for (const it of items) {
      if (!shown(it) || it.hitR) continue;
      const s = screenOf(it.pos); if (s.behind) continue;
      const d = (s.x - cx) ** 2 + (s.y - cy) ** 2;
      if (d < bd) { bd = d; best = it; }
    }
    if (!best) {                     // big areas (zones): a click anywhere inside the disc
      ray.setFromCamera(new THREE.Vector2(cx / W * 2 - 1, 1 - cy / H * 2), camera);
      if (ray.ray.intersectPlane(flatY, hitP)) {
        let bz = 1e9;
        for (const it of items) {
          if (!it.hitR || !shown(it)) continue;
          const d = Math.hypot(hitP.x - it.pos.x, hitP.z - it.pos.z);
          if (d < it.hitR && it.hitR < bz) { bz = it.hitR; best = it; }
        }
      }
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

  // ---------- story visuals ----------
  const ease = (k) => (k < 0.5 ? 4 * k * k * k : 1 - Math.pow(-2 * k + 2, 3) / 2);
  const rng = (x, a, b) => Math.min(1, Math.max(0, (x - a) / (b - a)));
  const utcHM = (iso) => { const d = new Date(iso); return isNaN(d) ? null : d.toISOString().slice(11, 16); };

  // Visuals of the step kinds beyond the first four. Each pushes { idx, update(index, tt, phase) } onto sb.vis.
  const HANDLED = new Set(["pass", "verdict", "ais_gap", "sar_gap_confirmation"]);
  const targetItem = (id) => items.find((x) => x.kind === "target" && x.id === id);
  function buildKindVisual(st, i) {
    const d = st.data || {};
    const vis = (update, extra) => sb.vis.push({ idx: i, update, ...extra });
    const lblAt = (text, pos, cls, dx, dy, ax, ay) => addLabel(text, pos, cls, dx, dy, ax, ay, storyLabels);
    const hasCase = (c) => c && cases.some((x) => x.ais_position && Math.abs(x.ais_position.lon - c[0]) < 0.01 && Math.abs(x.ais_position.lat - c[1]) < 0.01);
    const kept = (index, v) => v || (index > i ? 1 : 0);
    if (HANDLED.has(st.kind)) return;
    if (st.kind === "sar_dark_target") {
      const it = targetItem(d.targetId); if (!it) return;
      sb.lit[it.id] = { idx: i, a: 0.2, b: 0.34 };
      const len = d.lengthM ?? it.item.length_m;
      const lb = lblAt(it.id + (len != null ? " · " + len + " m" : "") + " · no AIS", it.pos, "story", 0, -10, -0.5, -1);
      lb.worldR = it.litR * 1.75;
      vis((index, tt, ph) => { lb.a = index === i ? ph(i, 0.34, 0.5) : 0; }, { hideId: it.id });
    } else if (st.kind === "ais_no_radar_return" && d.claim) {
      const q = ll(d.claim), col = hasCase(d.claim) ? ORANGE : MAGENTA, R = (d.searchKm || 2) * unitsPerKm(d.claim[1]);
      const g = new THREE.Group(); g.position.set(q.x, Y_AIS + 0.003, q.z); g.renderOrder = 9;
      g.add(flat(squareGeo(0.0165), 0xffffff, 1, 0, 8)); g.add(flat(squareGeo(0.0108), col, 1, 0.0006, 9));
      const rg = new THREE.Group(); rg.position.set(q.x, 0.011, q.z);
      const wr = 0.0022 / R;
      rg.add(flat(ringGeo(1 - wr, 1, 96), 0xf6d9b4, 0.7, 0, 3)); rg.add(flat(discGeo(1, 96), 0xf6d9b4, 0.06, -0.0004, 2));
      storyG.add(g, rg);
      const lb = lblAt("radar: nothing here", new THREE.Vector3(q.x, 0.011, q.z + R), "story reach", 0, 6, -0.5, 0);
      vis((index, tt, ph) => {
        fade(g, kept(index, ph(i, 0.05, 0.2)));
        const k = Math.max(kept(index, ph(i, 0.2, 0.7)), 1e-4); rg.visible = k > 0.001; rg.scale.set(k * R, 1, k * R);
        lb.a = index === i ? ph(i, 0.62, 0.78) : 0;
      });
    } else if (st.kind === "ais_position_contradicted" && d.claim) {
      const qa = ll(d.claim), it = targetItem(d.targetId);
      const qt = it ? { x: it.pos.x, z: it.pos.z } : st.frame?.[1] ? ll(st.frame[1]) : null;
      const g = claimShape(qa); storyG.add(g);
      const tr = (d.track || []).map(([lo, la]) => { const q = project(lo, la); return new THREE.Vector3(q.x, 0.016, q.z); });
      let trk = null, ln = null, lb = null;
      if (tr.length > 1) {
        tr.push(new THREE.Vector3(qa.x, 0.016, qa.z));
        const back = lineMesh(tr, { width: 0.0046, color: ABYSS, dash: 0.014, duty: 0.6, alpha: 0.55, order: 7, grow: 0 });
        const top = lineMesh(tr, { width: 0.0024, color: AIS_CYAN, dash: 0.014, duty: 0.6, alpha: 0.95, order: 8, grow: 0 });
        storyG.add(back, top); trk = [back, top];
      }
      if (qt) {
        ln = lineMesh(flatLine(qa, qt), { width: 0.0048, color: 0xff9a35, dash: 0.0125, duty: 0.45, head: true, grow: 0 }); storyG.add(ln);
        const len = it?.item.length_m;
        const km = d.distanceKm ?? haversineKm(d.claim, st.frame?.[1] || d.claim);
        lb = lblAt(Number(km).toFixed(1) + " km" + (len != null ? " · " + len + " m on radar" : ""), new THREE.Vector3((qa.x + qt.x) / 2, 0.02, (qa.z + qt.z) / 2), "story reach", 0, -8, -0.5, -1);
        if (it) sb.lit[it.id] = { idx: i, a: 0.62, b: 0.8 };
      }
      vis((index, tt, ph) => {
        const on = layerOn.links;
        fade(g, kept(index, ph(i, 0, 0.12)));
        if (trk) { const k = kept(index, ph(i, 0.08, 0.42)); for (const m of trk) { m.material.uniforms.uGrow.value = k; m.visible = on && k > 0.001; } }
        if (ln) { const k = kept(index, ph(i, 0.42, 0.66)); ln.material.uniforms.uGrow.value = k; ln.visible = on && k > 0.001; }
        if (lb) lb.a = index === i ? ph(i, 0.7, 0.82) : 0;
      });
    } else if (st.kind === "near_infrastructure" && d.claim) {
      const fx = makeFix(d.claim, false, 0.011);
      if (!sb.steps.some((x, j) => j < i && (x.kind === "ais_no_radar_return" || x.kind === "ais_position_contradicted"))) storyG.add(fx.g);
      let ln = null, lb = null; const qa = ll(d.claim);
      if (d.platform) {
        const qp = ll(d.platform);
        ln = lineMesh(flatLine(qa, qp, 0.022), { width: 0.0026, color: 0xd9c8f5, head: true, grow: 0 }); storyG.add(ln);
        lb = lblAt(haversineKm(d.claim, d.platform).toFixed(1) + " km from the platform", new THREE.Vector3((qa.x + qp.x) / 2, 0.022, (qa.z + qp.z) / 2), "story reach", 0, -8, -0.5, -1);
      }
      vis((index, tt, ph) => {
        fade(fx.g, kept(index, ph(i, 0.05, 0.2)));
        if (ln) { const k = kept(index, ph(i, 0.25, 0.65)); ln.material.uniforms.uGrow.value = k; ln.visible = k > 0.001; lb.a = index === i ? ph(i, 0.6, 0.75) : 0; }
      });
    } else {
      const at = st.focus || st.frame?.[0]; if (!at) return;
      const fx = makeFix(at, true); storyG.add(fx.g);
      const pl = { fx, speed: 0.14, on: 0 }; sb.pulsers.push(pl);
      let ln = null, ox = null;
      if (st.kind === "correlated_vessel" && d.other) {
        ln = lineMesh(flatLine(ll(at), ll(d.other), 0.02), { width: 0.0032, color: 0xff9a35, dash: 0.0105, duty: 0.4, grow: 0 }); storyG.add(ln);
        ox = makeFix(d.other, false, 0.009); storyG.add(ox.g);
      }
      vis((index, tt, ph) => {
        const seen = kept(index, ph(i, 0.05, 0.2));
        fade(fx.g, seen);
        pl.on = index === i && !reducedMotion ? seen : 0;
        for (const m of fx.pulses) m.visible = !!pl.on;
        if (ln) { const k = kept(index, ph(i, 0.3, 0.7)); ln.material.uniforms.uGrow.value = k; ln.visible = layerOn.links && k > 0.001; fade(ox.g, k); }
      });
    }
  }

  function buildStoryObjs(steps) {
    disposeStory();
    const gapIdx = steps.findIndex((s) => s.kind === "ais_gap"), confIdx = steps.findIndex((s) => s.kind === "sar_gap_confirmation");
    const gap = steps[gapIdx], conf = steps[confIdx], link = conf?.data?.link;
    const fixLL = link?.from || gap?.focus || null;
    sb = { steps, gapIdx, confIdx, gap, conf, link, fixLL, fix: null, arc: null, ring: null, vis: [], lit: {}, pulsers: [] };
    if (fixLL) {
      const fx = makeFix(fixLL), fg = fx.g, pulses = fx.pulses, R = fx.R, pos = fx.pos;
      storyG.add(fg);
      const lost = utcHM(gap?.data?.lostAt);
      const lblLost = lost ? addLabel("signal lost " + lost + " UTC", pos, "story", 18, -8, 0, -1, storyLabels) : null;
      let counter = null;
      if (typeof gap?.data?.silentMin === "number") {
        counter = addLabel(null, pos, "story counter", 18, 6, 0, 0, storyLabels);
        const cap = document.createElement("span"), num = document.createElement("strong");
        cap.className = "cap"; cap.textContent = "silent when the satellite passed"; num.className = "num";
        counter.el.append(cap, num); counter.num = num; counter.min = gap.data.silentMin;
      }
      sb.fix = { g: fg, pulses, R, lblLost, counter, pos };
      sb.pulsers.push({ fx: sb.fix, speed: 0.3, on: 0 });
    }
    if (conf?.data?.targetId) sb.lit[conf.data.targetId] = { idx: confIdx, a: 0.2, b: 0.34 };
    steps.forEach((st, i) => { try { buildKindVisual(st, i); } catch (e) { console.warn("story visual", st.kind, e); } });
    if (fixLL && link) {
      const a = project(link.from[0], link.from[1]), b = project(link.to[0], link.to[1]);
      const N = 72, curve = arcCurve(a, b, N);
      const rb = ribbon(curve, 0.0042);
      const mat = new THREE.ShaderMaterial({
        transparent: true, depthWrite: false, side: THREE.DoubleSide,
        uniforms: { uGrow: { value: 0 }, uLen: { value: rb.len }, uColor: { value: new THREE.Color(0xff9a35) } },
        vertexShader: VERT_UV,
        fragmentShader: `uniform float uGrow; uniform float uLen; uniform vec3 uColor; varying vec2 vUv;
          void main(){
            float u = vUv.x; if (u > uGrow) discard;
            float dash = step(fract(u * uLen / 0.024), 0.62);
            float edge = 1.0 - pow(abs(vUv.y - 0.5) * 2.0, 3.0);
            float head = exp(-(uGrow - u) * uLen * 55.0);
            gl_FragColor = vec4(mix(uColor, vec3(1.0, 0.93, 0.8), head * 0.7), (dash * 0.95 + head * 0.35) * edge);
          }`,
      });
      const arc = new THREE.Mesh(rb.geo, mat); arc.renderOrder = 9; arc.frustumCulled = false; storyG.add(arc);
      const mid = curve[Math.round(N * 0.5)];
      const km = haversineKm(link.from, link.to);
      const lblKm = addLabel(km.toFixed(1) + " km", new THREE.Vector3(mid.x, mid.y, mid.z), "story reach", 0, -8, -0.5, -1, storyLabels);
      sb.arc = { mat, lblKm, km };
      const reach = conf?.data?.reachKm;
      if (typeof reach === "number") {
        const Rw = reach * unitsPerKm(link.from[1]);
        const rg = new THREE.Group(); rg.position.set(a.x, 0.009, a.z); rg.renderOrder = 2;
        const wr = 0.0024 / Rw;
        rg.add(flat(ringGeo(1 - wr, 1, 160), 0xf6d9b4, 0.62, 0, 3));
        rg.add(flat(discGeo(1, 160), 0xf6d9b4, 0.05, -0.0004, 2));
        storyG.add(rg);
        // label on the ring where it lies inside the footprint, toward the north-east
        // and clear of markers (the label is about 0.3 x 0.05 units at overview scale)
        let ang = -0.35;
        const free = (px, pz) => !items.some((it) => Math.abs(it.pos.x - px) < 0.2 && Math.abs(it.pos.z - pz) < 0.06);
        for (const c of [-0.35, -0.5, -0.2, -0.7, -0.9, 0.2, -1.1, 0.4, -1.3]) {
          const px = a.x + Rw * Math.cos(c), pz = a.z + Rw * Math.sin(c);
          if (Math.abs(px) < PLANE_W / 2 - 0.16 && Math.abs(pz) < 0.5 - 0.06 && free(px, pz)) { ang = c; break; }
        }
        const lblRing = addLabel("could have travelled " + reach + " km", new THREE.Vector3(a.x + Rw * Math.cos(ang), 0.01, a.z + Rw * Math.sin(ang)), "story reach", 0, 0, -0.5, -0.5, storyLabels);
        sb.ring = { g: rg, Rw, lblRing, wr };
      }
    }
  }

  // Pure function of (steps, index, t): every object's state is computed from these three alone.
  function showStory(steps, index = 0, tt = 1) {
    dirty = true;
    storyActive = !!steps; applyLayers();
    if (!steps) {
      if (sb) disposeStory();
      radarMat.uniforms.uReveal.value = 1;
      for (const it of items) { fade(it.group, 1); if (it.label) it.label.a = 1; it.setLit?.(1); }
      storyG.visible = false;
      return;
    }
    if (!sb || sb.steps !== steps) buildStoryObjs(steps);
    storyG.visible = true;
    const asc = (steps[0]?.data?.orbit || "ascending") === "ascending";
    radarMat.uniforms.uAsc.value = asc ? 1 : 0;
    const rev = index > 0 ? 1 : ease(rng(tt, 0, 0.8));
    radarMat.uniforms.uReveal.value = rev;
    const pe = rev * 1.02;
    const phase = (idx, a, b) => (idx < 0 ? 0 : index > idx ? 1 : index === idx ? ease(rng(tt, a, b)) : 0);
    const hid = new Set(sb.vis.filter((v) => v.hideId && v.idx === index).map((v) => v.hideId));
    for (const it of items) {
      if (it.kind === "claim" || it.kind === "zone") continue;
      const sw = asc ? it.vy : 1 - it.vy;
      const a = rev >= 1 ? 1 : ease(rng(pe - sw, 0, 0.05));
      fade(it.group, a);
      if (it.label && it.kind === "platform") it.label.a = a;
      if (it.setLit) { const L = sb.lit[it.id], lk = L ? phase(L.idx, L.a, L.b) : 1; it.setLit(lk); it.label.a = hid.has(it.id) ? 0 : lk * a; }
    }
    const f = sb.fix;
    if (f) {
      const seen = (sb.gapIdx >= 0 && index >= sb.gapIdx) || (sb.confIdx >= 0 && index >= sb.confIdx);
      const dk = sb.gapIdx >= 0 ? phase(sb.gapIdx, 0.2, 0.32) : seen ? 1 : 0;
      fade(f.g, seen ? Math.max(dk, index > Math.max(sb.gapIdx, 0) ? 1 : 0) : 0);
      if (f.lblLost) f.lblLost.a = seen ? phase(sb.gapIdx, 0.3, 0.42) : 0;
      if (f.counter) {
        f.counter.a = index === sb.gapIdx ? ease(rng(tt, 0.34, 0.44)) : 0;
        const n = Math.round(f.counter.min * (1 - Math.pow(1 - rng(tt, 0.38, 0.86), 3)));
        const txt = n + " min"; if (f.counter.num.textContent !== txt) { f.counter.num.textContent = txt; f.counter.w = 0; }
      }
      sb.pulsers[0].on = index === sb.gapIdx && !reducedMotion ? dk : 0;
      for (const m of f.pulses) m.visible = !!sb.pulsers[0].on;
    }
    if (sb.arc) {
      const g = phase(sb.confIdx, 0.3, 0.58);
      sb.arc.mat.uniforms.uGrow.value = g; sb.arc.mat.visible = g > 0.001 && layerOn.links;
      sb.arc.lblKm.a = phase(sb.confIdx, 0.54, 0.64);
    }
    const rg = sb.ring;
    if (rg) {
      const k = phase(sb.confIdx, 0.5, 0.9), kk = Math.max(k, 1e-4);
      rg.g.visible = k > 0.001 && layerOn.links; rg.g.scale.set(kk * rg.Rw, 1, kk * rg.Rw);
      rg.lblRing.a = phase(sb.confIdx, 0.84, 0.94);
    }
    for (const v of sb.vis) v.update(index, tt, phase);
  }

  // ---------- drawing ----------
  let t = 0, frozen = false;
  const rects = [], v2 = new THREE.Vector3();
  const hit = (a, b, pad) => a.x0 < b.x1 + pad && a.x1 > b.x0 - pad && a.y0 < b.y1 + pad && a.y1 > b.y0 - pad;
  function placeLabels() {
    const out = (s) => s.behind || s.x < -60 || s.y < -30 || s.x > W + 60 || s.y > H + 30;
    const rectOf = (l, s, ox = 0, oy = 0) => ({ x0: s.x + l.dx + ox + l.ax * l.w, y0: s.y + l.dy + oy + l.ay * l.h, x1: s.x + l.dx + ox + (1 + l.ax) * l.w, y1: s.y + l.dy + oy + (1 + l.ay) * l.h });
    const put = (l, s, ox, oy) => { l.el.style.transform = `translate3d(${s.x + l.dx + ox}px, ${s.y + l.dy + oy}px, 0) translate(${l.ax * 100}%, ${l.ay * 100}%) rotate(0.02deg)`; };
    rects.length = 0;
    const shownIt = hover && hover !== selected ? hover : null;
    // marker labels first: they win every collision
    for (const l of labels) {
      if (l.place) continue;
      const s = screenOf(l.pos), vis = l.a > 0.01 && !l.off && !out(s);
      if (l.worldR && vis) { const e = screenOf(v2.copy(l.pos).setX(l.pos.x + l.worldR)); l.dy = -(Math.hypot(e.x - s.x, e.y - s.y) + 7); }
      l.el.style.visibility = vis ? "visible" : "hidden";
      if (!vis) continue;
      if (!l.w) { l.w = l.el.offsetWidth; l.h = l.el.offsetHeight; }
      l.el.style.opacity = l.a.toFixed(3);
      put(l, s, 0, 0); rects.push(rectOf(l, s));
    }
    hot.hidden = !shownIt;
    if (shownIt) {
      const shown = shownIt;
      hot.textContent = shown.hot ?? (shown.kind === "ais" ? shown.name : shown.id);
      const s = screenOf(shown.pos), w = hot.offsetWidth, h = hot.offsetHeight;
      hot.style.transform = `translate3d(${s.x}px, ${s.y - 14}px, 0) translate(-50%, -100%) rotate(0.02deg)`;
      rects.push({ x0: s.x - w / 2, y0: s.y - 14 - h, x1: s.x + w / 2, y1: s.y - 14 });
    }
    // marker symbols
    for (const it of items) {
      if (!shown(it) || it.hitR) continue;
      const s = screenOf(it.pos); if (out(s)) continue;
      const rr = it.kind === "target" ? 15 : 9;
      rects.push({ x0: s.x - rr, y0: s.y - rr, x1: s.x + rr, y1: s.y + rr });
    }
    if (sb?.fix && sb.fix.g.visible) { const s = screenOf(sb.fix.pos); rects.push({ x0: s.x - 14, y0: s.y - 14, x1: s.x + 14, y1: s.y + 14 }); }
    // place names step aside (below, above, sideways) or hide
    const places = labels.filter((l) => l.place).sort((a, b) => (b.el.classList.contains("city") ? 1 : 0) - (a.el.classList.contains("city") ? 1 : 0));
    const placed = [];
    for (const l of places) {
      const s = screenOf(l.pos);
      if (out(s)) { l.el.style.visibility = "hidden"; continue; }
      if (!l.w) { l.w = l.el.offsetWidth; l.h = l.el.offsetHeight; }
      const cands = [[0, 0], [0, 16], [0, -16], [l.w / 2 + 20, 0], [-l.w / 2 - 20, 0], [0, 30], [0, -30]];
      let pick = null;
      for (const [ox, oy] of cands) {
        const r = rectOf(l, s, ox, oy);
        if (!rects.some((q) => hit(r, q, 5)) && !placed.some((q) => hit(r, q, 6)) && r.x0 > 4 && r.x1 < W - 4 && r.y0 > 4 && r.y1 < H - 4) { pick = [ox, oy, r]; break; }
      }
      if (!pick) { l.el.style.visibility = "hidden"; continue; }
      l.el.style.visibility = "visible"; put(l, s, pick[0], pick[1]); placed.push(pick[2]);
    }
    if (selected && !card.hidden) {
      const s = screenOf(selected.pos);
      const cw = card.offsetWidth || 220, ch = card.offsetHeight || 80;
      const x = Math.min(Math.max(s.x + 18, 8), W - cw - 8), y = Math.min(Math.max(s.y - ch - 14, 8), H - ch - ins.bottom);
      card.style.transform = `translate3d(${x}px, ${y}px, 0) rotate(0.02deg)`;
    }
  }
  function render() {
    if (!reducedMotion && !frozen) for (const b of breathers) b.obj.scale.setScalar(1 + b.amp * Math.sin(t * 1.1 + b.phase));
    if (sb) for (const pl of sb.pulsers) {
      if (!pl.on) continue;
      pl.fx.pulses.forEach((m, i) => {
        const p = (t * pl.speed + i * 0.5) % 1;
        m.scale.setScalar(pl.fx.R * (1.1 + p * 3.6)); m.material.opacity = 0.55 * Math.pow(1 - p, 1.6) * pl.on;
      });
    }
    renderer.render(scene, camera);
    placeLabels();
    dirty = false;
  }

  let raf = 0, last = performance.now(), disposed = false;
  function frame(now) {
    if (disposed) return;
    raf = requestAnimationFrame(frame);
    if (document.hidden) { last = now; return; }
    try {
      const dt = Math.min(Math.max(now - last, 0), 250); last = now; if (!frozen) t += dt / 1000;
      stepFlight(performance.now());
      if (controls.update()) dirty = true;
      clampPan();
      frameCbs.forEach((f) => f(dt));
      if (!reducedMotion) dirty = true;
      if (dirty) render();
    } catch (err) {       // a GL failure in the render loop: stop drawing and let the page fall back
      disposed = true; cancelAnimationFrame(raf);
      if (onError) onError(err); else throw err;
    }
  }
  canvas.addEventListener("webglcontextlost", (e) => { e.preventDefault(); if (onError) onError(new Error("WebGL context lost")); });

  const ro = new ResizeObserver(() => { try { resize(); render(); } catch (err) { if (onError) onError(err); } });
  ro.observe(host);
  resize();
  setPose(poseFor("overview"));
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
      cases = layers?.cases || [];
      for (const z of layers?.zones || []) zoneVisual(z);
      for (const k of layers?.links || []) linkVisual(k);
      for (const c of cases) caseVisual(c, layers);
      const n = (kind) => items.filter((i) => i.kind === kind).length;
      counts = { targets: n("target"), ais: n("ais"), platforms: n("platform"), zones: n("zone"), spoofs: n("claim"), links: (layers?.links || []).length };
      showStory(null); render();
    },
    setLayers(o) { Object.assign(layerOn, o || {}); applyLayers(); render(); },
    setRadarDim(on) { radarMat.uniforms.uDim.value = on ? 0.35 : 1; dirty = true; render(); },
    // sel = { mmsi?, targetId?, position?: [lon, lat], label? }: soft glow and a label on that vessel's marks; null clears
    highlight(sel) {
      for (const o of [...hiG.children]) { hiG.remove(o); disposeTree(o); }
      for (const l of hiLabels.splice(0)) dropLabel(l);
      if (sel) {
        const ais = sel.mmsi != null ? items.find((x) => x.kind === "ais" && x.id === String(sel.mmsi)) : null;
        const tgt = sel.targetId ? items.find((x) => x.kind === "target" && x.id === sel.targetId) : null;
        const marks_ = [];
        if (ais) marks_.push({ pos: ais.pos, r: 0.0125, col: 0x9deaff });
        if (tgt) marks_.push({ pos: tgt.pos, r: (tgt.litR || tgt.r) * 1.35, col: 0xffffff });
        if (!marks_.length && sel.position) { const q = project(sel.position[0], sel.position[1]); marks_.push({ pos: new THREE.Vector3(q.x, Y_AIS, q.z), r: 0.0125, col: 0xffffff }); }
        for (const m of marks_) {
          const g = new THREE.Group(); g.position.set(m.pos.x, 0.026, m.pos.z); g.renderOrder = 10;
          g.add(flat(discGeo(m.r * 3.2, 48), m.col, 0.14, -0.0008, 9));
          g.add(flat(discGeo(m.r * 2.0, 48), m.col, 0.12, -0.0004, 9));
          g.add(flat(ringGeo(m.r * 1.55, m.r * 1.75, 56), ABYSS, 0.8, 0, 10));
          g.add(flat(ringGeo(m.r * 1.6, m.r * 1.7, 56), m.col, 1, 0.0004, 11));
          hiG.add(g);
        }
        const text = sel.label || ais?.name || (tgt && !tgt.label ? tgt.id : null);
        if (text && marks_.length) {
          const l = addLabel(text, marks_[0].pos, "story", 0, -26, -0.5, -1); hiLabels.push(l);
        }
      }
      dirty = true; render();
    },
    showPin(lon, lat, label) {
      api.clearPin();
      const q = project(lon, lat), g = new THREE.Group(); g.position.set(q.x, Y_AIS + 0.003, q.z); g.renderOrder = 9;
      g.add(flat(discGeo(0.0135, 40), ABYSS, 0.6, -0.0004, 8));
      g.add(flat(ringGeo(0.0072, 0.0104, 48), 0xeaf3f6, 1, 0, 9));
      g.add(flat(discGeo(0.003, 24), 0xeaf3f6, 1, 0.0006, 10));
      g.add(beam(0xeaf3f6, 0.09, 0.006, 0.8));
      pinG.add(g);
      if (label) pinLabel = addLabel(label, new THREE.Vector3(q.x, Y_AIS, q.z), "story reach", 0, -16, -0.5, -1);
      dirty = true; render();
    },
    clearPin() {
      for (const o of [...pinG.children]) { pinG.remove(o); disposeTree(o); }
      dropLabel(pinLabel); pinLabel = null; dirty = true;
    },
    showStory,
    flyTo, resetView() { flyTo("overview"); },
    setInsets(o) { Object.assign(ins, o); refit(); },
    freeze(on) { frozen = !!on; },
    onPick(cb) { pickCbs.push(cb); }, onUserCamera(cb) { userCbs.push(cb); }, onFrame(cb) { frameCbs.push(cb); },
    render, get counts() { return counts; },
    markerScreen(id) { const it = items.find((i) => i.id === id); if (!it) return null; const s = screenOf(it.pos); return { x: s.x, y: s.y }; },
    labelScreen(text) { const l = labels.find((x) => x.el.textContent === text); if (!l) return null; const s = screenOf(l.pos); return { x: s.x + l.dx, y: s.y + l.dy, transform: l.el.style.transform }; },
    pointScreen(lon, lat) { const q = project(lon, lat); return screenOf(new THREE.Vector3(q.x, 0, q.z)); },
    select(id) { select(items.find((i) => i.id === id) || null); render(); },
    camera, controls,
    dispose() {
      disposed = true; cancelAnimationFrame(raf); ro.disconnect(); window.removeEventListener("keydown", onKey);
      controls.dispose(); clearAll();
      for (const o of [groundMesh, glow, radar]) { o.geometry.dispose(); o.material.dispose(); }
      renderer.dispose(); canvas.remove(); overlay.remove();
    },
  };
  return api;
}
