"use strict";

// node tests/check_traffic.js
const assert = require("node:assert/strict");
global.window = {};
require("../docs/traffic.js");
const {prepare} = window.AREBIC_TRAFFIC;

// Unevenly spaced samples, simultaneous entries, an exact minute boundary
// and a gap longer than the window. A measured zero differs from no data.
const frames = [.3, 1.1, 36, 60.3, 61.1, 121.2].map(t => [t, 0, []]);
const traffic = {lane_km: 4.5, entries: [0, 0, 2, 3, 3, 5],
  junctions: {"67": [0, 1, 1, 4], "68": []}};
const local = prepare({frames, traffic}, false);
assert.equal(local.laneKm, 4.5);
assert.deepEqual(local.network.total, [2, 2, 3, 5, 5, 6]);
assert.deepEqual(local.network.recent, [2, 2, 3, 3, 3, 1]);
const selected = local.junction("67");
assert.deepEqual(selected.total, [1, 3, 3, 3, 4, 4]);
assert.deepEqual(selected.recent, [1, 3, 3, 2, 1, 0]);
assert.equal(local.junction("67"), selected);
assert.deepEqual(local.junction("68").recent, [0, 0, 0, 0, 0, 0]);
assert.deepEqual(local.junction("67"), selected);
assert.equal(local.junction("69"), null);
assert.equal(local.junction("constructor"), null);

// A local JSON file never inherits data from a matching public chunk key.
const legacy = {stream: true, chunks: ["a", "b"], frames: [
  [.5, 0, [["v1"]]], [60, 1, [["v2"]]], [60.5, 2, []]
]};
window.AREBIC_TRAFFIC_DATA = {"a.b": traffic};
const old = prepare(legacy, false);
assert.equal(old.laneKm, null);
assert.equal(old.junction("67"), null);
assert.deepEqual(old.network, {total: [1, 2, 2], recent: [1, 2, 1]});
assert.equal(prepare({frames: [[.5, 0, [["v1"]]], [1, 0, []]]}, false).network, null);
assert.deepEqual(prepare({...legacy, frames}, true).network, local.network);
assert.equal(prepare({...legacy, chunks: ["b", "a"]}, true).network, null);
for (const bad of [null, [1, 0], [0, 6], [2.5], ["0"], [-1]]) {
  const invalid = prepare({frames, traffic: {lane_km: -1, entries: bad, junctions: {J: bad}}}, false);
  assert.equal(invalid.laneKm, null);
  assert.equal(invalid.network, null);
  assert.equal(invalid.junction("J"), null);
}

// Compare all shipped series against the matching run, without fetching
// compressed track chunks or using the pooled three-seed totals.
for (const name of ["demo", "requests", "hour", "improved", "stream", "traffic-data"]) {
  require("../docs/" + name + ".js");
}
const demos = {...window.AREBIC_DEMOS, ...window.AREBIC_REQUESTS};
assert.equal(Object.keys(demos).length, 20);
for (const [name, r] of Object.entries(demos)) {
  const view = prepare(r, !!r.stream);
  assert(view.laneKm > 0, name);
  assert.equal(view.network.total.at(-1), r.summary.departed, name);
  if (!r.summary.teleports) {
    for (const [i, [, arrived, cars, , active]] of r.frames.entries()) {
      assert.equal(view.network.total[i], arrived + (r.stream ? active : cars.length), name);
    }
  }
  if (r.network === "single") {
    const entered = new Set(), junction = view.junction("J");
    for (const [i, [, , cars]] of r.frames.entries()) {
      for (const car of cars) if (car[8].startsWith(":J_")) entered.add(car[0]);
      assert.equal(junction.total[i], entered.size, name);
    }
  }
  const map = r.map ?? window.AREBIC_IMPROVED.maps[r.network];
  const nodes = r.network === "single" ? [{id: "J"}] : [...map.junctions, ...map.priority];
  for (const {id} of nodes) {
    const node = view.junction(id);
    assert(node, name + " " + id);
    if (r.stops?.[id]) assert.equal(node.total.at(-1), r.stops[id].entries, name + " " + id);
    assert.equal(node.recent.length, r.frames.length);
    const span = 60 / (r.replay_step ?? r.step);
    assert(node.recent.every((n, i) => n === node.total[i] - (node.total[i - span] ?? 0)));
  }
}
console.log("Verified rolling and cumulative entry counts across 20 replays");
