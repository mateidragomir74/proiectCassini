// Catalog of passes, alerts and vessels, with the database cases merged in (rules of public/app.js).
// Pure functions except loadCatalog; no browser globals at module load.
import { getJSON } from "./data.js";

const PB_FIELDS = "id,imo,mmsi,name,vessel_type,declared_length_m,synthetic,data_mode,risk_score,risk_tier,finding," +
  "scene,acquired,ais_position,radar_position,explanation,signals,sar_evidence";

export function pbAlert(v) {
  const ev = v.sar_evidence;
  return {
    id: (ev && ev.alert && ev.alert.id) || "alert:pb:" + v.id,
    subject: "mmsi:" + v.mmsi, layer: "vessel",
    name: v.name, mmsi: v.mmsi, imo: v.imo, score: v.risk_score, level: v.risk_tier,
    injected: !!v.synthetic, data_mode: v.data_mode,
    lon: v.ais_position && v.ais_position.lon, lat: v.ais_position && v.ais_position.lat,
    first_time: v.acquired, source: "pb", pb: v,
    factors: (v.signals || []).map((s) => ({ type: s.type, points: s.weight, why: s.explanation, waived: !!s.waived })),
  };
}

export function mergePbCases(pass, layers, pbVessels) {
  const cases = (pbVessels || []).filter((v) => v.scene === pass.scene);
  const ly = { ...layers, targets: (layers.targets || []).map((t) => ({ ...t })) };
  let alerts = (layers.alerts || []).slice();
  let nSpoof = 0;
  for (const v of cases) {
    const tid = v.sar_evidence && v.sar_evidence.contradicted_by && v.sar_evidence.contradicted_by.target;
    if (tid) {
      alerts = alerts.filter((a) => a.subject !== "target:" + pass.scene + ":" + tid);
      for (const t of ly.targets) if (t.id === tid) { t.class = "spoofed"; t.pb = v; nSpoof++; }
    }
    alerts.push(pbAlert(v));
  }
  ly.spoofs = cases;
  return { pass, layers: ly, alerts, nSpoof };
}

export function alertTitle(alert, layers) {
  if (alert.name) return alert.name;
  const tid = String(alert.subject || "").split(":").pop();
  const t = ((layers && layers.targets) || []).find((x) => x.id === tid);
  return "Unidentified radar target " + tid + (t ? " · " + t.length_m + " m" : "");
}

const ms = (iso) => { const n = Date.parse(iso); return isNaN(n) ? 0 : n; };

export function buildAlertEntries(passDataList) {
  const out = [];
  for (const pd of passDataList) {
    for (const alert of pd.alerts) {
      out.push({ key: alert.id, alert, pass: pd.pass, title: alertTitle(alert, pd.layers), when: pd.pass.acquired });
    }
  }
  return out.sort((a, b) => (b.alert.score - a.alert.score) || (ms(b.when) - ms(a.when)));
}

export function buildVesselList(index, pbVessels) {
  const list = (index || []).map((v) => ({
    imo: v.imo, mmsi: v.mmsi, name: v.name, risk_score: v.risk_score, risk_tier: v.risk_tier, source: "file",
  }));
  const seen = new Set(list.map((v) => String(v.imo)));
  for (const v of pbVessels || []) {
    if (seen.has(String(v.imo))) continue;
    seen.add(String(v.imo));
    list.push({ imo: v.imo, mmsi: v.mmsi, name: v.name, risk_score: v.risk_score, risk_tier: v.risk_tier, source: "pb", pb: v });
  }
  return list.map((v, i) => [v, i]).sort((a, b) => ((b[0].risk_score || 0) - (a[0].risk_score || 0)) || (a[1] - b[1])).map((x) => x[0]);
}

export function filterVessels(list, q) {
  const s = String(q || "").trim().toLowerCase();
  if (!s) return list.slice();
  return list.filter((v) => String(v.name || "").toLowerCase().includes(s) ||
    String(v.imo || "").toLowerCase().includes(s) || String(v.mmsi || "").toLowerCase().includes(s));
}

export function pickPass(entry, detail, passes) {
  if (!detail) return null;
  if (entry && entry.source === "pb") return detail.scene || null;
  const known = new Map((passes || []).map((p) => [p.scene, ms(p.acquired)]));
  let best = null;
  for (const s of detail.signals || []) {
    const sc = s.sentinel1_scene_id;
    if (!known.has(sc)) continue;
    if (best === null || known.get(sc) > known.get(best)) best = sc;
  }
  if (best) return best;
  for (const p of detail.passes || []) {
    if (!(p.on_radar || p.seen_by_ais) || !known.has(p.scene)) continue;
    if (best === null || known.get(p.scene) > known.get(best)) best = p.scene;
  }
  return best;
}

export function fmtTime(iso) {
  if (!iso) return "";
  const d = new Date(iso);
  return isNaN(d) ? String(iso) : d.toISOString().slice(0, 16).replace("T", " ") + " UTC";
}

export function summaryLine(pass, nSpoof) {
  const c = pass.counts || {};
  return fmtTime(pass.acquired) + " · " + (pass.orbit || "") + " · " + (c.targets || 0) + " radar targets, " +
    Math.max(0, (c.dark || 0) - (nSpoof || 0)) + " dark, " + (c.suspect || 0) + " suspect" +
    (nSpoof ? ", " + nSpoof + " spoofed position" : "");
}

async function loadPb(pbUrl, timeoutMs) {
  const ctl = new AbortController();
  const timer = setTimeout(() => ctl.abort(), timeoutMs);
  try {
    const r = await fetch(pbUrl + "/api/collections/vessels/records?perPage=200&sort=-risk_score&fields=" + PB_FIELDS,
      { signal: ctl.signal });
    if (!r.ok) throw new Error("pb " + r.status);
    const d = await r.json();
    return { items: (d.items || []).map((v) => ({ ...v, source: "pb" })), ok: true };
  } catch (e) {
    return { items: [], ok: false };
  } finally {
    clearTimeout(timer);
  }
}

export async function loadCatalog({ timeoutMs = 3000, pbUrl = "https://cassini-db.andreidobrin.com" } = {}) {
  const pbP = loadPb(pbUrl, timeoutMs);
  const [passes, index, infra] = await Promise.all([getJSON("passes.json"), getJSON("vessels.json"), getJSON("infrastructure.geojson")]);
  const layers = await Promise.all(passes.map((p) => getJSON("passes/" + p.scene + "/layers.json")));
  const pbRes = await pbP;
  const data = new Map(passes.map((p, i) => [p.scene, mergePbCases(p, layers[i], pbRes.items)]));
  const cache = new Map();
  return {
    passes, infra, pbOk: pbRes.ok,
    alerts: buildAlertEntries([...data.values()]),
    vessels: buildVesselList(index, pbRes.items),
    passData: (scene) => data.get(scene),
    getVessel(entry) {
      if (entry.source === "pb") return Promise.resolve(entry.pb);
      if (!cache.has(entry.imo)) {
        cache.set(entry.imo, getJSON("vessels/" + entry.imo + ".json").catch((e) => { cache.delete(entry.imo); throw e; }));
      }
      return cache.get(entry.imo);
    },
  };
}
