import test from "node:test"; import assert from "node:assert/strict"; import { readFileSync } from "node:fs";
import { mergePbIntoLayers, pbAlert, listAllAlerts, alertTitle, listVessels, searchVessels, pickPassForVessel, getPbVessels }
  from "../../public/map3d/data.js";
const rd = (p) => JSON.parse(readFileSync(p, "utf8"));
const passes = rd("public/demo/passes.json");
const layersOf = (p) => rd(`public/demo/passes/${p.scene}/layers.json`);
const fixture = rd("tests/js/fixtures/pb_vessels.json");
const cases = fixture.items.map((v) => ({ ...v, source: "pb" }));
const p11 = passes.find((p) => p.scene.includes("20261111"));
const merged = () => Object.fromEntries(passes.map((p) => [p.scene, mergePbIntoLayers(p.scene, layersOf(p), cases)]));

test("11 Nov pass merged with the database case", () => {
  const raw = layersOf(p11), before = JSON.stringify(raw);
  const m = mergePbIntoLayers(p11.scene, raw, cases);
  assert.equal(JSON.stringify(raw), before, "input not mutated");
  assert.equal(m.targets.find((t) => t.id === "T015").class, "spoofed");
  assert.equal(raw.targets.find((t) => t.id === "T015").class, "dark");
  assert.equal(m.targets.find((t) => t.id === "T015").pb, cases[0]);
  assert.ok(!m.alerts.some((a) => a.subject === "target:" + p11.scene + ":T015"));
  assert.ok(m.alerts.some((a) => a.subject.endsWith(":T014")));
  const pb = m.alerts.find((a) => a.source === "pb");
  assert.equal(pb.score, 65); assert.equal(pb.id, "pb:850b22ystjkz7j0");
  assert.equal(m.alerts.length, raw.alerts.length);
  assert.equal(m.targets.filter((t) => t.class === "dark").length, 1);
  assert.equal(m.targets.filter((t) => t.class === "spoofed").length, 1);
  assert.deepEqual(m.cases, cases);
  const other = mergePbIntoLayers(passes[0].scene, layersOf(passes[0]), cases);
  assert.deepEqual(other.cases, []); assert.equal(other.alerts.length, layersOf(passes[0]).alerts.length);
});
test("pbAlert shape", () => {
  const a = pbAlert(cases[0]);
  assert.equal(a.subject, "mmsi:900000777"); assert.equal(a.first_time, cases[0].acquired); assert.equal(a.source, "pb");
  assert.equal(a.pb, cases[0]); assert.deepEqual([a.lon, a.lat], [28.24, 43.09]);
  assert.deepEqual(a.factors.map((f) => [f.type, f.points]), [["ais_position_contradicted", 30], ["ais_no_radar_return", 20], ["near_infrastructure", 15]]);
  assert.equal(a.factors[0].why, cases[0].signals[0].explanation);
  assert.equal(a.explanation[2], "Within 6.3 km of the platform GAS PLATFORM (+15).");
});
test("cross-pass alert list", () => {
  const all = listAllAlerts(passes, merged());
  assert.equal(all.length, 9);
  assert.deepEqual(all.slice(0, 2).map((a) => a.name), ["SYNTH TANKER 99", "SYNTH TANKER 77"]);
  assert.deepEqual(all.slice(0, 2).map((a) => a.score), [65, 65]);
  assert.ok(all[0].acquired > all[1].acquired);
  assert.equal(all[1].scene, p11.scene); assert.equal(all[1].key, p11.scene + "|pb:850b22ystjkz7j0");
  for (let i = 1; i < all.length; i++) assert.ok(all[i - 1].score >= all[i].score);
});
test("alert titles", () => {
  const m = merged()[p11.scene], t14 = m.alerts.find((a) => a.subject.endsWith(":T014"));
  assert.equal(alertTitle(t14, m), "Unidentified radar target T014 \u00b7 57 m");
  assert.equal(alertTitle(m.alerts.find((a) => a.source === "pb"), m), "SYNTH TANKER 77");
});
test("vessel list and search", () => {
  const rows = listVessels(rd("public/demo/vessels.json"), cases);
  assert.equal(rows.length, 85);
  assert.equal(rows.filter((r) => r.source === "pb").length, 1);
  assert.equal(listVessels(rd("public/demo/vessels.json"), [{ ...cases[0], imo: "9009995" }]).length, 84);
  for (let i = 1; i < rows.length; i++) assert.ok(rows[i - 1].risk_score >= rows[i].risk_score);
  for (const q of ["9007777", "900000777", "tanker 77"]) {
    const r = searchVessels(rows, q);
    assert.equal(r.length, 1, q); assert.equal(r[0].name, "SYNTH TANKER 77"); assert.equal(r[0].pb, cases[0]);
  }
  assert.equal(searchVessels(rows, "").length, 85); assert.equal(searchVessels(rows, "  ").length, 85);
  assert.ok(searchVessels(rows, "SYNTH TANKER 99").some((r) => r.imo === "9009995"));
  assert.equal(searchVessels(rows, "zzzz").length, 0);
});
test("pickPassForVessel", () => {
  const v99 = rd("public/demo/vessels/9009995.json");
  assert.equal(pickPassForVessel(v99, passes), passes[0].scene);
  assert.equal(pickPassForVessel(cases[0], passes), p11.scene);
  const nosig = rd("public/demo/vessels/9315019.json");
  assert.deepEqual((nosig.signals || []).filter((s) => s.sentinel1_scene_id), []);
  const got = pickPassForVessel(nosig, passes);
  const pr = nosig.passes.find((p) => p.scene === got);
  assert.ok(got === null ? !nosig.passes.some((p) => p.on_radar || p.seen_by_ais) : pr.on_radar || pr.seen_by_ais);
  assert.equal(got, p11.scene);
  assert.equal(pickPassForVessel({ signals: [], passes: [{ scene: "x", on_radar: true }] }, passes), null);
});
test("getPbVessels never rejects", async () => {
  const f = globalThis.fetch;
  try {
    globalThis.fetch = async () => { throw new Error("offline"); };
    assert.deepEqual(await getPbVessels(), []);
    globalThis.fetch = async () => ({ ok: false, status: 500 });
    assert.deepEqual(await getPbVessels(), []);
    let url;
    globalThis.fetch = async (u, o) => { url = u; assert.ok(o.signal); return { ok: true, json: async () => fixture }; };
    const r = await getPbVessels();
    assert.equal(r[0].source, "pb"); assert.ok(url.includes("ais_track") && url.includes("perPage=200"));
    globalThis.fetch = (u, o) => new Promise((_, rej) => o.signal.addEventListener("abort", () => rej(new Error("aborted"))));
    assert.deepEqual(await getPbVessels(), []);
  } finally { globalThis.fetch = f; }
});
