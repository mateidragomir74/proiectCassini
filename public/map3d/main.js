// Wiring for the 3D audit page. mountMap3d() owns loading, the scene, the legend, the story bar and the notices inside `host`;
// fillShell() is the harness helper that fills the header and the alert card from the same loaded data.
import { listPasses, getLayers, getGround, getJSON, DEMO } from "./data.js";
import { createScene, loadTexture } from "./scene.js";
import { buildStory, StoryPlayer } from "./story.js";

const LEGEND = [
  ["Radar image", "#6b7c90"], ["Radar targets", "#2fbf62"], ["AIS positions", "#3cc8e8"],
  ["Suspect links", "#f08a24"], ["Infrastructure", "#8a5cd6"], ["GNSS interference", "#7b3fc4"],
];
// copied verbatim from the legend note of public/app.js
const LEGEND_NOTE = "green = matched to AIS · red = dark · orange = dark + suspect vessel · cyan dot = AIS · magenta square = AIS, no radar return · " +
  "orange hollow square = AIS position the radar contradicts (spoofing)";

function el(tag, cls, text) { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; }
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
  for (const [name, color] of LEGEND) {
    const row = el("div", "key"); const dot = el("i"); dot.style.background = color;
    row.append(dot, document.createTextNode(name)); keys.append(row);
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
  return { reset, legend, tools, bar, caption, points, score, level, scoreBox, dots, prev, next, play, replay };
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

export async function mountMap3d(host, { passScene, alertId, motion, fail = "", onNotice = () => {} } = {}) {
  const reduced = motion === "reduce" || (typeof matchMedia === "function" && matchMedia("(prefers-reduced-motion: reduce)").matches);
  const ui = buildChrome(host);
  const out = { scene: null, player: null, steps: null, renderNow() {}, jump() {}, replay() {}, pass: null, layers: null, alert: null, notice: "", ui };

  const passes = await listPasses();
  const pass = passes.find((p) => p.scene === passScene) || passes[0];
  const layers = await getLayers(pass.scene);
  const alert = (layers.alerts || []).find((a) => a.id === alertId) || [...(layers.alerts || [])].sort((a, b) => b.score - a.score)[0] || null;
  Object.assign(out, { pass, layers, alert });
  const infra = await getJSON("infrastructure.geojson").catch(() => null);

  const problems = [];
  const ground = fail === "ground" ? null : await getGround().catch(() => null);
  const tex = (url, o) => loadTexture(url, o).catch(() => null);
  const [groundTex, maskTex] = ground
    ? await Promise.all([tex(DEMO + "ground/" + ground.image), tex(DEMO + "ground/" + ground.mask, { linear: true })])
    : [null, null];
  if (!ground || !groundTex) problems.push("The ground map failed to load; markers are drawn on a plain dark ground.");
  const radarTex = fail === "radar" ? null : await tex(DEMO + pass.overlay);
  if (!radarTex) problems.push("The radar image failed to load; markers are shown without it.");
  out.notice = problems[0] || "";
  if (problems.length) onNotice(problems.length > 1 ? "The ground map and the radar image failed to load; markers are drawn on a plain dark ground." : problems[0]);

  try {
    out.scene = createScene(host, { ground: groundTex ? ground : null, groundTexture: groundTex, maskTexture: maskTex, reducedMotion: reduced, failGl: fail === "gl" });
  } catch (err) {
    console.warn("3D view off:", err);
    for (const k of ["legend", "tools", "bar"]) ui[k].remove();
    const n = el("div", "m3d-nogl"); n.setAttribute("role", "alert");
    n.append(document.createTextNode("This view needs WebGL. "));
    const a = el("a", null, "Open the classic map."); a.href = "app.html"; n.append(a);
    host.append(n);
    return out;
  }
  const scene = out.scene;
  scene.setPass(pass, layers, infra, radarTex);
  ui.reset.addEventListener("click", () => scene.resetView());

  // keep the overview clear of the legend (top) and the story bar (bottom)
  const syncInsets = () => {
    const h = host.getBoundingClientRect(), l = ui.legend.getBoundingClientRect(), tl = ui.tools.getBoundingClientRect(), b = ui.bar.getBoundingClientRect();
    scene.setInsets({
      top: Math.max(l.bottom, tl.bottom) - h.top + 12,
      bottom: ui.bar.hidden ? 20 : h.bottom - b.top + 12,
      side: 20,
    });
  };
  new ResizeObserver(syncInsets).observe(host);
  new ResizeObserver(syncInsets).observe(ui.bar);

  const steps = alert ? buildStory(pass, layers, alert) : null;
  out.steps = steps;
  if (!steps) {
    ui.bar.hidden = true; syncInsets();
    scene.showStory(null, 0, 1);
    out.renderNow = () => scene.render();
    return out;
  }

  const last = steps.length - 1;
  const msOf = (step) => STEP_MS[step.kind] || 5500;
  const player = new StoryPlayer(steps, { stepMs: msOf(steps[0]), onStep: (i, step) => { player.stepMs = msOf(step); scene.flyTo(cameraFor(step)); } });
  out.player = player;
  const level = String(alert.level || "").toUpperCase();

  // ----- story bar -----
  ui.dots.replaceChildren(...steps.map((s, i) => {
    const d = el("button", "dot"); d.type = "button"; d.setAttribute("aria-label", "Step " + (i + 1) + " of " + steps.length + ": " + s.caption);
    d.addEventListener("click", () => manual(() => player.goto(i)));
    return d;
  }));
  const dotEls = [...ui.dots.children];
  let shownIdx = -1, shown = 0, target = 0;
  function paintBar(snap, dt) {
    const i = player.index, st = steps[i];
    if (i !== shownIdx) {
      shownIdx = i;
      ui.caption.textContent = st.caption;
      ui.points.textContent = st.points ? "(" + (st.points > 0 ? "+" : "") + st.points + ")" : "";
      ui.points.hidden = !st.points;
      dotEls.forEach((d, k) => { d.classList.toggle("done", k < i); d.classList.toggle("on", k === i); if (k === i) d.setAttribute("aria-current", "step"); else d.removeAttribute("aria-current"); });
      ui.bar.classList.toggle("verdict", i === last);
      ui.bar.dataset.level = alert.level || "";
      ui.level.textContent = i === last ? level : "";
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
  let lk = "";
  function sync(dt = 0, snap = false) {
    const key = player.index + ":" + player.t;
    if (key !== lk) { lk = key; scene.showStory(steps, player.index, player.t); }
    paintBar(snap, dt);
  }
  // a manual jump while paused shows the finished step
  function manual(fn) { const was = player.playing; fn(); if (!was) player.t = 1; sync(0); }
  ui.prev.addEventListener("click", () => manual(() => player.prev()));
  ui.next.addEventListener("click", () => manual(() => player.next()));
  ui.play.addEventListener("click", () => {
    if (player.playing) player.pause();
    else if (player.index === last && player.t >= 1) player.replay();
    else player.play();
    sync(0);
  });
  ui.replay.addEventListener("click", () => { player.replay(); sync(0); });
  out.replay = () => { player.replay(); sync(0); };

  scene.onFrame((dt) => { player.tick(dt); sync(dt); });
  scene.onUserCamera(() => { player.pause(); sync(0); });
  out.renderNow = () => { sync(0); scene.render(); };
  // check helper: show step i at progress t with the camera already there
  out.jump = (i, t = 1) => {
    player.pause(); player.goto(i); player.t = t; scene.flyTo(cameraFor(steps[i]), { cut: true });
    lk = ""; sync(0, true); scene.render();
  };
  syncInsets();

  if (reduced) { player.goto(last); player.t = 1; scene.flyTo(cameraFor(steps[last]), { cut: true }); sync(0, true); }
  else { player.replay(); sync(0, true); }
  scene.render();
  return out;
}

const fmtTime = (iso) => { const d = new Date(iso); return isNaN(d) ? String(iso) : d.toISOString().slice(0, 16).replace("T", " ") + " UTC"; };

// header + alert card, same content as setBadge() and renderAlerts() in app.js
export function fillShell(root, result) {
  const { pass, alert } = result;
  const $ = (s) => root.querySelector(s);
  const c = pass.counts || {};
  $("#pass-label").textContent = fmtTime(pass.acquired);
  const badge = $("#mode-badge");
  badge.textContent = pass.mode_label;
  badge.className = "badge " + (pass.ais_source === "synthetic" ? "sim" : pass.ais_source === "recorded" ? "real" : "none");
  $("#pass-info").textContent = (pass.orbit || "") + " · " + (c.targets || 0) + " radar targets, " + (c.dark || 0) + " dark, " + (c.suspect || 0) + " suspect";
  const body = $("#tab-alerts");
  const ac = $("#alert-count"); ac.textContent = alert ? 1 : "";
  body.replaceChildren();
  if (!alert) { body.append(el("div", "empty", "No alerts for this pass. Alerts appear once the scoring step has run for it.")); return; }
  const level = alert.level || "low";
  const card = el("div", "card " + level);
  const head = el("div", "card-head");
  const name = el("button", "card-name card-btn", alert.name || "Unknown"); name.type = "button";
  name.setAttribute("aria-label", "Replay the story for " + (alert.name || "this alert"));
  name.addEventListener("click", () => result.replay?.());
  head.append(name, el("span", "level", level), el("span", "score", alert.score));
  card.append(head);
  if (alert.injected) card.append(el("span", "tag", alert.data_mode === "SYNTHETIC_AIS" ? "SYNTHETIC" : "INJECTED"));
  const ul = el("ul");
  const lines = Array.isArray(alert.explanation) ? alert.explanation
    : String(alert.explanation || "").replace(/\.\s+(?=[A-Z])/g, ".\u0001").split("\u0001").filter(Boolean);
  lines.forEach((s) => ul.append(el("li", null, s)));
  card.append(ul);
  card.append(el("span", "replay-hint", "Click to replay the story"));
  body.append(card);
}
