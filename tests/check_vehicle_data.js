"use strict";

// node tests/check_vehicle_data.js
const assert = require("node:assert/strict");
global.window = {};
require("../docs/vehicle-data.js");
const {events} = window.AREBIC_VEHICLE_DATA;
const marker = (frame, junction, type) => ({frame, junction, type});

// The VA ID, signal and frame need both little-endian bytes. Preserve
// repeated grants and simultaneous contact/grant events for the same ID.
const bytes = Buffer.alloc(6 * 8);
[
  [0, 1, 67, 0], [256, 300, 320, 0], [256, 300, 320, 1],
  [256, 302, 320, 1], [256, 310, 320, 2], [257, 1, 96, 2]
].flat().forEach((n, i) => bytes.writeUInt16LE(n, i * 2));
window.AREBIC_VEHICLE_EVENTS = {"a.b": bytes.toString("base64"), "b.a": "AQ=="};
const stream = {mode:"arebic", stream:true, chunks:["a", "b"], frames:Array(360)};
assert.deepEqual(events(stream, true, "v0"), [marker(1, "67", 0)]);
assert.deepEqual(events(stream, true, "v256"), [
  marker(300, "320", 0), marker(300, "320", 1), marker(302, "320", 1), marker(310, "320", 2)
]);
assert.deepEqual(events(stream, true, "v257"), [marker(1, "96", 2)]);
for (const id of ["v1", "v0256", "v258"]) assert.deepEqual(events(stream, true, id), []);
for (const chunks of [["b", "a"], ["a"]]) assert.deepEqual(events({...stream, chunks}, true, "v256"), []);

// A local JSON file cannot opt into published data, even with identical
// chunk names. Missing events in an explicit index must stay missing.
const plan = ["67", 80, 0.5, 0, null, "?"];
const car = (lane, granted, request, x = 0) =>
  ["v256", x, 0, 0, 0, false, granted, 0, lane, 0, request];
const local = {...stream, network:"va", junctions:[{id:"67"}, {id:"302", priority:true}],
  frames:[
    car("v75_0", false), car("v75_0", false, plan),
    car("v75_0", true, plan), car("v75_0", false, plan), car("v75_0", true, plan),
    car(":67_1_0", true), car(":67_2_0", true), car("v76_0", false),
    car(":302_0_0", false), car("v75_0", false), null, car(":67_0_0", false),
    car("v75_0", false), car(":67_0_0", false, null, 90)
  ].map((v, i) => [(i + 1) * .5, 0, v ? [v] : []])};
assert.deepEqual(events(local, false, "v256"), [
  marker(0, "67", 0), marker(2, "67", 1), marker(4, "67", 1), marker(5, "67", 2)
]);
assert.deepEqual(events({...local, mode:"fixed"}, false, "v256"), [marker(5, "67", 2)]);
assert.deepEqual(events({...local, vehicle_events:{}}, false, "v256"), []);
const exact = {...local, vehicle_events:{v256:[
  [5, "67", 2], [1, "67", 1], [0, "67", 0], [3, "67", 1],
  null, [0, "67", 3], [-1, "67", 2], [14, "67", 2], [2, {}, 0]
]}};
assert.deepEqual(events(exact, false, "v256"), [
  marker(0, "67", 0), marker(1, "67", 1), marker(3, "67", 1), marker(5, "67", 2)
]);

require("../docs/demo.js");
require("../docs/requests.js");
const examples = {...window.AREBIC_DEMOS, ...window.AREBIC_REQUESTS};
for (const record of Object.values(examples)) {
  let grants = 0;
  for (const [id, rows] of Object.entries(record.vehicle_events)) {
    const observed = events(record, false, id);
    assert.deepEqual(observed, rows.map(row => marker(...row)));
    grants += observed.filter(e => e.type === 1).length;
  }
  assert.equal(grants, record.summary.grants);
}
const {vehicle_events, ...legacy} = examples.single_requests;
assert.deepEqual(events(legacy, false, "v0"), vehicle_events.v0.map(row => marker(...row)));
const {vehicle_events: unused, ...noPlans} = examples.unequipped;
assert.deepEqual(events(noPlans, false, "v0").map(e => e.type), [1, 2]);

require("../docs/hour.js");
require("../docs/improved.js");
require("../docs/vehicle-events.js");
require("../docs/stream.js");
const records = Object.values(window.AREBIC_DEMOS).filter(r => r.stream);
assert.equal(records.length, 10);
let total = 0;
for (const record of records) {
  const entries = new Map(Object.keys(record.stops).map(j => [j, 0]));
  let grants = 0;
  for (let n = 0; n < record.summary.requested; ++n) {
    let previous = -1;
    for (const {frame, junction, type} of events(record, true, "v" + n)) {
      assert(frame >= previous && frame < record.frames.length);
      assert(entries.has(junction));
      if (record.mode === "fixed") assert.equal(type, 2);
      if (type === 1) ++grants;
      if (type === 2) entries.set(junction, entries.get(junction) + 1);
      previous = frame;
      ++total;
    }
  }
  assert.equal(grants, record.summary.grants);
  for (const [id, n] of entries) assert.equal(n, record.stops[id].entries);
}
console.log("Verified", total, "archived vehicle events,", Object.keys(examples).length, "short replays and legacy data");
