import test from "node:test"; import assert from "node:assert/strict"; import { readFileSync } from "node:fs";
import { buildStory, StoryPlayer } from "../../public/map3d/story.js";
const pass = JSON.parse(readFileSync("public/demo/passes.json", "utf8"))[0];
const ly = JSON.parse(readFileSync(`public/demo/passes/${pass.scene}/layers.json`, "utf8"));
const alert = ly.alerts[0];
test("TANKER 99 story", () => {
  const s = buildStory(pass, ly, alert);
  assert.deepEqual(s.map(x => x.kind), ["pass", "ais_gap", "sar_gap_confirmation", "verdict"]);
  assert.deepEqual(s.map(x => x.scoreAfter), [0, 25, 65, 65]);
  assert.equal(s[0].caption, "Sentinel-1 pass · 2026-11-24 15:59 UTC · 15 radar targets");
  assert.equal(s[1].caption, alert.factors.find(f => f.type === "ais_gap").why);
  assert.deepEqual(s[1].focus, [28.31275, 43.04282]); assert.equal(s[1].data.silentMin, 95);
  assert.equal(s[2].data.reachKm, 38.6); assert.equal(s[2].data.targetId, "T005");
  assert.equal(s[3].caption, "Score 65 · HIGH");
});
test("unknown reason and missing why do not break the story", () => {
  const a = { ...alert, score: 70, factors: [{ type: "new_rule", points: 5 }, ...alert.factors] };
  const s = buildStory(pass, ly, a);
  assert.equal(s.at(-2).kind, "other"); assert.equal(s.at(-2).caption, "new rule"); assert.equal(s.at(-1).scoreAfter, 70);
});
test("alert without a link", () => { const s = buildStory(pass, { ...ly, links: [] }, alert);
  assert.equal(s[1].data.silentMin, null); assert.deepEqual(s[1].focus, [alert.lon, alert.lat]); assert.equal(s[2].data.link, undefined); });
test("player", () => {
  const seen = []; const p = new StoryPlayer([1, 2, 3], { stepMs: 1000, onStep: i => seen.push(i) });
  p.play(); p.tick(500); assert.equal(p.index, 0); assert.equal(p.t, 0.5);
  p.tick(60000); assert.equal(p.index, 1); assert.equal(p.t, 0);
  p.pause(); p.tick(5000); assert.equal(p.index, 1);
  p.prev(); p.prev(); assert.equal(p.index, 0);
  p.goto(2); p.play(); p.tick(1000); assert.equal(p.index, 2); assert.equal(p.t, 1); assert.equal(p.playing, false);
  p.replay(); assert.equal(p.index, 0); assert.equal(p.playing, true); assert.deepEqual(seen.slice(0, 2), [0, 1]);
});

// ---- step two: every alert kind and the database case ----
const passes = JSON.parse(readFileSync("public/demo/passes.json", "utf8"));
const layersOf = (p) => JSON.parse(readFileSync(`public/demo/passes/${p.scene}/layers.json`, "utf8"));
const pbv = JSON.parse(readFileSync("tests/js/fixtures/pb_vessels.json", "utf8")).items[0];
const pbAlertByHand = (v) => ({
  id: v.sar_evidence?.alert?.id || "alert:pb:" + v.id, subject: "mmsi:" + v.mmsi, layer: "vessel",
  name: v.name, mmsi: v.mmsi, imo: v.imo, score: v.risk_score, level: v.risk_tier, injected: !!v.synthetic, data_mode: v.data_mode,
  lon: v.ais_position.lon, lat: v.ais_position.lat, first_time: v.acquired, source: "pb", pb: v,
  factors: v.signals.map(s => ({ type: s.type, points: s.weight, why: s.explanation, waived: !!s.waived })),
});
test("database alert: SYNTH TANKER 77", () => {
  const p = passes.find(x => x.scene === pbv.scene), l = layersOf(p), a = pbAlertByHand(pbv);
  const s = buildStory(p, l, a);
  assert.deepEqual(s.map(x => x.kind), ["pass", "ais_no_radar_return", "ais_position_contradicted", "near_infrastructure", "verdict"]);
  assert.deepEqual(s.map(x => x.scoreAfter), [0, 20, 50, 65, 65]);
  assert.deepEqual(s[1].focus, [28.24, 43.09]); assert.deepEqual(s[1].data.claimed, [28.24, 43.09]);
  const c = s[2];
  assert.deepEqual(c.data.claimed, [28.24, 43.09]); assert.deepEqual(c.data.real, [28.30864, 43.20232]);
  assert.deepEqual(c.frame, [c.data.claimed, c.data.real]);
  assert.equal(c.data.targetId, "T015"); assert.equal(c.data.distanceKm, 13.7); assert.equal(c.data.pb, pbv);
  assert.deepEqual(s[3].focus, [28.24, 43.09]); assert.deepEqual(s[3].data.claimed, [28.24, 43.09]);
});
test("every file alert of all four passes builds", () => {
  let n = 0;
  for (const p of passes) {
    const l = layersOf(p);
    for (const a of l.alerts) {
      n++;
      const s = buildStory(p, l, a);
      assert.equal(s.at(-1).scoreAfter, a.score, a.id);
      assert.equal(s.at(-1).kind, "verdict");
      for (const st of s) assert.ok(typeof st.caption === "string" && st.caption.length > 0, a.id);
    }
  }
  assert.equal(n, 9);
});
test("dark target step carries target id and length", () => {
  const p = passes.find(x => x.scene.includes("20261111")), l = layersOf(p);
  const a = l.alerts.find(x => x.subject.endsWith(":T014"));
  const s = buildStory(p, l, a).find(x => x.kind === "sar_dark_target");
  assert.equal(s.data.targetId, "T014"); assert.equal(s.data.lengthM, 57);
  assert.deepEqual(s.focus, [a.lon, a.lat]);
});
test("no-return claimed position, loitering, correlated vessel", () => {
  const p = passes.find(x => x.scene.includes("20261111")), l = layersOf(p);
  const cargo = l.alerts.find(x => x.mmsi === 900031525), fisher = l.alerts.find(x => x.mmsi === 900031524);
  const sc = buildStory(p, l, cargo);
  assert.deepEqual(sc.map(x => x.kind), ["pass", "ais_no_radar_return", "correlated_vessel", "verdict"]);
  const ais = l.ais.find(x => x.mmsi === 900031525 && x.status === "no_return");
  assert.deepEqual(sc[1].data.claimed, [ais.lon, ais.lat]); assert.deepEqual(sc[1].focus, [ais.lon, ais.lat]);
  assert.deepEqual(sc[2].data.other, [fisher.lon, fisher.lat]);
  assert.deepEqual(sc[2].frame, [[cargo.lon, cargo.lat], [fisher.lon, fisher.lat]]);
  const sf = buildStory(p, l, fisher);
  assert.deepEqual(sf.map(x => x.kind), ["pass", "loitering", "correlated_vessel", "verdict"]);
  assert.deepEqual(sf[1].focus, [fisher.lon, fisher.lat]); assert.deepEqual(sf[1].data, {});
  assert.deepEqual(sf[2].data.other, [cargo.lon, cargo.lat]);
});
test("correlated vessel without a match, and position jump", () => {
  const p = passes[0], l = layersOf(p);
  const a = { ...alert, score: 40, factors: [{ type: "correlated_vessel", points: 10, why: "NOBODY 1 raised an alert" },
    { type: "position_jump", points: 30, why: "jump", last_position: [43.5, 28.1], waived: true }] };
  const s = buildStory(p, l, a);
  assert.deepEqual(s.map(x => x.kind), ["pass", "position_jump", "correlated_vessel", "verdict"]);
  assert.deepEqual(s[1].focus, [28.1, 43.5]); assert.deepEqual(s[1].data, { waived: true });
  assert.equal(s[2].data.other, null); assert.deepEqual(s[2].focus, [alert.lon, alert.lat]); assert.deepEqual(s[2].frame, []);
  const b = buildStory(p, l, { ...a, factors: [{ type: "position_jump", points: 5, why: "j" }] });
  assert.deepEqual(b[1].focus, [alert.lon, alert.lat]); assert.deepEqual(b[1].data, { waived: false });
});
