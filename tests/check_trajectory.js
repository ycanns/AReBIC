"use strict";

// node tests/check_trajectory.js
// Use the real archived trips, including a collision jump and a missing
// stretch across a minute boundary. Never mutate or prefill the recordings.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const reads = [];
global.window = {AREBIC_DEMOS: {}};
global.document = {
  createElement: () => ({remove() {}}),
  head: {
    append(script) {
      assert.match(script.src, /^tracks\/[a-f0-9]{20}\.js$/);
      const key = path.basename(script.src, ".js");
      reads.push(key);
      setImmediate(() => {
        const src = fs.readFileSync(path.join(__dirname, "../docs", script.src), "utf8");
        window.AREBIC_STREAM.accept(key, src.split('","')[1].slice(0, -4));
        script.onload();
      });
    }
  }
};
require("../docs/hour.js");
require("../docs/improved.js");
require("../docs/stream.js");
const {ensure, hydrate, trajectory} = window.AREBIC_STREAM;
const {district_archive: archive, district_arebic: pair, va, va_archive: oldVA} = window.AREBIC_DEMOS;

async function main() {
  await assert.rejects(trajectory({...archive}, "v1", 359, assert.fail), /Unknown replay/);
  await assert.rejects(trajectory(archive, "v1", -1, assert.fail), /Unknown replay/);
  await assert.rejects(trajectory(archive, "v32768", 359, assert.fail), /Unknown vehicle/);
  await trajectory(archive, "v1", 359, assert.fail, () => false);
  assert.equal(reads.length, 0);

  // Fill the three playback cache slots, then follow a seven-minute trip.
  await ensure(archive, 120);
  await ensure(archive, 359);
  const visible = archive.frames[359][2];
  const updates = [];
  await trajectory(archive, "v1", 359, points => updates.push(points));
  assert.strictEqual(archive.frames[359][2], visible);
  assert.equal(archive.frames.filter(row => row[2]).length, 2);
  assert.equal(updates.length, 7);
  assert.deepEqual(updates[0].map(p => p[0]), Array.from({length:120}, (_, i) => 240 + i));
  const trip = updates.at(-1);
  assert.deepEqual(trip[0].slice(0, 3), [6, 1303, 1571.6]);
  assert.deepEqual(trip.at(-1).slice(0, 3), [828, 1576.8, 4974.4]);
  assert.equal(trip.length, 823);
  for (const [i, points] of updates.entries()) {
    assert(points[0][0] <= 359 && points.at(-1)[0] >= 359);
    if (i) assert(points.length > updates[i - 1].length);
    assert.deepEqual(points, trip.slice(points[0][0] - 6, points.at(-1)[0] - 5));
  }
  for (const frame of [120, 240, 360]) {
    hydrate(archive, frame);
    assert(archive.frames[frame][2], "playback minute evicted by trajectory");
  }
  assert.deepEqual(reads.slice().sort(), archive.chunks.slice(0, 7).sort());

  // Compare every sample, including stationary periods, with normal playback.
  let stops = 0;
  for (let t = 5; t <= 829; ++t) {
    await ensure(archive, t);
    const car = archive.frames[t][2].find(row => row[0] === "v1");
    if (t === 5 || t === 829) assert.equal(car, undefined);
    else {
      const point = trip[t - 6], prev = trip[t - 7];
      assert.deepEqual(point, [t, car[1], car[2], car[4]]);
      if (prev && point[1] === prev[1] && point[2] === prev[2]) ++stops;
    }
  }
  assert.equal(stops, 27);

  // An in-flight read may be shared with playback. Deselecting the vehicle
  // keeps that read available to the player but prevents any stale callback.
  const before = reads.length;
  let current = true;
  const stale = trajectory(pair, "v1", 359, assert.fail, () => current);
  const seek = ensure(pair, 359);
  current = false;
  await Promise.all([stale, seek]);
  assert.deepEqual(reads.slice(before), pair.chunks.slice(2, 4));
  assert(pair.frames[359][2]);
  current = true;
  await trajectory(pair, "v1", 359, () => { current = false; }, () => current);
  assert.equal(reads.length, before + 2);
  let other;
  await trajectory(pair, "v1", 359, points => { other = points; });
  assert.deepEqual(other.at(-1).slice(0, 3), [785, 1573, 4976.1]);
  assert.notDeepEqual(other, trip);
  assert(archive.frames.every(row => row[2] === null));

  // Stop after the first update to isolate the discontinuity in this minute.
  for (const [record, id, frame, edge] of [
    [va, "v4642", 5202, -1], [va, "v4642", 5203, 0],
    [oldVA, "v6964", 5984, -1], [oldVA, "v6964", 6002, 0]
  ]) {
    let points;
    await trajectory(record, id, frame, rows => { points = rows; }, () => !points);
    assert(points.length > 1);
    assert.equal(points.at(edge)[0], frame);
  }
  let missing;
  await trajectory(oldVA, "v6964", 6000, rows => { missing = rows; });
  assert.deepEqual(missing, []);
  console.log("Verified archived vehicle trajectories, playback isolation, cancellation and teleports");
}

main().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
