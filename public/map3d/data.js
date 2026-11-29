// Demo data access and plain-text helpers. No browser-only imports at load time.
export const DEMO = "demo/";

export const CLASS_TEXT = {
  matched: "Matched to an AIS vessel",
  dark: "Dark: no AIS vessel for this radar return",
  suspect: "Dark, and a vessel whose AIS went silent could be this target",
  spoofed: "Dark, and the size of a vessel whose AIS puts it elsewhere: likely that vessel's real position",
  fixed: "Fixed structure (platform or recurring return), not a vessel",
  unchecked: "Not cross-referenced (no AIS for this pass)",
};

export async function getJSON(path) {
  const r = await fetch(DEMO + path);
  if (!r.ok) throw new Error(path + " " + r.status);
  return r.json();
}
export const listPasses = () => getJSON("passes.json");
export const getLayers = (scene) => getJSON("passes/" + scene + "/layers.json");
export const getGround = () => getJSON("ground/ground.json");

// "within the 38.6 km the vessel could have covered" -> 38.6
export function reachKm(why) {
  if (typeof why !== "string") return null;
  const m = why.match(/([\d.]+)\s*km the vessel could have covered/);
  return m ? parseFloat(m[1]) : null;
}

export function targetText(t) {
  const lines = [String(t.id), "Length: " + t.length_m + " m", CLASS_TEXT[t.class] || String(t.class)];
  if (t.class === "suspect") {
    lines.push("Vessel: " + (t.name || t.mmsi), "Silent for " + t.silent_min + " min before the pass");
  } else if (t.class === "spoofed" && t.pb) {
    lines.push("Likely real position of " + t.pb.name + " (declared " + t.pb.declared_length_m + " m)");
  } else if (t.class === "fixed" && t.why) {
    lines.push(String(t.why));
  } else if (t.class === "matched" && t.name) {
    lines.push("Vessel: " + t.name);
  }
  return lines;
}

export function aisText(a) {
  const lines = [(a.name || a.mmsi) + " (MMSI " + a.mmsi + ")"];
  lines.push(a.status === "no_return" ? "AIS position, no radar return"
    : a.status === "matched" ? "matched to a radar target" : "no matching target");
  return lines;
}

// ---- cross-pass data: database vessels, merged layers, alert list, vessel lookup ----
export const PB_URL = "https://cassini-db.andreidobrin.com";
const PB_FIELDS = "id,imo,mmsi,name,vessel_type,declared_length_m,synthetic,data_mode,risk_score,risk_tier,finding," +
  "scene,acquired,ais_position,radar_position,explanation,signals,sar_evidence,ais_track";

// Never rejects: any failure (network, status, timeout, bad JSON) resolves to [].
export async function getPbVessels() {
  const ctl = new AbortController();
  const timer = setTimeout(() => ctl.abort(), 3000);
  try {
    const r = await fetch(PB_URL + "/api/collections/vessels/records?perPage=200&sort=-risk_score&fields=" + PB_FIELDS,
      { signal: ctl.signal });
    if (!r.ok) return [];
    const d = await r.json();
    return (d.items || []).map((v) => ({ ...v, source: "pb" }));
  } catch (e) {
    return [];
  } finally {
    clearTimeout(timer);
  }
}

export function pbAlert(v) {
  return {
    subject: "mmsi:" + v.mmsi, name: v.name, mmsi: v.mmsi, imo: v.imo, score: v.risk_score, level: v.risk_tier,
    injected: !!v.synthetic, data_mode: v.data_mode,
    lon: v.ais_position && v.ais_position.lon, lat: v.ais_position && v.ais_position.lat,
    explanation: (v.signals || []).map((s) => s.explanation + " (+" + s.weight + ")."),
    id: "pb:" + v.id, source: "pb", pb: v, first_time: v.acquired,
    factors: (v.signals || []).map((s) => ({ type: s.type, points: s.weight, why: s.explanation })),
  };
}

// New object; the inputs are not mutated.
export function mergePbIntoLayers(scene, layers, cases) {
  const here = (cases || []).filter((v) => v.scene === scene);
  const targets = (layers.targets || []).map((t) => ({ ...t }));
  let alerts = (layers.alerts || []).slice();
  for (const v of here) {
    const tid = v.sar_evidence && v.sar_evidence.contradicted_by && v.sar_evidence.contradicted_by.target;
    if (tid) {
      for (const t of targets) if (t.id === tid) { t.class = "spoofed"; t.pb = v; }
      alerts = alerts.filter((a) => a.subject !== "target:" + scene + ":" + tid);
    }
    alerts.push(pbAlert(v));
  }
  return { ...layers, targets, alerts, cases: here };
}

const ms = (iso) => { const n = Date.parse(String(iso || "").replace(" ", "T")); return isNaN(n) ? 0 : n; };

export function listAllAlerts(passes, layersByScene) {
  const out = [];
  for (const p of passes || []) {
    const ly = layersByScene && layersByScene[p.scene];
    if (!ly) continue;
    for (const a of ly.alerts || []) out.push({ ...a, scene: p.scene, acquired: p.acquired, key: p.scene + "|" + a.id });
  }
  return out.map((e, i) => [e, i])
    .sort((a, b) => ((b[0].score || 0) - (a[0].score || 0)) || (ms(b[0].acquired) - ms(a[0].acquired)) || (a[1] - b[1]))
    .map((x) => x[0]);
}

export function alertTitle(a, layers) {
  if (a.name) return a.name;
  const tid = String(a.subject || "").split(":").pop();
  const t = ((layers && layers.targets) || []).find((x) => x.id === tid);
  return "Unidentified radar target " + tid + (t ? " \u00b7 " + t.length_m + " m" : "");
}

export function listVessels(index, cases) {
  const rows = (index || []).map((v) => ({
    imo: v.imo, name: v.name, mmsi: v.mmsi, risk_score: v.risk_score, risk_tier: v.risk_tier, source: "file",
  }));
  const seen = new Set(rows.map((v) => String(v.imo)));
  for (const v of cases || []) {
    if (seen.has(String(v.imo))) continue;
    seen.add(String(v.imo));
    rows.push({ imo: v.imo, name: v.name, mmsi: v.mmsi, risk_score: v.risk_score, risk_tier: v.risk_tier, source: "pb", pb: v });
  }
  return rows.sort((a, b) => ((b.risk_score || 0) - (a.risk_score || 0)) || String(a.name || "").localeCompare(String(b.name || "")));
}

export function searchVessels(rows, q) {
  const s = String(q || "").trim().toLowerCase();
  if (!s) return rows.slice();
  return rows.filter((v) => [v.imo, v.mmsi, v.name].some((x) => String(x == null ? "" : x).toLowerCase().includes(s)));
}

export const getVessel = (imo) => getJSON("vessels/" + imo + ".json");

// Spec section 9: newest pass named by a signal; else newest pass where the ship is on radar or AIS; else null.
// A database vessel (source "pb", or a row carrying .pb) uses its own scene.
export function pickPassForVessel(vessel, passes) {
  if (!vessel) return null;
  if (vessel.source === "pb" || vessel.pb) return vessel.scene || (vessel.pb && vessel.pb.scene) || null;
  const known = new Map((passes || []).map((p) => [p.scene, ms(p.acquired)]));
  let best = null;
  for (const s of vessel.signals || []) {
    const sc = s.sentinel1_scene_id;
    if (known.has(sc) && (best === null || known.get(sc) > known.get(best))) best = sc;
  }
  if (best) return best;
  for (const p of vessel.passes || []) {
    if (!(p.on_radar || p.seen_by_ais) || !known.has(p.scene)) continue;
    if (best === null || known.get(p.scene) > known.get(best)) best = p.scene;
  }
  return best;
}
