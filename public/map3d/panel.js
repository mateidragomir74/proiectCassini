// Left panel of the 3D audit page: alerts of every pass, and the vessel lookup. DOM only, no three.js.
// createPanel(host, { onSelectAlert, onSelectVessel, onSignal, onPlay }) -> panel (see the plan, Unit C).
import { searchVessels as filterVessels } from "./data.js?v=20261129d";

export function el(tag, cls, text) { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; }
const LEVELS = ["critical", "high", "medium", "low"];
const levelOf = (l) => { const s = String(l || "").toLowerCase(); return LEVELS.includes(s) ? s : "low"; };
const words = (s) => String(s || "").replace(/_/g, " ");
const isSynth = (o) => !!(o && (o.synthetic || /synthetic/i.test(String(o.data_mode || ""))));
function fmtTime(iso) {
  if (!iso) return "";
  const d = new Date(iso);
  return isNaN(d) ? String(iso) : d.toISOString().slice(0, 16).replace("T", " ") + " UTC";
}
const REPORT_BASE = new URL("../demo/vessels/", import.meta.url);
const PIN = '<svg viewBox="0 0 16 16" width="14" height="14" aria-hidden="true"><path d="M8 1.5v3M8 11.5v3M1.5 8h3M11.5 8h3" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/><circle cx="8" cy="8" r="2" fill="none" stroke="currentColor" stroke-width="1.5"/></svg>';
const PLAY = '<svg viewBox="0 0 24 24" width="14" height="14" aria-hidden="true"><path d="M7 4.5v15l12-7.5z" fill="currentColor"/></svg>';

function reasonLines(alert) {
  if (Array.isArray(alert.factors) && alert.factors.length) {
    return alert.factors.map((f) => ({ pts: f.points, why: f.why || words(f.type), waived: !!f.waived }));
  }
  const ex = Array.isArray(alert.explanation) ? alert.explanation
    : String(alert.explanation || "").replace(/\.\s+(?=[A-Z])/g, ".\u0001").split("\u0001").filter(Boolean);
  return ex.map((why) => ({ pts: null, why, waived: false }));
}

export function createPanel(host, handlers = {}) {
  const { onSelectAlert, onSelectVessel, onSignal, onPlay } = handlers;
  host.classList.add("m3d-panel");
  host.replaceChildren();

  // ---------- tabs ----------
  const tablist = el("div", "mp-tabs"); tablist.setAttribute("role", "tablist"); tablist.setAttribute("aria-label", "Panel");
  const mkTab = (id, label) => {
    const b = el("button", "mp-tab"); b.type = "button"; b.id = "mp-tab-" + id; b.setAttribute("role", "tab");
    b.setAttribute("aria-controls", "mp-body-" + id); b.dataset.tab = id; b.append(label); return b;
  };
  const countEl = el("span", "mp-count"); countEl.hidden = true;
  const tabAlerts = mkTab("alerts", "Alerts "); tabAlerts.append(countEl);
  const tabVessels = mkTab("vessels", "Vessel lookup");
  tablist.append(tabAlerts, tabVessels);
  const tabs = [tabAlerts, tabVessels];

  const notice = el("div", "mp-notice"); notice.setAttribute("role", "status"); notice.hidden = true;

  const bodyAlerts = el("section", "mp-body mp-alerts"); bodyAlerts.id = "mp-body-alerts"; bodyAlerts.setAttribute("role", "tabpanel"); bodyAlerts.setAttribute("aria-labelledby", tabAlerts.id);
  const bodyVessels = el("section", "mp-body mp-vessels"); bodyVessels.id = "mp-body-vessels"; bodyVessels.setAttribute("role", "tabpanel"); bodyVessels.setAttribute("aria-labelledby", tabVessels.id);
  host.append(tablist, notice, bodyAlerts, bodyVessels);

  function showTab(id, focus) {
    tabs.forEach((t) => {
      const on = t.dataset.tab === id;
      t.setAttribute("aria-selected", String(on)); t.tabIndex = on ? 0 : -1; t.classList.toggle("on", on);
      if (on && focus) t.focus();
    });
    bodyAlerts.hidden = id !== "alerts"; bodyVessels.hidden = id !== "vessels";
  }
  tabs.forEach((t, i) => {
    t.addEventListener("click", () => showTab(t.dataset.tab, false));
    t.addEventListener("keydown", (e) => {
      const n = e.key === "ArrowRight" ? i + 1 : e.key === "ArrowLeft" ? i - 1 : e.key === "Home" ? 0 : e.key === "End" ? tabs.length - 1 : null;
      if (n == null) return;
      e.preventDefault(); showTab(tabs[(n + tabs.length) % tabs.length].dataset.tab, true);
    });
  });

  // ---------- alerts ----------
  let alerts = [], activeKey = null, activeScene = null;
  const cardByKey = new Map();

  function markCards() {
    for (const [key, { btn, entry }] of cardByKey) {
      const sel = key === activeKey;
      btn.classList.toggle("sel", sel);
      if (sel) btn.setAttribute("aria-current", "true"); else btn.removeAttribute("aria-current");
      const inPass = !!activeScene && entry.pass?.scene === activeScene;
      btn.classList.toggle("in-pass", inPass);
      btn.querySelector(".mp-pass-on").hidden = !inPass;
    }
  }

  function renderAlerts() {
    bodyAlerts.replaceChildren(); cardByKey.clear();
    countEl.textContent = alerts.length; countEl.hidden = !alerts.length;
    if (!alerts.length) { bodyAlerts.append(el("p", "mp-empty", "No alerts yet. Alerts appear once the scoring step has run for a pass.")); return; }
    const ul = el("ul", "mp-cards");
    for (const entry of alerts) {
      const a = entry.alert || {};
      const level = levelOf(a.level);
      const li = el("li");
      const btn = el("button", "mp-card " + level); btn.type = "button";
      const top = el("span", "mp-card-top");
      const nm = el("span", "mp-name", entry.title || a.name || "Unknown");
      if (a.injected || isSynth(a)) nm.append(" ", el("span", "mp-tag", isSynth(a) ? "SYNTHETIC" : "INJECTED"));
      top.append(nm, el("span", "mp-score", a.score));
      const meta = el("span", "mp-card-meta");
      const on = el("span", "mp-pass-on", "shown pass"); on.hidden = true;
      meta.append(el("span", "mp-level", level), el("span", "mp-when", fmtTime(entry.when || entry.pass?.acquired)), on);
      btn.append(top, meta);
      const reasons = reasonLines(a);
      if (reasons.length) {
        const rs = el("span", "mp-reasons");
        for (const r of reasons) {
          const row = el("span", "mp-reason" + (r.waived ? " waived" : ""));
          row.append(el("span", "mp-pts", r.waived ? "waived" : r.pts != null ? "+" + r.pts : ""), el("span", "mp-why", r.why));
          rs.append(row);
        }
        btn.append(rs);
      }
      btn.addEventListener("click", () => onSelectAlert?.(entry));
      li.append(btn); ul.append(li);
      cardByKey.set(entry.key ?? a.id, { btn, entry });
    }
    bodyAlerts.append(ul);
    markCards();
  }

  // ---------- vessel lookup ----------
  let vessels = [], query = "", activeImo = null;
  const search = el("input", "mp-search"); search.type = "search"; search.id = "mp-search";
  search.placeholder = "Search IMO, MMSI or vessel name"; search.autocomplete = "off"; search.spellcheck = false;
  search.setAttribute("aria-label", "Search vessels by IMO, MMSI or name"); search.setAttribute("aria-controls", "mp-vlist");
  const status = el("p", "mp-status"); status.setAttribute("role", "status");
  const vtop = el("div", "mp-vtop"); vtop.append(search, status);
  const vlist = el("ul", "mp-vlist"); vlist.id = "mp-vlist"; vlist.setAttribute("aria-label", "Vessels");
  const detail = el("div", "mp-detail"); detail.hidden = true;
  bodyVessels.append(vtop, vlist, detail);

  function setRoving(btn) {
    for (const b of vlist.querySelectorAll(".mp-vrow")) b.tabIndex = b === btn ? 0 : -1;
  }
  function renderVessels() {
    vlist.replaceChildren();
    const shown = filterVessels(vessels, query);
    status.textContent = !vessels.length ? "" : query.trim() ? shown.length + " of " + vessels.length + " vessels" : vessels.length + " vessels";
    if (!vessels.length) { vlist.append(el("li", "mp-empty", "No vessel reports exported yet.")); return; }
    if (!shown.length) { vlist.append(el("li", "mp-empty", "No vessel matches that search. Try the IMO or MMSI number.")); return; }
    for (const v of shown) {
      const li = el("li");
      const btn = el("button", "mp-vrow " + levelOf(v.risk_tier)); btn.type = "button"; btn.dataset.imo = v.imo;
      btn.append(el("span", "mp-vname", v.name || "Unnamed"));
      const sub = el("span", "mp-vsub");
      if (v.risk_score != null) { sub.append("score "); sub.append(el("b", "mp-vscore", v.risk_score)); sub.append(" · "); }
      sub.append("IMO " + (v.imo || "?"));
      btn.append(sub);
      if (String(v.imo) === String(activeImo)) { btn.classList.add("sel"); btn.setAttribute("aria-current", "true"); }
      btn.addEventListener("click", () => { setRoving(btn); onSelectVessel?.(v); });
      li.append(btn); vlist.append(li);
    }
    setRoving(vlist.querySelector(".mp-vrow.sel") || vlist.querySelector(".mp-vrow"));
  }
  search.addEventListener("input", () => { query = search.value; renderVessels(); });
  search.addEventListener("keydown", (e) => {
    if (e.key !== "ArrowDown") return;
    const t = vlist.querySelector('.mp-vrow[tabindex="0"]') || vlist.querySelector(".mp-vrow");
    if (t) { e.preventDefault(); t.focus(); }
  });
  vlist.addEventListener("keydown", (e) => {
    const rows = [...vlist.querySelectorAll(".mp-vrow")]; const i = rows.indexOf(document.activeElement);
    if (i < 0) return;
    const n = e.key === "ArrowDown" ? i + 1 : e.key === "ArrowUp" ? i - 1 : e.key === "Home" ? 0 : e.key === "End" ? rows.length - 1 : e.key === "PageDown" ? i + 6 : e.key === "PageUp" ? i - 6 : null;
    if (n == null) return;
    e.preventDefault();
    if (n < 0) { search.focus(); return; }
    const t = rows[Math.min(rows.length - 1, n)]; setRoving(t); t.focus();
  });

  function setActiveVessel(imo) {
    activeImo = imo;
    let sel = null;
    for (const b of vlist.querySelectorAll(".mp-vrow")) {
      const on = imo != null && String(b.dataset.imo) === String(imo);
      b.classList.toggle("sel", on);
      if (on) { b.setAttribute("aria-current", "true"); sel = b; } else b.removeAttribute("aria-current");
    }
    if (sel) { setRoving(sel); sel.scrollIntoView({ block: "nearest" }); }
  }

  // ---------- vessel detail ----------
  const note = (cls, text) => el("p", "mp-note " + cls, text);
  const sceneLine = (passLabel) => "Scene: " + (passLabel || "not in any processed radar pass");
  function showVessel(entry, d, opts = {}) {
    d = d || {}; const pb = entry?.source === "pb" || d.source === "pb";
    detail.replaceChildren(); detail.hidden = false; bodyVessels.classList.add("has-detail");
    const level = levelOf(d.risk_tier || d.tier || entry?.risk_tier);
    const score = d.risk_score ?? d.score ?? entry?.risk_score;
    const head = el("div", "mp-dhead " + level);
    head.append(el("h3", "mp-dname", d.name || d.vessel_name || entry?.name || "Unnamed vessel"));
    const sc = el("div", "mp-dscore"); sc.append(el("span", "mp-level", level), el("span", "mp-score big", score ?? ""));
    head.append(sc);
    detail.append(head);

    const idl = ["IMO " + (d.imo || entry?.imo || "?"), "MMSI " + (d.mmsi || entry?.mmsi || "?")];
    if (pb) idl.push((d.vessel_type || "vessel") + (d.declared_length_m ? ", declared " + d.declared_length_m + " m" : ""));
    else if (d.audit_window_days) idl.push("last " + d.audit_window_days + " days");
    if (d.data_mode) idl.push(words(d.data_mode).toLowerCase());
    detail.append(el("p", "mp-id", idl.join(" · ")));

    if (opts.hasStory) {
      const row = el("div", "mp-playrow");
      const b = el("button", "mp-play"); b.type = "button"; b.innerHTML = PLAY; b.append("Play story");
      b.addEventListener("click", () => onPlay?.(entry));
      row.append(b, el("p", "mp-passlabel", sceneLine(opts.passLabel)));
      detail.append(row);
    } else if (opts.passLabel !== undefined) {
      detail.append(el("p", "mp-passlabel solo", sceneLine(opts.passLabel)));
    }

    const cv = d.coverage;
    if (cv && typeof cv === "object") {
      detail.append(note("cov", "Coverage confidence " + (cv.coverage_confidence || "n/a") + ": " + (cv.sentinel1_passes_over_track || 0) +
        " processed Sentinel-1 pass(es) with the vessel present, seen on radar " + (cv.seen_on_radar || 0) + ", AIS silent at pass " + (cv.ais_silent_at_pass || 0) + "."));
    } else if (cv) detail.append(note("cov", "Coverage confidence: " + cv));

    const tl = d.signals || d.timeline || d.events || [];
    const gc = d.gnss_interference_context;
    if (gc && gc.transited_jamming_zone) {
      const np = gc.false_positive_penalties_waived || 0, ns = tl.filter((s) => s && s.waived).length;
      detail.append(note("gnss", "GNSS interference: position anomalies of this vessel fell inside a jamming zone, " + np + " penalt" + (np === 1 ? "y" : "ies") +
        " waived" + (ns ? ", covering " + ns + " signal" + (ns === 1 ? "" : "s") + " struck through below" : "") + "."));
    }
    if (d.finding === "ais_position_contradicted") {
      detail.append(note("spoof", "Position spoofing suspected: the AIS track looks clean, but the radar contradicts the position it broadcasts."));
    }

    const h = el("h4", "mp-h", "Signal timeline"); h.append(el("span", "mp-hcount", tl.length ? String(tl.length) : ""));
    detail.append(h);
    if (!tl.length) detail.append(el("p", "mp-empty", "No findings in the audit window."));
    else {
      const ul = el("ul", "mp-tl");
      for (const s of tl) {
        const li = el("li", s.waived ? "waived" : "");
        const goes = !!(s.sentinel1_scene_id || s.location || s.last_position);
        const inner = goes ? el("button", "mp-sig") : el("div", "mp-sig");
        const text = String(s.explanation || s.text || s.label || s.description || s.why || words(s.type) || "");
        if (goes) { inner.type = "button"; inner.setAttribute("aria-label", "Show on the map: " + text.slice(0, 90)); }
        const t = s.timestamp_utc || s.time || s.when || s.first_time;
        const top = el("span", "mp-sig-top");
        if (t) top.append(el("time", null, fmtTime(t)));
        if (s.type) top.append(el("span", "mp-type", words(s.type)));
        const pts = s.weight ?? s.points;
        inner.append(top, el("span", "mp-sig-text", text), el("span", "mp-pts", s.waived ? "waived" : pts != null ? "+" + pts : ""));
        if (goes) { const pin = el("span", "mp-pin"); pin.innerHTML = PIN; inner.append(pin); inner.addEventListener("click", () => onSignal?.(s, entry, d)); }
        li.append(inner); ul.append(li);
      }
      detail.append(ul);
    }
    if (!pb && (d.imo || entry?.imo)) {
      const a = el("a", "mp-report", "Open printable report");
      a.href = new URL((d.imo || entry.imo) + ".html", REPORT_BASE).href; a.target = "_blank"; a.rel = "noopener";
      detail.append(a);
    }
    detail.scrollTop = 0;
  }
  function showVesselError(text) {
    detail.replaceChildren(); detail.hidden = false; bodyVessels.classList.add("has-detail");
    const p = el("p", "mp-error", text || "The report for this vessel could not be loaded."); p.setAttribute("role", "alert");
    detail.append(p);
  }

  showTab("alerts", false);
  renderAlerts(); renderVessels();

  return {
    setAlerts(list) { alerts = list || []; renderAlerts(); },
    setActiveAlert(key) {
      activeKey = key ?? null; markCards();
      const c = key != null ? cardByKey.get(key) : null;
      if (c && !bodyAlerts.hidden) c.btn.scrollIntoView({ block: "nearest" });
    },
    setActivePass(scene) { activeScene = scene || null; markCards(); },
    setVessels(list) { vessels = list || []; renderVessels(); },
    showVessel, showVesselError, setActiveVessel,
    setNotice(text) { notice.textContent = text || ""; notice.hidden = !text; },
    showTab(id) { showTab(id === "vessels" ? "vessels" : "alerts", false); },
  };
}
