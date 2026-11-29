import test from "node:test"; import assert from "node:assert/strict"; import { readFileSync } from "node:fs";
import { reachKm, targetText, aisText } from "../../public/map3d/data.js";
const ly = JSON.parse(readFileSync("public/demo/passes/S1C_IW_GRDH_1SDV_20261124T155932_20261124T155957_010481_014F2A/layers.json", "utf8"));
test("reachKm", () => {
  assert.equal(reachKm(ly.alerts[0].factors.find(f => f.type === "sar_gap_confirmation").why), 38.6);
  assert.equal(reachKm("AIS went silent at 14:24 UTC"), null); assert.equal(reachKm(undefined), null);
});
test("target text", () => {
  const t = targetText(ly.targets.find(t => t.id === "T005"));
  assert.equal(t[0], "T005"); assert.ok(t.includes("Length: 215 m"));
  assert.ok(t.includes("Dark, and a vessel whose AIS went silent could be this target"));
});
test("ais text", () => assert.ok(aisText(ly.ais.find(a => a.status === "no_return")).includes("AIS position, no radar return")));
