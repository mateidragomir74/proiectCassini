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
