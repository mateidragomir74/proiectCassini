import test from "node:test"; import assert from "node:assert/strict"; import { readFileSync } from "node:fs";
import { buildStory, StoryPlayer } from "../../public/map3d/story.js";
import { pbAlert, mergePbIntoLayers } from "../../public/map3d/data.js";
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
const infra = JSON.parse(readFileSync("public/demo/infrastructure.geojson", "utf8"));
test("database alert: SYNTH TANKER 77", () => {
  const p = passes.find(x => x.scene === pbv.scene), l = mergePbIntoLayers(p.scene, layersOf(p), [pbv]);
  const a = l.alerts.find(x => x.id === "pb:" + pbv.id);
  const s = buildStory(p, l, a, infra);
  assert.deepEqual(s.map(x => x.kind), ["pass", "ais_no_radar_return", "ais_position_contradicted", "near_infrastructure", "verdict"]);
  assert.deepEqual(s.map(x => x.scoreAfter), [0, 20, 50, 65, 65]);
  const why = (t) => pbv.signals.find(x => x.type === t).explanation;
  assert.deepEqual(s.slice(1, 4).map(x => x.caption), [why("ais_no_radar_return"), why("ais_position_contradicted"), why("near_infrastructure")]);
  assert.deepEqual(s[1].focus, [28.24, 43.09]); assert.deepEqual(s[1].data, { claim: [28.24, 43.09], searchKm: 2 });
  const c = s[2];
  assert.equal(c.data.track.length, 51); assert.deepEqual(c.data.track[0], [28.41453, 43.44256]);
  assert.deepEqual(c.data.claim, [28.24, 43.09]); assert.equal(c.data.targetId, "T015"); assert.equal(c.data.distanceKm, 13.7);
  assert.deepEqual(c.frame, [[28.24, 43.09], [28.30864, 43.20232]]);
  assert.deepEqual(s[3].data, { claim: [28.24, 43.09], platform: [28.19325, 43.04461] });
  assert.deepEqual(s[3].frame, [[28.24, 43.09], [28.19325, 43.04461]]);
  assert.equal(s[4].caption, "Score 65 · HIGH");
  assert.equal(buildStory(p, l, a)[3].data.platform, null);
  assert.equal(pbAlert(pbv).id, "pb:" + pbv.id);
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
  assert.deepEqual(buildStory(p, l, a).map(x => x.kind), ["pass", "sar_dark_target", "verdict"]);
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
  assert.deepEqual(sc[1].data, { claim: [ais.lon, ais.lat], searchKm: 2 }); assert.deepEqual(sc[1].focus, [ais.lon, ais.lat]);
  assert.deepEqual(sc[2].data, { otherName: fisher.name, other: [fisher.lon, fisher.lat] });
  assert.deepEqual(sc[2].focus, [cargo.lon, cargo.lat]);
  assert.deepEqual(sc[2].frame, [[cargo.lon, cargo.lat], [fisher.lon, fisher.lat]]);
  const sf = buildStory(p, l, fisher);
  assert.deepEqual(sf.map(x => x.kind), ["pass", "loitering", "correlated_vessel", "verdict"]);
  assert.deepEqual(sf[1].focus, [fisher.lon, fisher.lat]); assert.deepEqual(sf[1].data, {});
  assert.deepEqual(sf[2].data.other, [cargo.lon, cargo.lat]); assert.equal(sf[2].data.otherName, cargo.name);
});
test("correlated vessel without a match, and position jump", () => {
  const p = passes[0], l = layersOf(p);
  const a = { ...alert, score: 40, factors: [{ type: "correlated_vessel", points: 10, why: "NOBODY 1 raised an alert" },
    { type: "position_jump", points: 30, why: "jump", last_position: [43.5, 28.1], waived: true }] };
  const s = buildStory(p, l, a);
  assert.deepEqual(s.map(x => x.kind), ["pass", "position_jump", "correlated_vessel", "verdict"]);
  assert.deepEqual(s[1].focus, [28.1, 43.5]); assert.deepEqual(s[1].data, { waived: true });
  assert.equal(s[2].data.other, null); assert.equal(s[2].data.otherName, null); assert.deepEqual(s[2].focus, [alert.lon, alert.lat]); assert.deepEqual(s[2].frame, []);
  const b = buildStory(p, l, { ...a, factors: [{ type: "position_jump", points: 5, why: "j" }] });
  assert.deepEqual(b[1].focus, [alert.lon, alert.lat]); assert.deepEqual(b[1].data, { waived: false });
});
