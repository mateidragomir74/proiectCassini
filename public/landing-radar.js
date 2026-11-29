// Interactive 3D radar for the landing page hero (three.js, no build step).
// The static <img> + HTML markers in .screen stay as the fallback: CSS hides them while
// this loads; it adds .gl once the first frame is drawn, or html.radar-fallback if 3D fails.
const html = document.documentElement;
const screen = document.querySelector(".screen");
const img = screen?.querySelector("img");

function giveUp(err) {
  console.warn("radar 3D off:", err);
  clearTimeout(window.radarFallbackTimer);
  html.classList.add("radar-fallback");
}

if (screen && img) init().catch(giveUp);
else giveUp("no .screen or radar image");

async function init() {
  const canvasTest = document.createElement("canvas");
  const testGl = canvasTest.getContext("webgl2") || canvasTest.getContext("webgl");
  if (!testGl) throw new Error("no WebGL");
  testGl.getExtension("WEBGL_lose_context")?.loseContext();   // free the throwaway context

  // dynamic import so a failed download rejects init() (and shows the fallback);
  // same URL as the <link rel="modulepreload"> in index.html, so it is fetched once
  const THREE = await import("./vendor/three.module.min.js?v=0.170.0");

  // reuse the page's <img> as the texture: no second radar.jpg request
  if (!img.complete) await new Promise((ok, fail) => {
    img.addEventListener("load", ok, { once: true });
    img.addEventListener("error", () => fail(new Error("radar image failed")), { once: true });
  });
  if (!img.naturalWidth) throw new Error("radar image failed");
  // decode() can stall while the page is not rendering (background tab), so do not wait on it for long
  await Promise.race([img.decode().catch(() => {}), new Promise(r => setTimeout(r, 300))]);

  const motionQuery = matchMedia("(prefers-reduced-motion: reduce)");
  let reduced = motionQuery.matches;
  const W = 1800 / 1383;                     // plane width; height is 1
  const P = (x, y, z = 0) => new THREE.Vector3((x / 100 - 0.5) * W, 0.5 - y / 100, z);

  // Targets of pass S1C 2026-11-24 (public/demo/passes/.../layers.json; lon/lat → % of bounds, Web Mercator)
  const TARGETS = [
    ["T001", 80.97, 12.15, 132, "matched"], ["T002", 27.54, 13.30, 79, "matched"],
    ["T003", 27.47, 14.73, 83, "matched"],  ["T004", 59.06, 17.58, 147, "matched"],
    ["T005", 45.83, 27.75, 215, "suspect"], ["T006", 88.80, 28.82, 140, "matched"],
    ["T007", 9.10, 44.47, 133, "matched"],  ["T008", 7.78, 45.03, 186, "matched"],
    ["T009", 10.06, 45.33, 105, "matched"], ["T010", 7.47, 45.90, 127, "matched"],
    ["T011", 8.44, 46.28, 152, "matched"],  ["T012", 7.01, 54.53, 152, "matched"],
    ["T013", 5.88, 66.58, 116, "matched"],  ["T014", 5.05, 67.01, 114, "matched"],
    ["T015", 29.43, 72.82, 103, "fixed"],
  ];
  const AIS_OFF = P(41.05, 73.1);
  const LABEL = {
    matched: "AIS matches radar",
    suspect: "No AIS · silent 95 min · click for report",
    fixed: "Fixed structure · gas platform",
  };
  const COLOR = { matched: 0x2fc79f, suspect: 0xf5c842, fixed: 0x7cc6e8 };

  // ---------- renderer ----------
  const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
  const canvas = renderer.domElement;
  canvas.className = "radar-gl";
  canvas.setAttribute("role", "img");
  canvas.setAttribute("aria-label", `${img.alt ? img.alt.replace(/[.\s]+$/, "") + ". " : ""}T005, 215 m, AIS silent 95 min before the pass`);
  screen.prepend(canvas);

  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(30, 1, 0.01, 20);
  const world = new THREE.Group();           // rotated by drag (yaw)
  scene.add(world);

  const tex = new THREE.Texture(img);
  tex.needsUpdate = true;
  tex.anisotropy = renderer.capabilities.getMaxAnisotropy();

  // ---------- radar plane with sweep shader ----------
  const uniforms = { uMap: { value: tex }, uSweep: { value: 1.2 }, uAspect: { value: W } };
  const plane = new THREE.Mesh(
    new THREE.PlaneGeometry(W, 1),
    new THREE.ShaderMaterial({
      uniforms, transparent: true, depthWrite: false,
      vertexShader: `varying vec2 vUv; void main(){ vUv = uv; gl_Position = projectionMatrix * modelViewMatrix * vec4(position,1.0); }`,
      fragmentShader: `
        uniform sampler2D uMap; uniform float uSweep; uniform float uAspect; varying vec2 vUv;
        const vec3 deep = vec3(0.012,0.075,0.105);
        const vec3 sea  = vec3(0.184,0.780,0.624);
        const vec3 foam = vec3(0.86,0.96,0.95);
        void main(){
          float g = dot(texture2D(uMap, vUv).rgb, vec3(0.333));
          vec2 p = (vUv - 0.5) * vec2(uAspect, 1.0);
          float d = length(p);
          float delta = mod(uSweep - atan(p.y, p.x), 6.2831853);
          float trail = exp(-delta * 1.4) + 0.25 * exp(-(6.2831853 - delta) * 18.0);
          float beam  = exp(-delta * 90.0);
          vec3 col = mix(deep, sea * 0.75, smoothstep(0.12, 0.8, g));
          col = mix(col, foam, smoothstep(0.72, 1.0, g));
          col *= 0.66 + 0.5 * trail;
          col += sea * beam * 0.4;
          float r = abs(fract(d * 5.0 + 0.5) - 0.5) / 5.0;            // range rings
          col += sea * (1.0 - smoothstep(0.0, 0.0018, r)) * 0.10;
          vec2 e = min(vUv, 1.0 - vUv);
          float edge = smoothstep(0.0, 0.10, min(e.x, e.y * uAspect));   // melt into the page, no frame
          gl_FragColor = vec4(col, edge);
        }`,
    })
  );
  plane.renderOrder = -1;                    // always under the markers
  world.add(plane);

  // ---------- targets ----------
  const pickables = [], pings = [];
  for (const [id, x, y, len, cls] of TARGETS) {
    const pos = P(x, y, 0.002);
    const r = 0.007 + (len / 215) * 0.006;
    const mat = new THREE.MeshBasicMaterial({ color: COLOR[cls], transparent: true, opacity: 0.95, depthWrite: false });
    const ring = new THREE.Mesh(
      cls === "fixed" ? new THREE.RingGeometry(r * 0.75, r, 4, 1, Math.PI / 4) : new THREE.RingGeometry(r * 0.72, r, 40),
      mat
    );
    ring.position.copy(pos);
    world.add(ring);

    const ping = new THREE.Mesh(new THREE.RingGeometry(r * 0.92, r, 40),
      new THREE.MeshBasicMaterial({ color: COLOR[cls], transparent: true, opacity: 0, depthWrite: false }));
    ping.position.copy(pos);
    world.add(ping);
    const ang = Math.atan2(pos.y, pos.x);     // angle seen from the plane centre, same as the shader
    pings.push({ ping, ang, base: r });

    const hit = new THREE.Mesh(new THREE.CircleGeometry(Math.max(r * 2.2, 0.022), 16),
      new THREE.MeshBasicMaterial({ visible: false }));
    hit.position.copy(pos);
    hit.userData = { id, len, cls };
    world.add(hit);
    pickables.push(hit);
  }

  // suspect: beam of light + floating beacon
  const sus = P(45.83, 27.75);
  const beamGeo = new THREE.BufferGeometry().setFromPoints([sus.clone(), sus.clone().setZ(0.16)]);
  beamGeo.setAttribute("color", new THREE.Float32BufferAttribute([0.96, 0.78, 0.26, 0.96, 0.78, 0.26], 3));
  world.add(new THREE.Line(beamGeo, new THREE.LineBasicMaterial({ color: 0xf5c842, transparent: true, opacity: 0.85 })));
  const beacon = new THREE.Mesh(new THREE.SphereGeometry(0.0065, 16, 12), new THREE.MeshBasicMaterial({ color: 0xf5c842 }));
  beacon.position.copy(sus).setZ(0.16);
  world.add(beacon);
  const halo = new THREE.Mesh(new THREE.RingGeometry(0.03, 0.034, 48),
    new THREE.MeshBasicMaterial({ color: 0xf5c842, transparent: true, opacity: 0.6, depthWrite: false }));
  halo.position.copy(sus).setZ(0.003);
  world.add(halo);

  // AIS-off marker, dashed track and a dot travelling it
  const off = new THREE.Mesh(new THREE.RingGeometry(0.006, 0.009, 24),
    new THREE.MeshBasicMaterial({ color: 0xf5c842, transparent: true, opacity: 0.9, depthWrite: false }));
  off.position.copy(AIS_OFF).setZ(0.002);
  world.add(off);
  const track = new THREE.Line(
    new THREE.BufferGeometry().setFromPoints([AIS_OFF.clone().setZ(0.002), sus.clone().setZ(0.002)]),
    new THREE.LineDashedMaterial({ color: 0xf5c842, dashSize: 0.012, gapSize: 0.01, transparent: true, opacity: 0.8 })
  );
  track.computeLineDistances();
  world.add(track);
  const runner = new THREE.Mesh(new THREE.SphereGeometry(0.0045, 12, 8), new THREE.MeshBasicMaterial({ color: 0xf5c842 }));
  world.add(runner);

  // ---------- HTML labels projected onto the 3D scene ----------
  const tags = screen.querySelectorAll(".tag");
  const tagAnchors = [[tags[0], beacon.position, 0, -12, "translate(-50%, -100%)"], [tags[1], AIS_OFF, 12, 10, "translateY(-50%)"]];
  const tagStyles = [...tags].map(el => el.getAttribute("style"));   // static % fallback, restored if WebGL dies
  // labels use transform (sub-pixel) not left/top (whole px); tags[0] sits above the beacon, clear of T002-T004
  function placeTags() {
    const b = { w: canvas.clientWidth, h: canvas.clientHeight, x: canvas.offsetLeft, y: canvas.offsetTop };
    for (const [el, anchor, ox, oy, base] of tagAnchors) {
      if (!el) continue;
      v.copy(anchor).applyMatrix4(world.matrixWorld).project(camera);
      el.style.transform = `translate3d(${b.x + (v.x * 0.5 + 0.5) * b.w + ox}px, ${b.y + (-v.y * 0.5 + 0.5) * b.h + oy}px, 0) ${base} rotate(0.02deg)`;   // the tiny rotation stops Chrome snapping the layer to whole pixels
    }
  }
  const tip = document.createElement("div");
  tip.className = "radar-tip";
  tip.hidden = true;
  screen.append(tip);

  // ---------- camera fit + drag (no wheel, no touch-drag: page scroll stays free) ----------
  let pitch = 0.42, yaw = 0, tPitch = 0.42, tYaw = 0, dist = 2;
  const REST_PITCH = 0.42;
  const v = new THREE.Vector3();
  function placeCamera() {
    camera.position.set(0, -dist * Math.sin(pitch), dist * Math.cos(pitch));
    camera.lookAt(0, 0, 0);
    world.rotation.z = yaw;
  }
  function fit() {
    const w = canvas.clientWidth, h = canvas.clientHeight;
    const fx = screen.clientWidth / w, fy = screen.clientHeight / h;   // .screen area inside the bleeding canvas
    renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
    renderer.setSize(w, h, false);
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
    // smallest distance at which the plane at rest still fits, slightly cropped so the soft edge leaves the frame
    const save = [pitch, yaw];
    pitch = REST_PITCH; yaw = 0;
    let lo = 0.5, hi = 6;
    for (let i = 0; i < 30; i++) {
      dist = (lo + hi) / 2;
      placeCamera(); camera.updateMatrixWorld();
      let m = 0;
      for (const [cx, cy] of [[-W / 2, 0.5], [W / 2, 0.5], [-W / 2, -0.5], [W / 2, -0.5]]) {
        v.set(cx, cy, 0).project(camera);
        m = Math.max(m, Math.abs(v.x) / fx, Math.abs(v.y) / fy);
      }
      m > 1.04 ? (lo = dist) : (hi = dist);
    }
    [pitch, yaw] = save;
    placeCamera();
    dirty = true;
    if (typeof kick === "function") kick();
  }

  let lastPointerType = "mouse";
  let drag = null, dirty = true, hovered = null;
  const ray = new THREE.Raycaster(), ndc = new THREE.Vector2();
  function pick(e) {
    const b = canvas.getBoundingClientRect();
    ndc.set(((e.clientX - b.left) / b.width) * 2 - 1, -((e.clientY - b.top) / b.height) * 2 + 1);
    ray.setFromCamera(ndc, camera);
    return ray.intersectObjects(pickables)[0]?.object || null;
  }
  function showTip(obj, e) {
    if (!obj) { tip.hidden = true; canvas.style.cursor = drag ? "grabbing" : "grab"; return; }
    const { id, len, cls } = obj.userData;
    tip.innerHTML = `<b>${id}</b> · ~${len} m<br><span>${LABEL[cls]}</span>`;
    tip.dataset.cls = cls;
    const b = screen.getBoundingClientRect();
    tip.style.left = `${e.clientX - b.left + 14}px`;
    tip.style.top = `${e.clientY - b.top + 14}px`;
    tip.hidden = false;
    canvas.style.cursor = cls === "suspect" ? "pointer" : "grab";
  }
  canvas.addEventListener("pointerdown", e => {
    lastPointerType = e.pointerType;
    if (e.pointerType === "touch") return;
    drag = { x: e.clientX, y: e.clientY, yaw: tYaw, pitch: tPitch, moved: false };
    canvas.setPointerCapture(e.pointerId);
  });
  canvas.addEventListener("pointermove", e => {
    if (drag) {
      const dx = e.clientX - drag.x, dy = e.clientY - drag.y;
      if (Math.abs(dx) + Math.abs(dy) > 3) drag.moved = true;
      tYaw = THREE.MathUtils.clamp(drag.yaw + dx * 0.004, -0.45, 0.45);
      tPitch = THREE.MathUtils.clamp(drag.pitch - dy * 0.004, 0.15, 0.95);
      tip.hidden = true;
      dirty = true;
      return;
    }
    hovered = pick(e);
    showTip(hovered, e);
  });
  const endDrag = e => {
    if (!drag) return;
    const wasClick = !drag.moved;
    drag = null;
    if (wasClick) click(e);
  };
  canvas.addEventListener("pointerup", endDrag);
  canvas.addEventListener("pointercancel", () => (drag = null));
  canvas.addEventListener("pointerleave", () => { if (!drag) tip.hidden = true; });
  function click(e) {
    const obj = pick(e);
    if (obj?.userData.cls === "suspect") location.href = "demo/vessels/9009995.html";
    else if (obj) showTip(obj, e);
  }
  // touch: a tap shows the tooltip (or opens the report); swipes scroll the page as usual
  // (older WebKit fires a plain MouseEvent for click, so use the type recorded at pointerdown)
  canvas.addEventListener("click", e => { if (lastPointerType === "touch") click(e); });
  canvas.addEventListener("dblclick", () => { tYaw = 0; tPitch = REST_PITCH; dirty = true; kick(); });

  // ---------- loop (paused off-screen and in background tabs) ----------
  let visible = true, last = performance.now(), sweep = 1.2, t = 0;
  let running = false, lost = false;
  const kick = () => { if (!running && !lost) { running = true; last = performance.now(); requestAnimationFrame(frame); } };
  new IntersectionObserver(([e]) => { visible = e.isIntersecting; if (visible) kick(); })
    .observe(screen);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) kick(); });
  new ResizeObserver(fit).observe(screen);

  const TWO_PI = Math.PI * 2;
  function frame(now) {
    if (lost) { running = false; return; }
    const dt = THREE.MathUtils.clamp((now - last) / 1000, 0, 0.05);   // rAF time can precede performance.now()
    last = now;
    if (!reduced) { t += dt; sweep = (sweep + dt * 0.9) % TWO_PI; }
    uniforms.uSweep.value = sweep;

    // idle drift when nobody is dragging; damped follow of the drag target
    const driftYaw = reduced || drag ? 0 : Math.sin(t * 0.15) * 0.06;
    yaw += (tYaw + driftYaw - yaw) * 0.08;
    pitch += (tPitch - pitch) * 0.08;
    placeCamera();

    // a target pings when the beam passes it
    for (const p of pings) {
      const delta = ((sweep - p.ang) % TWO_PI + TWO_PI) % TWO_PI;
      const k = reduced ? 0 : Math.exp(-delta * 1.6);
      p.ping.scale.setScalar(1 + (1 - k) * 2.2);
      p.ping.material.opacity = k * 0.8;
    }
    const pulse = reduced ? 0.5 : (t * 0.6) % 1;
    halo.scale.setScalar(0.6 + pulse * 1.1);
    halo.material.opacity = 0.7 * (1 - pulse);
    beacon.position.z = 0.16 + (reduced ? 0 : Math.sin(t * 2) * 0.006);
    const run = reduced ? 1 : Math.min(((t * 0.35) % 1.4) / 1, 1);
    runner.position.lerpVectors(AIS_OFF, sus, run).setZ(0.004);
    runner.visible = run < 1;

    renderer.render(scene, camera);
    placeTags();

    dirty = false;
    const settling = Math.abs(tYaw - yaw) + Math.abs(tPitch - pitch) > 1e-4;
    if (visible && !document.hidden && (!reduced || settling || dirty)) requestAnimationFrame(frame);
    else running = false;
  }

  canvas.addEventListener("webglcontextlost", e => {
    e.preventDefault();
    lost = true;
    screen.classList.remove("gl");
    tags.forEach((el, i) => tagStyles[i] == null ? el.removeAttribute("style") : el.setAttribute("style", tagStyles[i]));
    tip.hidden = true;
    giveUp("WebGL context lost");
  });

  // first frame fully ready before anything is shown: shaders compiled, one frame drawn, labels placed.
  // Works the same if the 8 s fallback already showed: the canvas then fades in over it.
  fit();
  placeCamera();
  renderer.compile(scene, camera);
  renderer.render(scene, camera);
  for (const [el] of tagAnchors) if (el) { el.style.left = "0"; el.style.top = "0"; }   // drop the static % position; it comes from transform
  placeTags();
  clearTimeout(window.radarFallbackTimer);
  screen.classList.add("gl");
  kick();
  // reduced motion: re-render on drag/resize only; follow the OS setting live
  canvas.addEventListener("pointermove", () => { if (reduced && drag) kick(); });
  motionQuery.addEventListener("change", () => { reduced = motionQuery.matches; dirty = true; kick(); });
  // moving the window to another screen or zooming changes devicePixelRatio without resizing .screen
  const watchDpr = () => matchMedia(`(resolution: ${devicePixelRatio}dppx)`).addEventListener("change", () => { fit(); watchDpr(); }, { once: true });
  watchDpr();
}
