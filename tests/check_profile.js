"use strict";

const assert = require("node:assert/strict");
global.window = {};
require("../docs/vehicle-profile.js");
const {samples, visits} = window.AREBIC_PROFILE;

// Preserve signed values, including a measured zero, and use m/s rather
// than the displayed km/h when differentiating older speed records.
const timed = samples([[0], [.5], [.75], [1], [2], [2.5]], [
  [0, 1, 2, 10], [1, 2, 3, 8], [2, 3, 4, 9], [3, 4, 5, 11, 0], [5, 9, 9, 15]
]);
assert.deepEqual(timed.map(r => r.acceleration), [null, -4, 4, 0, null]);
assert.equal(timed[1].speed, 28.8);
assert.equal(timed[2].time, .75);

const log = [[0, "67", 0], [0, "67", 1], [3, "67", 1], [4, "102", 0],
  [5, "67", 2], [8, "102", 1], [10, "102", 2], [15, "67", 0], [18, "67", 1]];
const groups = visits(log.map(([frame, junction, type]) => ({frame, junction, type})));
assert.deepEqual(groups.map(g => g.junction), ["67", "102", "67"]);
assert.deepEqual(groups.map(g => g.events.map(e => e.frame)), [[0, 0, 3, 5], [4, 8, 10], [15, 18]]);
assert.equal(visits([{junction:"J", type:2}, {junction:"J", type:2}]).length, 2);
console.log("Verified speed units, measured and derived acceleration, gaps, regrants and return visits");
