"use strict";

// node tests/check_od.js
const assert = require("node:assert/strict");
global.window = {};
require("../docs/od.js");
const {prepare} = window.AREBIC_ENDPOINTS;

// One road is both an origin and a destination, with distinct coordinates
// and counts. Requests may precede insertion and some never depart.
const od = {
  origins: [
    {id:"v4", x:0, y:2, due:[0, 0, 3], actual:[1, 2]},
    {id:"v5", x:1, y:3, due:[2], actual:[2]}
  ],
  destinations: [{id:"v4", x:8, y:3, due:[0, 0, 2, 3], actual:[2, 3]}]
};
const local = {frames:[[.5, 0, []], [1, 0, [[]]], [1.5, 1, [[], []]], [2, 2, [[]]]],
  summary:{requested:4, departed:3, arrived:2}, od};
const original = structuredClone(local);
const view = prepare(local, false);
assert.equal(view.total, 4);
assert.equal(view.peak, 4);
const [origin, second, destination] = view.points;
assert.deepEqual(origin, {key:"O:v4", id:"v4", kind:"O", x:0, y:2, total:3, due:2, actual:0});
assert.deepEqual(destination, {key:"D:v4", id:"v4", kind:"D", x:8, y:3, total:4, due:2, actual:0});
view.points.reverse();
for (const i of [3, 1, 0, 2, 1, 3]) {
  view.update(i);
  assert.equal(origin.due, i === 3 ? 3 : 2);
  assert.equal(origin.actual, Math.min(2, i));
  assert.equal(second.actual, i >= 2 ? 1 : 0);
  assert.equal(destination.actual, [0, 0, 1, 2][i]);
  assert.equal(destination.due, [2, 2, 3, 4][i]);
}
assert.deepEqual(local, original);

// A local JSON file cannot select a bundled sidecar, or vice versa.
const legacy = {stream:true, chunks:["a", "b"], frames:local.frames};
window.AREBIC_OD = {"a.b": od};
assert.equal(prepare(legacy, false), null);
assert.equal(prepare({...legacy, od:null}, false), null);
assert.equal(prepare({...legacy, od:null}, true).total, 4);
assert.equal(prepare({...legacy, od, chunks:["b", "a"]}, true), null);
assert.equal(prepare({...local, summary:{requested:5}}, false), null);
for (const change of [
  {id:""}, {id:"v5"}, {x:NaN}, {y:Infinity}, {due:null}, {actual:[1, 0]},
  {actual:[-1]}, {actual:[4]}, {actual:[2.5]}, {actual:[1, 1, 2]}, {actual:["1"]},
  {actual:[1, 2, 3, 3]}, {due:[0, 1, 3]}, {due:[0, 3, 0]}, {due:[0, 0, 4]}
]) {
  const invalid = structuredClone(od);
  Object.assign(invalid.origins[0], change);
  assert.equal(prepare({frames:local.frames, od:invalid}, false), null);
}
const impossible = structuredClone(od);
impossible.destinations[0].actual = [0, 2];
assert.equal(prepare({...local, od:impossible}, false), null);

for (const name of ["demo", "requests", "hour", "improved", "stream", "traffic-data", "traffic", "od-data"]) {
  require("../docs/" + name + ".js");
}
const demos = {...window.AREBIC_DEMOS, ...window.AREBIC_REQUESTS};
assert.equal(Object.keys(demos).length, 20);
let frames = 0;
for (const [name, record] of Object.entries(demos)) {
  const streamed = !!record.stream;
  const endpoints = prepare(record, streamed);
  assert(endpoints, name);
  const departures = window.AREBIC_TRAFFIC.prepare(record, streamed).network.total;
  const {points, peak, total} = endpoints;
  assert.equal(total, record.summary.requested, name);
  assert.equal(peak, Math.max(...points.map(p => p.total)), name);
  assert.equal(new Set(points.map(p => p.key)).size, points.length, name);
  let departed, arrived;
  for (const [i, row] of record.frames.entries()) {
    endpoints.update(i);
    let from = 0, to = 0;
    departed = arrived = 0;
    for (const p of points) {
      assert(0 <= p.actual && p.actual <= p.due && p.due <= p.total, name);
      if (p.kind === "O") {
        from += p.due;
        departed += p.actual;
      } else {
        assert.equal(p.kind, "D");
        to += p.due;
        arrived += p.actual;
      }
    }
    assert.equal(from, to, name);
    assert.equal(departed, departures[i], name);
    assert.equal(arrived, row[1], name);
    if (!record.summary.teleports) {
      assert.equal(departed - arrived, streamed ? row[4] : row[2].length, name);
    }
    ++frames;
  }
  assert(points.every(p => p.due === p.total), name);
  assert.equal(total - departed, record.summary.not_departed, name);
  assert.equal(departed - arrived, record.summary.in_network, name);
}
console.log("Verified origin and destination counts at", frames, "frames across 20 replays");
