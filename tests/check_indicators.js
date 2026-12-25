"use strict";

// node tests/check_indicators.js
const assert = require("node:assert/strict");
global.window = {};
global.document = {
  createElement() { return {remove() {}}; },
  head: {
    append(s) {
      assert.match(s.src, /^tracks\/[0-9a-f]{20}\.js$/);
      const file = require.resolve("../docs/" + s.src);
      delete require.cache[file];
      require(file);
      s.onload();
    }
  }
};
for (const name of ["demo", "requests", "hour", "improved", "turns", "stream", "indicators", "rse"]) {
  require("../docs/" + name + ".js");
}
const {create, draw, label} = window.AREBIC_INDICATORS;

// Vehicle-local coordinates. Verify front and rear, on and off, no drift
// when the viewer seeks backwards or pauses on a half-second boundary.
function bulbs(mask, time) {
  const points = [];
  const c = {save() {}, restore() {}, fill() {}, stroke() {}, beginPath() {},
    arc(x, y) { points.push([Math.sign(x), y < 10 ? "front" : "back"]); }};
  draw(c, 20, 7, mask, time);
  return points.filter((_, i) => i % 2);
}
assert.deepEqual(bulbs(1, 3), [[1, "front"], [1, "back"]]);
assert.deepEqual(bulbs(2, 3.5), []);
assert.deepEqual(bulbs(2, 3), [[-1, "front"], [-1, "back"]]);
assert.equal(bulbs(3, 4).length, 4);
assert.deepEqual(bulbs(0, 3), []);
assert.deepEqual([0, 1, 2, 3].map(label), ["", "우측", "좌측", "양쪽"]);

// The vehicle changes left before a right turn. Missing observations break
// continuity. Curvature by itself does not activate the indicators.
const lanes = ["a_0", "a_0", "a_1", "a_1", ":j_1_0", ":j_1_0", "b_0", null, "b_1"];
const local = {step: .5, turns: {":j_1_0": 1}, frames: lanes.map((lane, i) =>
  [(i + 1) / 2, 0, lane ? [["v5", 0, 0, i * 15, 1, false, false, 0, lane]] : []])};
const test = create(local);
assert.deepEqual(local.frames.map((row, i) => row[2].map(car => test(car, i))),
  [[2], [2], [2], [1], [1], [1], [0], [], [0]]);
const car = local.frames[0][2][0];
assert(test.estimated(car, 0));
car[7] = 1;
assert.equal(test(car, 0), 1);
assert(!test.estimated(car, 0));
car[7] = 4;
assert.equal(test(car, 0), 3);
car[7] = 0;

// Same fixture as test_indicators.py, including a turn across two minutes.
const packed = {step:.5, chunks:["test"], stream:true, frames:Array.from({length:240}, (_, i) => [(i + 1) / 2])};
window.AREBIC_TURNS.test = Buffer.from("058007200b404577602f6500", "hex").toString("base64");
const lookup = create(packed);
delete window.AREBIC_TURNS.test;
assert.deepEqual([6, 7, 10, 11, 20, 21, 119, 120, 222, 223].map(i => lookup(car, i)),
                 [0, 2, 2, 1, 1, 0, 2, 2, 2, 0]);
assert.equal(create(packed)(car, 119), 0);

async function checkExamples() {
  let observed = 0, streams = 0;
  const all = {...window.AREBIC_DEMOS, ...window.AREBIC_REQUESTS};
  for (const [name, r] of Object.entries(all)) {
    if (r.mode === "arebic") {
      const coverage = r.coverage ?? r.map.coverage;
      assert(window.AREBIC_RSE.valid(coverage), name);
      if (r.network !== "single") {
        assert.equal(window.AREBIC_RSE.range(coverage.lanes, {id:"67"}),
                     r.orchestrate || r.hybrid ? "91.44 m" : "28.13–91.44 m");
      }
    }
    const lamp = create(r);
    if (r.stream) {
      streams++;
      assert(window.AREBIC_TURNS[r.chunks.join(".")], name);
    } else {
      for (const [i, f] of r.frames.entries()) for (const v of f[2]) {
        const raw = v[7] & 4 ? 3 : v[7] & 3;
        if (raw) {
          observed++;
          assert.equal(lamp(v, i), raw);
          assert(!lamp.estimated(v, i));
        }
        if (r.network === "single" && v[8].startsWith(":") && !r.turns[v[8]]) assert.equal(lamp(v, i), 0);
      }
    }
    for (const side of [1, 2]) {
      const sample = lamp.example(side, Math.floor(r.frames.length / 2) + 1);
      assert(sample, name + " " + label(side));
      const {id, frame} = sample;
      if (r.stream) await window.AREBIC_STREAM.ensure(r, frame);
      const row = r.frames[frame], car = row[2].find(v => v[0] === id);
      assert(car, name);
      assert.equal(lamp(car, frame), side);
      assert.equal(lamp.estimated(car, frame), !!r.stream || !(car[7] & 7));
      assert.equal(bulbs(side, row[0]).length, 2);
      assert.deepEqual(lamp.example(side, r.frames.length), lamp.example(side, 0));
    }
  }
  assert.equal(Object.keys(all).length, 20);
  assert.equal(streams, 10);
  assert(observed > 0);
  console.log("Verified 20 left/right pairs,", observed, "measured blinker samples");
}

checkExamples().catch(error => { console.error(error); process.exitCode = 1; });
