import test from "node:test"; import assert from "node:assert/strict";
import { frac, project, haversineKm, unitsPerKm, PLANE_W } from "../../public/map3d/geo.js";
test("T005 lands where the landing hero puts it", () => {
  const { fx, fy } = frac(28.36181, 43.30337);
  assert.equal((fx * 100).toFixed(2), "45.83"); assert.equal((fy * 100).toFixed(2), "27.75");
});
test("corners", () => {
  assert.deepEqual(frac(27.89196, 43.46224), { fx: 0, fy: 0 });
  const p = project(28.91714, 42.88777); assert.ok(Math.abs(p.x - PLANE_W / 2) < 1e-9 && Math.abs(p.z - 0.5) < 1e-9);
});
test("distance from last AIS fix to T005 is 29.2 km", () =>
  assert.equal(haversineKm([28.31275, 43.04282], [28.36181, 43.30337]).toFixed(1), "29.2"));
test("scale", () => assert.ok(Math.abs(unitsPerKm(43.04282) - 0.0156046) < 1e-5));
