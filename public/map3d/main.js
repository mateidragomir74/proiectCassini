// Wiring for the 3D audit page. mountMap3d() owns loading, the scene, the legend and the notices inside `host`;
// fillShell() is the harness helper that fills the header and the alert card from the same loaded data.
import { listPasses, getLayers, getGround, getJSON, DEMO } from "./data.js";
import { createScene, loadTexture } from "./scene.js";

const LEGEND = [
  ["Radar image", "#6b7c90"], ["Radar targets", "#2fbf62"], ["AIS positions", "#3cc8e8"],
  ["Suspect links", "#f08a24"], ["Infrastructure", "#8a5cd6"], ["GNSS interference", "#7b3fc4"],
];
// copied verbatim from the legend note of public/app.js
const LEGEND_NOTE = "green = matched to AIS · red = dark · orange = dark + suspect vessel · cyan dot = AIS · magenta square = AIS, no radar return · " +
  "orange hollow square = AIS position the radar contradicts (spoofing)";

function el(tag, cls, text) { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; }

function buildChrome(host) {
  const legend = el("div", "m3d-legend");
  legend.setAttribute("role", "group"); legend.setAttribute("aria-label", "Legend");
  for (const [name, color] of LEGEND) {
    const row = el("div", "key"); const dot = el("i"); dot.style.background = color;
    row.append(dot, document.createTextNode(name)); legend.append(row);
  }
  legend.append(el("p", "note", LEGEND_NOTE));
  const reset = el("button", "m3d-reset", "Reset view"); reset.type = "button";
  const hint = el("span", "m3d-hint", "drag to orbit · scroll to zoom · right-drag to pan");
  const tools = el("div", "m3d-tools"); tools.append(reset, hint);
  const slot = el("div", "m3d-story-slot"); slot.id = "story-slot";   // Task 5 puts the story bar here
  host.append(legend, tools, slot);
  return { reset, slot };
}

export async function mountMap3d(host, { passScene, alertId, motion, fail = "", onNotice = () => {} } = {}) {
  const reduced = motion === "reduce" || (typeof matchMedia === "function" && matchMedia("(prefers-reduced-motion: reduce)").matches);
  const { reset } = buildChrome(host);
  const out = { scene: null, player: null, steps: null, renderNow() {}, pass: null, layers: null, alert: null, notice: "" };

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
    host.querySelector(".m3d-legend")?.remove(); host.querySelector(".m3d-tools")?.remove();
    const n = el("div", "m3d-nogl"); n.setAttribute("role", "alert");
    n.append(document.createTextNode("This view needs WebGL. "));
    const a = el("a", null, "Open the classic map."); a.href = "app.html"; n.append(a);
    host.append(n);
    return out;
  }
  const scene = out.scene;
  scene.setPass(pass, layers, infra, radarTex);
  scene.showStory(null, 0, 1);
  reset.addEventListener("click", () => scene.resetView());
  out.renderNow = () => scene.render();
  return out;
}

const fmtTime = (iso) => { const d = new Date(iso); return isNaN(d) ? String(iso) : d.toISOString().slice(0, 16).replace("T", " ") + " UTC"; };

// header + alert card, same content as setBadge() and renderAlerts() in app.js
export function fillShell(root, { pass, alert }) {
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
  head.append(el("span", "card-name", alert.name || "Unknown"), el("span", "level", level), el("span", "score", alert.score));
  card.append(head);
  if (alert.injected) card.append(el("span", "tag", alert.data_mode === "SYNTHETIC_AIS" ? "SYNTHETIC" : "INJECTED"));
  const ul = el("ul");
  const lines = Array.isArray(alert.explanation) ? alert.explanation
    : String(alert.explanation || "").replace(/\.\s+(?=[A-Z])/g, ".\u0001").split("\u0001").filter(Boolean);
  lines.forEach((s) => ul.append(el("li", null, s)));
  card.append(ul);
  body.append(card);
}
