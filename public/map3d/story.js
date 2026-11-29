// Story steps from an alert, and the playback clock. No three.js, no browser APIs.
import { reachKm } from "./data.js?v=20261129d";

const ORDER = ["ais_gap", "loitering", "position_jump", "ais_no_radar_return", "sar_gap_confirmation",
  "ais_position_contradicted", "sar_dark_target", "near_infrastructure", "correlated_vessel"];
const ll = (p) => (p && p.lon != null && p.lat != null ? [p.lon, p.lat] : null);

// infra (optional 4th argument, default layers.infra): the infrastructure geojson that places the platform
// of a near_infrastructure step. Without it that step has platform null.
export function buildStory(pass, layers, alert, infra = layers.infra) {
  const link = (layers.links || []).find((l) => l.mmsi === alert.mmsi);
  const acq = String(pass.acquired || "");
  const steps = [{
    kind: "pass",
    caption: `Sentinel-1 pass · ${acq.slice(0, 10)} ${acq.slice(11, 16)} UTC · ${pass.counts.targets} radar targets`,
    points: 0, scoreAfter: 0, focus: null, frame: [], data: { orbit: pass.orbit },
  }];
  const factors = alert.factors || [];
  const here = [alert.lon, alert.lat];
  const rank = (f) => { const i = ORDER.indexOf(f.type); return i < 0 ? ORDER.length : i; };
  const sorted = factors.map((f, i) => [f, i]).sort((a, b) => rank(a[0]) - rank(b[0]) || a[1] - b[1]).map((x) => x[0]);
  let sum = 0;
  for (const f of sorted) {
    const points = f.points || 0;
    sum += points;
    const step = {
      kind: ORDER.includes(f.type) ? f.type : "other",
      caption: f.why || String(f.type).replace(/_/g, " "),
      points, scoreAfter: sum, focus: null, frame: [], data: {},
    };
    if (f.type === "ais_gap") {
      step.focus = link ? link.from : [alert.lon, alert.lat];
      step.data = { lostAt: alert.first_time, silentMin: link?.silent_min ?? null };
    } else if (f.type === "sar_gap_confirmation") {
      step.frame = link ? [link.from, link.to] : [];
      step.data = { link, targetId: link?.target, reachKm: reachKm(f.why) };
    } else if (f.type === "sar_dark_target") {
      const targetId = String(alert.subject || "").split(":").pop();
      step.focus = here;
      step.data = { targetId, lengthM: (layers.targets || []).find((t) => t.id === targetId)?.length_m ?? null };
    } else if (f.type === "ais_no_radar_return") {
      const ais = (layers.ais || []).find((x) => x.mmsi === alert.mmsi && x.status === "no_return");
      const claim = ais ? [ais.lon, ais.lat] : ll(alert.pb && alert.pb.ais_position) || here;
      step.focus = claim; step.data = { claim, searchKm: 2 };
    } else if (f.type === "ais_position_contradicted") {
      const pb = alert.pb || {};
      const claim = ll(pb.ais_position) || here, target = ll(pb.radar_position);
      if (target) step.frame = [claim, target]; else step.focus = claim;
      step.data = { claim, targetId: pb.sar_evidence?.contradicted_by?.target ?? null,
        distanceKm: pb.sar_evidence?.contradicted_by?.distance_km ?? null,
        track: (pb.ais_track || []).map((p) => [p.lon, p.lat]) };
    } else if (f.type === "near_infrastructure") {
      const claim = ll(alert.pb && alert.pb.ais_position) || here;
      const m = String(f.why || "").match(/platform\s+(.+?)\s*$/);
      const feat = ((infra && infra.features) || []).find((x) => x.geometry?.type === "Point" &&
        (m ? x.properties?.name === m[1] : x.properties?.kind === "platform"));
      const platform = feat ? feat.geometry.coordinates.slice(0, 2) : null;
      if (platform) step.frame = [claim, platform]; else step.focus = claim;
      step.data = { claim, platform };
    } else if (f.type === "loitering") {
      step.focus = here;
    } else if (f.type === "position_jump") {
      const lp = f.last_position;
      step.focus = Array.isArray(lp) && lp.length >= 2 ? [lp[1], lp[0]] : here;
      step.data = { waived: !!f.waived };
    } else if (f.type === "correlated_vessel") {
      const why = String(f.why || "");
      const o = (layers.alerts || []).find((a) => a !== alert && a.id !== alert.id && a.name && why.includes(a.name));
      const other = o ? [o.lon, o.lat] : null;
      step.focus = here;
      if (other) step.frame = [here, other];
      step.data = { otherName: o ? o.name : null, other };
    }
    steps.push(step);
  }
  steps.push({
    kind: "verdict",
    caption: `Score ${alert.score} · ${String(alert.level).toUpperCase()}`,
    points: 0, scoreAfter: alert.score, focus: null, frame: [], data: {},
  });
  return steps;
}

export class StoryPlayer {
  constructor(steps, { stepMs = 3500, onStep = () => {} } = {}) {
    this.steps = steps; this.stepMs = stepMs; this.onStep = onStep;
    this.index = 0; this.t = 0; this.playing = false; this._announced = false;
  }
  _go(i) {
    this.index = Math.max(0, Math.min(this.steps.length - 1, i));
    this.t = 0; this._announced = true;
    this.onStep(this.index, this.steps[this.index]);
  }
  play() {
    if (!this._announced) this._go(this.index);
    this.playing = true;
  }
  pause() { this.playing = false; }
  next() { this._go(this.index + 1); }
  prev() { this._go(this.index - 1); }
  goto(i) { this._go(i); }
  replay() { this._go(0); this.playing = true; }
  tick(dtMs) {
    if (!this.playing) return;
    this.t += dtMs / this.stepMs;
    if (this.t < 1) return;
    if (this.index < this.steps.length - 1) this._go(this.index + 1);
    else { this.t = 1; this.playing = false; }
  }
}
