import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import {
  pbAlert, mergePbCases, alertTitle, buildAlertEntries, buildVesselList,
  filterVessels, pickPass, summaryLine, fmtTime,
} from "../../public/map3d/catalog.js";

const D = new URL("../../public/demo/", import.meta.url);
const read = (p) => JSON.parse(fs.readFileSync(new URL(p, D), "utf8"));
const passes = read("passes.json");
const layersOf = (scene) => read("passes/" + scene + "/layers.json");
const index = read("vessels.json");
const pb = JSON.parse(fs.readFileSync(new URL("./fixtures/pb_vessels.json", import.meta.url), "utf8"))
  .items.map((v) => ({ ...v, source: "pb" }));
const detailOf = (imo) => read("vessels/" + imo + ".json");
const build = (cases) => passes.map((p) => mergePbCases(p, layersOf(p.scene), cases));
const scene1111 = passes.find((p) => p.scene.includes("20261111"));
const scene1124 = passes.find((p) => p.scene.includes("20261124"));

test("pbAlert follows the shared shape", () => {
  const a = pbAlert(pb[0]);
  assert.equal(a.id, "alert:mmsi:900000777:2026-11-11T04:13:22Z");
  assert.equal(a.subject, "mmsi:900000777");
  assert.equal(a.layer, "vessel");
  assert.equal(a.score, 65);
  assert.equal(a.level, "high");
  assert.equal(a.injected, true);
  assert.equal(a.source, "pb");
  assert.equal(a.pb, pb[0]);
  assert.equal(a.lon, 28.24);
  assert.equal(a.first_time, pb[0].acquired);
  assert.equal(a.factors.length, 3);
  assert.deepEqual(Object.keys(a.factors[0]).sort(), ["points", "type", "waived", "why"]);
  const bare = pbAlert({ ...pb[0], sar_evidence: undefined });
  assert.equal(bare.id, "alert:pb:" + pb[0].id);
});

test("9 alert entries with and without the fixture", () => {
  assert.equal(buildAlertEntries(build([])).length, 9);
  const e = buildAlertEntries(build(pb));
  assert.equal(e.length, 9);
  assert.equal(e.some((x) => x.alert.subject.endsWith(":T015") && x.pass.scene === scene1111.scene), false);
});

test("sorted by score then date", () => {
  const e = buildAlertEntries(build(pb));
  assert.deepEqual(e.slice(0, 2).map((x) => [x.alert.name, x.alert.score]),
    [["SYNTH TANKER 99", 65], ["SYNTH TANKER 77", 65]]);
  assert.equal(e[0].pass.scene, scene1124.scene);
  assert.equal(e[0].when, scene1124.acquired);
  assert.equal(e[0].key, e[0].alert.id);
  for (let i = 1; i < e.length; i++) assert.ok(e[i - 1].alert.score >= e[i].alert.score);
});

test("11 Nov merge marks T015 spoofed without mutating inputs", () => {
  const ly = layersOf(scene1111.scene);
  const before = JSON.stringify(ly);
  const pd = mergePbCases(scene1111, ly, pb);
  assert.equal(JSON.stringify(ly), before);
  assert.equal(pd.layers.targets.find((t) => t.id === "T015").class, "spoofed");
  assert.equal(pd.layers.targets.find((t) => t.id === "T015").pb, pb[0]);
  assert.equal(ly.targets.find((t) => t.id === "T015").class, "dark");
  assert.equal(pd.nSpoof, 1);
  assert.equal(pd.layers.spoofs.length, 1);
  assert.equal(pd.pass, scene1111);
  assert.equal(pd.alerts.length, 4);
  // other passes untouched
  const other = mergePbCases(scene1124, layersOf(scene1124.scene), pb);
  assert.equal(other.nSpoof, 0);
  assert.equal(other.layers.spoofs.length, 0);
});

test("summaryLine matches setBadge", () => {
  const s = summaryLine(scene1111, 1);
  const c = scene1111.counts;
  assert.equal(s, "2026-11-11 04:13 UTC · " + scene1111.orbit + " · " + c.targets + " radar targets, " +
    (c.dark - 1) + " dark, " + c.suspect + " suspect, 1 spoofed position");
  assert.ok(!summaryLine(scene1111, 0).includes("spoofed"));
  assert.equal(fmtTime("2026-11-24T15:59:44.850656+00:00"), "2026-11-24 15:59 UTC");
  assert.equal(fmtTime(""), "");
});

test("unidentified titles", () => {
  const pd = mergePbCases(scene1111, layersOf(scene1111.scene), []);
  const a = pd.alerts.find((x) => x.subject.endsWith(":T014"));
  assert.equal(alertTitle(a, pd.layers), "Unidentified radar target T014 · 57 m");
  assert.equal(alertTitle({ name: "X" }, pd.layers), "X");
  const e = buildAlertEntries([pd]).find((x) => x.alert === a);
  assert.equal(e.title, "Unidentified radar target T014 · 57 m");
});

test("vessel list", () => {
  const l = buildVesselList(index, pb);
  assert.equal(l.length, 85);
  assert.ok(l.slice(0, 3).some((v) => v.name === "SYNTH TANKER 77"));
  const t77 = l.find((v) => v.name === "SYNTH TANKER 77");
  assert.equal(t77.source, "pb");
  assert.equal(t77.pb, pb[0]);
  assert.equal(l.find((v) => v.imo === "9009995").source, "file");
  for (let i = 1; i < l.length; i++) assert.ok(l[i - 1].risk_score >= l[i].risk_score);
  assert.equal(buildVesselList(index, []).length, 84);
  assert.equal(buildVesselList(index, [{ ...pb[0], imo: "9009995" }]).length, 84);
});

test("filterVessels", () => {
  const l = buildVesselList(index, pb);
  assert.equal(filterVessels(l, "9007777").length, 1);
  assert.equal(filterVessels(l, "900000999").length, 1);
  assert.equal(filterVessels(l, "tanker 77").length, 1);
  assert.equal(filterVessels(l, "").length, 85);
  assert.equal(filterVessels(l, "  ").length, 85);
});

test("pickPass", () => {
  const l = buildVesselList(index, pb);
  const t99 = l.find((v) => v.imo === "9009995");
  assert.equal(pickPass(t99, detailOf("9009995"), passes), scene1124.scene);
  const t77 = l.find((v) => v.name === "SYNTH TANKER 77");
  assert.equal(pickPass(t77, pb[0], passes), scene1111.scene);
  for (const v of l.filter((x) => x.source === "file")) {
    const d = detailOf(v.imo);
    const s = pickPass(v, d, passes);
    if (s === null) continue;
    assert.ok(passes.some((p) => p.scene === s));
    const row = (d.passes || []).find((p) => p.scene === s);
    const bySignal = (d.signals || []).some((g) => g.sentinel1_scene_id === s);
    assert.ok((row && (row.on_radar || row.seen_by_ais)) || bySignal, v.imo);
  }
  assert.equal(pickPass({ source: "file" }, { signals: [], passes: [] }, passes), null);
});
