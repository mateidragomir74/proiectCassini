// Wiring for the 3D audit page. mountMap3d() owns loading, the scene, the legend, the story bar and the notices inside `host`;
// fillShell() is the harness helper that fills the header and the alert card from the same loaded data.
import { listPasses, getLayers, getGround, getJSON, DEMO, getPbVessels, mergePbIntoLayers, listAllAlerts, alertTitle, listVessels, getVessel, pickPassForVessel } from "./data.js?v=20261129e";
import { buildStory, StoryPlayer } from "./story.js?v=20261129e";
import { createPanel, el } from "./panel.js?v=20261129e";

const LEGEND = [
  ["radar", "Radar image", "#6b7c90"], ["targets", "Radar targets", "#2fbf62"], ["ais", "AIS positions", "#3cc8e8"],
  ["links", "Suspect links", "#f08a24"], ["infra", "Infrastructure", "#8a5cd6"], ["zones", "GNSS interference", "#7b3fc4"],
];
// copied verbatim from the legend note of public/app.js
const LEGEND_NOTE = "green = matched to AIS · red = dark · orange = dark + suspect vessel · cyan dot = AIS · magenta square = AIS, no radar return · " +
  "orange hollow square = AIS position the radar contradicts (spoofing)";

const SVG = {
  prev: '<path d="M6 5v14M19 5l-9 7 9 7z" fill="currentColor" stroke="currentColor" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>',
  next: '<path d="M18 5v14M5 5l9 7-9 7z" fill="currentColor" stroke="currentColor" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>',
  play: '<path d="M7 4.5v15l12-7.5z" fill="currentColor"/>',
  pause: '<path d="M7 4.5h3.6v15H7zM13.4 4.5H17v15h-3.6z" fill="currentColor"/>',
  replay: '<path d="M4.5 12a7.5 7.5 0 1 0 2.4-5.5M4.5 4.5v4.2h4.2" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>',
};
function iconButton(cls, label, icon) {
  const b = el("button", "m3d-btn " + cls); b.type = "button"; b.setAttribute("aria-label", label); b.title = label;
  b.innerHTML = '<svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true">' + SVG[icon] + "</svg>";
  return b;
}
const setIcon = (b, icon) => { b.querySelector("svg").innerHTML = SVG[icon]; };

function buildChrome(host) {
  const legend = el("div", "m3d-legend");
  legend.setAttribute("role", "group"); legend.setAttribute("aria-label", "Legend");
  const keys = el("div", "keys");
  const keyBtns = {};
  for (const [k, name, color] of LEGEND) {
    const row = el("button", "key"); row.type = "button"; row.setAttribute("aria-pressed", "true"); row.dataset.layer = k;
    const dot = el("i"); dot.style.setProperty("--c", color);
    row.append(dot, document.createTextNode(name)); keys.append(row); keyBtns[k] = row;
  }
  const more = el("button", "m3d-more", "What do the colours mean?"); more.type = "button"; more.setAttribute("aria-expanded", "false");
  const note = el("p", "note", LEGEND_NOTE); note.id = "m3d-legend-note"; note.hidden = true; more.setAttribute("aria-controls", note.id);
  more.addEventListener("click", () => { note.hidden = !note.hidden; more.setAttribute("aria-expanded", String(!note.hidden)); });
  legend.append(keys, more, note);
  const reset = el("button", "m3d-reset", "Reset view"); reset.type = "button";
  reset.title = "Back to the overview. Drag to orbit, scroll to zoom, right-drag to pan.";
  const tools = el("div", "m3d-tools"); tools.append(reset);

  const bar = el("section", "m3d-story"); bar.setAttribute("aria-label", "Story of this alert");
  const caption = el("p", "cap"); caption.setAttribute("aria-live", "polite");
  const points = el("span", "pts");
  const scoreBox = el("div", "scorebox"); scoreBox.setAttribute("role", "status");
  const scoreLbl = el("span", "lbl", "score"), score = el("span", "num", "0"), level = el("span", "lvl");
  scoreBox.append(scoreLbl, score, level);
  const top = el("div", "top"); top.append(caption, points, scoreBox);
  const dots = el("div", "dots"); dots.setAttribute("role", "group"); dots.setAttribute("aria-label", "Steps");
  const prev = iconButton("prev", "Previous step", "prev"), next = iconButton("next", "Next step", "next");
  const play = iconButton("play", "Pause story", "pause"), replay = iconButton("replay", "Replay story", "replay");
  const btns = el("div", "btns"); btns.append(prev, play, next, replay);
  const bottom = el("div", "bottom"); bottom.append(dots, btns);
  bar.append(top, bottom);
  host.append(legend, tools, bar);
  return { keyBtns, reset, legend, tools, bar, caption, points, score, level, scoreBox, dots, prev, next, play, replay };
}

const STEP_MS = { pass: 4500, ais_gap: 6500, sar_gap_confirmation: 7500, verdict: 4000 };
const KM = 111.32;

// where the camera goes for a step: the step's frame, else its focus (about 20 km across), else the overview
function cameraFor(step) {
  const around = ([lon, lat], km) => { const dLat = km / KM, dLon = km / (KM * Math.cos(lat * Math.PI / 180)); return [[lon - dLon, lat - dLat], [lon + dLon, lat + dLat]]; };
  if (!step || step.kind === "verdict") return "overview";
  if (step.frame?.length) {
    const pts = [...step.frame], r = step.data?.reachKm;
    if (typeof r === "number" && step.data?.link) {     // keep the east and north limits of the reach ring in view
      const [lon, lat] = step.data.link.from;
      pts.push([lon + r / (KM * Math.cos(lat * Math.PI / 180)), lat], [lon, lat + r / KM]);
    }
    return { points: pts };
  }
  if (step.focus) return { points: around(step.focus, 12) };
  return "overview";
}

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const fmtTime = (iso) => { const d = new Date(iso); return isNaN(d) ? String(iso) : d.toISOString().slice(0, 16).replace("T", " ") + " UTC"; };
const dayMonth = (iso) => { const d = new Date(iso); return isNaN(d) ? "" : d.getUTCDate() + " " + MONTHS[d.getUTCMonth()]; };
function passInfo(pass, nSpoof) {
  const c = pass.counts || {};
  return (pass.orbit || "") + " · " + (c.targets || 0) + " radar targets, " + Math.max(0, (c.dark || 0) - (nSpoof || 0)) + " dark, " + (c.suspect || 0) + " suspect" +
    (nSpoof ? ", " + nSpoof + " spoofed position" : "");
}

export async function mountMap3d(host, { motion, fail = "", onNotice = () => {}, root = document, panelHost, vessel = "", alertKey = "" } = {}) {
  const reduced = motion === "reduce" || (typeof matchMedia === "function" && matchMedia("(prefers-reduced-motion: reduce)").matches);
  const $ = (s) => root.querySelector(s);
  const ui = buildChrome(host);
  const out = { scene: null, panel: null, cur: null, alerts: [], vessels: [], player: null, steps: null, renderNow() {}, jump() {}, replay() {}, select() {}, showPass() {}, selectVessel() {}, notice: "", ui };

  // ----- data: passes, layers of every pass, the database cases -----
  // one retry for every data file: a request that lands during a deploy can fail once
  const retry = (fn) => fn().catch(() => new Promise((r) => setTimeout(r, 900)).then(fn));
  // scene.js pulls in three.js: load it on the side, so a blocked or broken copy only turns the 3D view off
  let sceneMod = null, sceneErr = null;
  const sceneLoad = fail === "gl" ? Promise.resolve() : import("./scene.js?v=20261129e").then((m) => { sceneMod = m; }, (e) => { sceneErr = e; });
  const [allPasses, index, infra, pbCases] = await Promise.all([retry(listPasses), retry(() => getJSON("vessels.json")).catch(() => []), retry(() => getJSON("infrastructure.geojson")).catch(() => null), getPbVessels()]);
  const pbOk = pbCases.length > 0;
  const layersByScene = {};
  const missing = [];
  await Promise.all(allPasses.map(async (p) => {
    try { layersByScene[p.scene] = mergePbIntoLayers(p.scene, await retry(() => getLayers(p.scene)), pbCases); }
    catch (err) { console.warn("pass skipped:", p.scene, err); missing.push(p); }
  }));
  const passes = allPasses.filter((p) => layersByScene[p.scene]);
  if (!passes.length) throw new Error("No radar pass data could be loaded.");
  const passOf = new Map(passes.map((p) => [p.scene, p]));
  const entries = listAllAlerts(passes, layersByScene).map((a) => ({ key: a.key, alert: a, pass: passOf.get(a.scene), title: alertTitle(a, layersByScene[a.scene]), when: a.acquired }));
  const vessels = listVessels(index, pbCases);
  Object.assign(out, { alerts: entries, vessels, passes });

  const problems = [];
  if (!pbOk) problems.push("The vessel database could not be reached. Showing the demo files only.");
  if (missing.length) problems.push(missing.length + " radar pass" + (missing.length > 1 ? "es" : "") + " could not be loaded. Reload the page to try again.");

  const ground = fail === "ground" ? null : await getGround().catch(() => null);
  await sceneLoad;
  const tex = (url, o) => (sceneMod ? sceneMod.loadTexture(url, o) : Promise.reject(new Error("no scene"))).catch(() => null);
  const [groundTex, maskTex] = ground
    ? await Promise.all([tex(DEMO + "ground/" + ground.image), tex(DEMO + "ground/" + ground.mask, { linear: true })])
    : [null, null];
  if (!ground || !groundTex) problems.push("The ground map failed to load; markers are drawn on a plain dark ground.");
  const radarCache = new Map();
  const radarFor = (p) => {
    if (fail === "radar") return Promise.resolve(null);
    if (!radarCache.has(p.scene)) radarCache.set(p.scene, tex(DEMO + p.overlay));
    return radarCache.get(p.scene);
  };

  let scene = null, panel = null;
  const flush = () => { out.notice = problems.join(" "); if (panel) panel.setNotice(out.notice); onNotice(out.notice); };
  // any WebGL failure (context, texture upload, first render) ends here: drop the 3D parts, keep the panel working
  function noGl(err) {
    console.warn("3D view off:", err);
    const had = scene; scene = null; out.scene = null;
    try { had && had.dispose(); } catch { /* already broken */ }
    host.querySelectorAll(".m3d-canvas, .m3d-labels, .m3d-nogl").forEach((n) => n.remove());
    for (const k of ["legend", "tools", "bar"]) ui[k].remove();
    const n = el("div", "m3d-nogl"); n.setAttribute("role", "alert");
    n.append(document.createTextNode("This view needs WebGL. "));
    const a = el("a", null, "Open the classic map."); a.href = "classic.html"; n.append(a);
    host.append(n);
    problems.push("The 3D view needs WebGL. The alerts and the vessel lookup still work.");
    flush();
  }
  try {
    if (!sceneMod) throw sceneErr || new Error("WebGL disabled by ?fail=gl");
    scene = sceneMod.createScene(host, { ground: groundTex ? ground : null, groundTexture: groundTex, maskTexture: maskTex, reducedMotion: reduced, failGl: fail === "gl", onError: noGl });
  } catch (err) { noGl(err); }
  out.scene = scene;
  const sc = (name, ...args) => {
    if (!scene || typeof scene[name] !== "function") return undefined;
    try { return scene[name](...args); } catch (err) { noGl(err); return undefined; }
  };

  panel = createPanel(panelHost, {
    onSelectAlert: (e) => showPass(e.pass.scene, e),
    onSelectVessel: (v) => selectVessel(v),
    onSignal: (s, v, d) => onSignal(s, v, d),
    onPlay: (v) => { const e = alertOf(v); if (e) showPass(e.pass.scene, e); },
  });
  out.panel = panel;
  panel.setAlerts(entries); panel.setVessels(vessels);
  flush();

  // ----- layer switches -----
  const layerState = { radar: true, targets: true, ais: true, links: true, infra: true, zones: true };
  for (const [k, b] of Object.entries(ui.keyBtns)) {
    if (k === "infra" && !infra) b.disabled = true;
    b.addEventListener("click", () => {
      layerState[k] = !layerState[k];
      b.setAttribute("aria-pressed", String(layerState[k]));
      sc("setLayers", { ...layerState }); sc("render");
    });
  }

  // keep the overview clear of the legend (top) and the story bar (bottom)
  const syncInsets = () => {
    if (!scene) return;
    const h = host.getBoundingClientRect(), l = ui.legend.getBoundingClientRect(), tl = ui.tools.getBoundingClientRect(), b = ui.bar.getBoundingClientRect();
    sc("setInsets", {
      top: Math.max(l.bottom, tl.bottom) - h.top + 12,
      bottom: ui.bar.hidden ? 20 : h.bottom - b.top + 12,
      side: 20,
    });
  };
  if (scene) {
    ui.reset.addEventListener("click", () => sc("resetView"));
    new ResizeObserver(syncInsets).observe(host);
    new ResizeObserver(syncInsets).observe(ui.bar);
  }

  // ----- story bar -----
  let story = null, lk = "", shownIdx = -1, shown = 0, target = 0, dotEls = [];
  const msOf = (step) => STEP_MS[step.kind] || 5500;

  function paintBar(snap, dt) {
    if (!story) return;
    const { player, steps, alert, last } = story;
    const i = player.index, st = steps[i];
    if (i !== shownIdx) {
      shownIdx = i;
      ui.caption.textContent = st.caption;
      ui.points.textContent = st.points ? "(" + (st.points > 0 ? "+" : "") + st.points + ")" : "";
      ui.points.hidden = !st.points;
      dotEls.forEach((d, k) => { d.classList.toggle("done", k < i); d.classList.toggle("on", k === i); if (k === i) d.setAttribute("aria-current", "step"); else d.removeAttribute("aria-current"); });
      ui.bar.classList.toggle("verdict", i === last);
      ui.bar.dataset.level = alert.level || "";
      ui.level.textContent = i === last ? String(alert.level || "").toUpperCase() : "";
      target = st.scoreAfter;
    }
    if (snap || reduced) shown = target; else shown += (target - shown) * (1 - Math.exp(-dt / 160));
    if (Math.abs(target - shown) < 0.5) shown = target;
    const txt = String(Math.round(shown)); if (ui.score.textContent !== txt) ui.score.textContent = txt;
    const done = i === last && player.t >= 1 && !player.playing;
    const label = player.playing ? "Pause story" : done ? "Replay story" : "Play story";
    if (ui.play.getAttribute("aria-label") !== label) { ui.play.setAttribute("aria-label", label); ui.play.title = label; setIcon(ui.play, player.playing ? "pause" : "play"); }
    ui.prev.disabled = i === 0; ui.next.disabled = i === last;
  }
  function sync(dt = 0, snap = false) {
    if (!story) return;
    const key = story.player.index + ":" + story.player.t;
    if (key !== lk) { lk = key; sc("showStory", story.steps, story.player.index, story.player.t); }
    paintBar(snap, dt);
  }
  function manual(fn) { if (!story) return; const was = story.player.playing; fn(); if (!was) story.player.t = 1; sync(0); }
  ui.prev.addEventListener("click", () => manual(() => story.player.prev()));
  ui.next.addEventListener("click", () => manual(() => story.player.next()));
  ui.play.addEventListener("click", () => {
    if (!story) return;
    const p = story.player;
    if (p.playing) p.pause(); else if (p.index === story.last && p.t >= 1) p.replay(); else p.play();
    sync(0);
  });
  ui.replay.addEventListener("click", () => { story?.player.replay(); sync(0); });
  out.replay = () => { story?.player.replay(); sync(0); };
  if (scene) {
    sc("onFrame", (dt) => { if (story) { story.player.tick(dt); sync(dt); } });
    sc("onUserCamera", () => { story?.player.pause(); sync(0); });
  }
  out.renderNow = () => { sync(0); sc("render"); };
  out.jump = (i, t = 1) => {
    if (!story) return;
    story.player.pause(); story.player.goto(i); story.player.t = t; sc("flyTo", cameraFor(story.steps[i]), { cut: true });
    lk = ""; sync(0, true); sc("render");
  };

  function setStory(entry, layers, pass) {
    story = null; lk = ""; shownIdx = -1; out.steps = null; out.player = null;
    const steps = entry ? buildStory(pass, layers, entry.alert, infra) : null;
    if (!steps) { ui.bar.hidden = true; syncInsets(); sc("showStory", null, 0, 1); return; }
    const last = steps.length - 1;
    const player = new StoryPlayer(steps, { stepMs: msOf(steps[0]), onStep: (i, step) => { player.stepMs = msOf(step); sc("flyTo", cameraFor(step)); } });
    story = { steps, player, alert: entry.alert, last };
    out.steps = steps; out.player = player;
    dotEls = steps.map((s, i) => {
      const d = el("button", "dot"); d.type = "button"; d.setAttribute("aria-label", "Step " + (i + 1) + " of " + steps.length + ": " + s.caption);
      d.addEventListener("click", () => manual(() => player.goto(i)));
      return d;
    });
    ui.dots.replaceChildren(...dotEls);
    ui.bar.hidden = false; syncInsets();
    if (reduced) { player.goto(last); player.t = 1; sc("flyTo", cameraFor(steps[last]), { cut: true }); sync(0, true); }
    else { player.replay(); sync(0, true); }
  }

  // ----- showing a pass -----
  const passSelect = $("#pass-select");
  for (const p of passes) { const o = el("option", null, fmtTime(p.acquired)); o.value = p.scene; passSelect.append(o); }
  let token = 0, shownVessel = null, vesselDetail = null;

  async function showPass(sceneId, entry = null) {
    const my = ++token;
    const layers = layersByScene[sceneId], pass = passOf.get(sceneId);
    if (!layers || !pass) return;
    const radar = await radarFor(pass);
    if (my !== token) return;
    if (!radar && fail !== "radar" && !problems.some((p) => p.startsWith("The radar"))) { problems.push("The radar image failed to load; markers are shown without it."); flush(); }
    out.cur = { scene: sceneId, pass, layers, entry };
    if (scene) {
      sc("setPass", pass, layers, infra, radar);
      sc("setLayers", { ...layerState }); sc("setRadarDim", false); sc("clearPin"); sc("highlight", null);
    }
    $("#mode-badge").textContent = pass.mode_label;
    $("#mode-badge").className = "badge " + (pass.ais_source === "synthetic" ? "sim" : pass.ais_source === "recorded" ? "real" : "none");
    $("#pass-info").textContent = passInfo(pass, (layers.cases || []).length);
    passSelect.value = sceneId;
    setStory(entry, layers, pass);
    panel.setActivePass(sceneId); panel.setActiveAlert(entry ? entry.key : null);
    if (!entry) sc("flyTo", "overview", { cut: true });
    if (shownVessel) { paintVessel(); highlightFor(shownVessel.v, shownVessel.d); }
    sc("render");
  }
  out.showPass = showPass;
  out.select = (e) => showPass(e.pass.scene, e);
  passSelect.addEventListener("change", () => showPass(passSelect.value, null));

  // ----- vessel lookup -----
  const alertOf = (v) => {
    const sceneId = out.cur && out.cur.scene;
    return entries.find((e) => e.pass.scene === sceneId && (v.source === "pb" ? e.alert.pb && e.alert.pb.id === v.pb.id : String(e.alert.mmsi) === String(v.mmsi)));
  };
  function highlightFor(v, d) {
    const ev = d.sar_evidence && d.sar_evidence.contradicted_by;
    const mmsi = d.mmsi || v.mmsi;
    const link = ((out.cur && out.cur.layers.links) || []).find((l) => String(l.mmsi) === String(mmsi));
    sc("highlight", { mmsi, targetId: (ev && ev.target) || (link && link.target) || undefined });
  }
  function paintVessel() {
    if (!shownVessel) return;
    const box = panelHost.querySelector(".mp-detail"), top = box ? box.scrollTop : 0;
    const { v, d } = shownVessel;
    const p = out.cur && out.cur.pass;
    panel.showVessel(v, d, { hasStory: !!alertOf(v), passLabel: p ? dayMonth(p.acquired) + " pass" : undefined });
    if (box) box.scrollTop = top;
  }
  async function selectVessel(v) {
    shownVessel = null; panel.setActiveVessel(v.imo);
    let d;
    try { d = v.source === "pb" ? v.pb : await getVessel(v.imo); } catch { panel.showVesselError(); return; }
    shownVessel = { v, d };
    const picked = pickPassForVessel(v.source === "pb" ? v : d, passes);
    const s = picked && layersByScene[picked] ? picked : null;
    if (s && s !== (out.cur && out.cur.scene)) await showPass(s, null);
    else if (out.cur && out.cur.entry) await showPass(out.cur.scene, null);
    if (!shownVessel || shownVessel.v !== v) return;
    paintVessel(); highlightFor(v, d); sc("render");
  }
  out.selectVessel = selectVessel;
  async function onSignal(s, v, d) {
    const known = s.sentinel1_scene_id && passOf.has(s.sentinel1_scene_id);
    if (known) { await showPass(s.sentinel1_scene_id, null); return; }
    const pos = s.location || s.last_position;
    if (Array.isArray(pos) && pos.length >= 2) {
      sc("setRadarDim", true); sc("showPin", pos[1], pos[0], s.timestamp_utc ? fmtTime(s.timestamp_utc).slice(5) : "position");
      sc("flyTo", { points: [[pos[1] - 0.1, pos[0] - 0.06], [pos[1] + 0.1, pos[0] + 0.06]] }); sc("render");
    }
  }

  // ----- open -----
  const wantVessel = vessel && vessels.find((v) => String(v.imo) === vessel || String(v.mmsi) === vessel);
  const wantAlert = alertKey && entries.find((e) => e.key === alertKey || e.alert.id === alertKey || (e.alert.pb && e.alert.pb.id === alertKey));
  if (wantVessel) {
    panel.showTab("vessels");
    await showPass(entries[0] ? entries[0].pass.scene : passes[0].scene, null);
    await selectVessel(wantVessel);
  } else {
    const first = wantAlert || entries[0];
    if (first) await showPass(first.pass.scene, first); else await showPass(passes[0].scene, null);
  }
  sc("render");
  return out;
}
