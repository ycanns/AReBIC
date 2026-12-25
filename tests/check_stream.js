"use strict";

// node tests/check_stream.js [directory]
// Use the browser decoder without a server. An explicit directory also accepts
// a work-in-progress, single-network preview without pooled results.
const assert = require("node:assert/strict");
const {createHash} = require("node:crypto");
const fs = require("node:fs");
const path = require("node:path");
const preview = Boolean(process.argv[2]);
const root = preview ? path.resolve(process.argv[2]) : path.join(__dirname, "../docs");
const loaded = new Set();
global.window = {AREBIC_DEMOS: {}};
global.document = {
  createElement(tag) {
    assert.equal(tag, "script");
    return {remove() {}};
  },
  head: {
    append(script) {
      assert.match(script.src, /^tracks\/[a-f0-9]{20}\.js$/);
      const key = path.basename(script.src, ".js");
      const source = fs.readFileSync(path.join(root, script.src), "utf8");
      const prefix = 'window.AREBIC_STREAM.accept("' + key + '","';
      assert(source.startsWith(prefix) && source.endsWith('");\n'), script.src);
      const payload = source.slice(prefix.length, -4);
      const hash = createHash("sha256").update(Buffer.from(payload, "base64")).digest("hex");
      assert.equal(hash.slice(0, 20), key, script.src);
      loaded.add(key);
      window.AREBIC_STREAM.accept(key, payload);
      script.onload();
    }
  }
};
require(path.join(root, "hour.js"));
if (!preview || fs.existsSync(path.join(root, "improved.js"))) require(path.join(root, "improved.js"));
if (!preview || fs.existsSync(path.join(root, "exits.js"))) require(path.join(root, "exits.js"));
require(path.join(root, "stream.js"));
const {ensure, hydrate} = window.AREBIC_STREAM;

async function checkRecord(record) {
  const {summary, frames, block, chunks, conflicts} = record;
  assert.equal(frames.length, 7200);
  assert.equal(block, 120);
  assert.equal(chunks.length, 60);
  assert.equal(summary.requested, summary.network === "va" ? 17071 : 6494);
  assert.equal(summary.scale, 1);
  assert.equal(summary.duration, 3600);
  assert.equal(summary.step, 0.5);
  assert.match(summary.demand_sha256, /^[a-f0-9]{64}$/);
  assert.equal(summary.requested, summary.not_departed + summary.in_network + summary.arrived);
  assert.equal(conflicts.length, summary.ssam_conflicts);
  if (!preview) {
    assert.equal(record.incidents.length, summary.collisions);
    assert.equal(record.pooled.requested, 3 * summary.requested);
    assert.equal(Object.keys(record.stops).length, summary.network === "va" ? 51 : 11);
    for (const site of Object.values(record.stops)) {
      assert.equal(site.entries, site.rolling + site.stopped);
      assert(site.last_entry_s >= 0 && site.last_entry_s <= summary.duration);
      assert(site.pending >= site.pending_stopped);
    }
  }
  let observed = 0, granted = 0, arrived = 0;
  for (let i = 0; i < frames.length; i++) {
    // Cross all minute boundaries exactly as the player does. Interior
    // frames must already be available synchronously after each ensure.
    if (!i || (i + 1) % block === 0) await ensure(record, i);
    else hydrate(record, i);
    const [time, count, cars, kmh, active] = frames[i];
    assert.equal(time, (i + 1) * 0.5);
    assert(count >= arrived);
    arrived = count;
    assert.equal(cars.length, active);
    if (i > 0) assert.equal(frames[i - 1][2], null);
    if (i + 1 < frames.length) assert.equal(frames[i + 1][2].length, frames[i + 1][4]);
    observed += active;
    let speed = 0;
    for (const car of cars) {
      speed += car[4];
      if (car[6]) granted++;
    }
    // Viewer speed is quantized to 0.1 m/s, the frame mean to 0.01 km/h.
    if (active) assert(Math.abs(speed * 3.6 / active - kmh) < 0.186);
    else assert.equal(kmh, null);
    if (i % block === 0) {
      const ids = new Set();
      for (const [id, x, y, angle, v, cv, grant] of cars) {
        assert.match(id, /^v\d+$/);
        ids.add(id);
        assert(Number.isFinite(x) && Number.isFinite(y) && angle >= 0 && angle < 360 && v >= 0);
        assert.equal(typeof cv, "boolean");
        assert.equal(typeof grant, "boolean");
      }
      assert.equal(ids.size, active);
    }
  }
  assert.equal(arrived, summary.arrived);
  assert.equal(frames.at(-1)[4], summary.in_network);
  assert.equal(observed, summary.ssam_trajectory.records);
  // Grants stay visible across multiple steps until the vehicle clears.
  if (summary.mode === "arebic") assert(summary.grants > 0 && granted >= summary.grants);
  else assert.equal(granted, 0);
  console.log(summary.network, summary.policy, observed, "samples", granted, "granted samples");
}

async function main() {
  const records = Object.values(window.AREBIC_DEMOS);
  const networks = new Set(records.map(record => record.network));
  assert(networks.size);
  if (!preview) assert.deepEqual([...networks].sort(), ["district", "va"]);
  for (const network of networks) {
    const group = records.filter(record => record.network === network);
    for (const [study, manifest, policies] of [
      ["archive", window.AREBIC_HOUR, ["arebic", "fixed", "optimized"]],
      ["pair", window.AREBIC_IMPROVED, ["arebic", "improved"]]
    ]) {
      if (preview && !manifest?.maps?.[network]) continue;
      const rows = group.filter(record => record.study === study);
      assert.deepEqual(rows.map(record => record.policy).sort(), policies);
      assert.equal(new Set(rows.map(record => record.demand_sha256)).size, 1);
      if (study === "pair") {
        const priority = manifest.maps[network].priority.map(node => node.id);
        assert(priority.includes("299") && priority.includes("302"));
        assert(!priority.includes("300"));
        const {exit76, lanes} = manifest.maps[network];
        assert.equal(exit76.length, 2);
        for (const line of exit76) {
          assert(line.length >= 2 && lanes.some(lane => JSON.stringify(lane) === JSON.stringify(line)));
        }
      }
      for (const record of rows) {
        assert.strictEqual(record.map, manifest.maps[network]);
        assert.strictEqual(record.lanes, manifest.maps[network].lanes);
        if (!preview && study === "pair") {
          const {row, q76, slow76} = record.exitStudy;
          assert.equal(row.variant, record.policy === "arebic" ? "baseline" : "improved");
          assert.equal(row.q76.length, record.frames.length);
          const counts = row.q76.map(([a, b]) => a + b);
          assert.deepEqual(q76, counts);
          assert.equal(Math.max(...counts), row.v76_max_stopped_vehicles);
          assert.equal(counts.reduce((sum, count) => sum + count, 0) * record.step, row.v76_stopped_s);
          assert.equal(row.slow76.length, record.frames.length);
          assert.deepEqual(slow76, row.slow76.map(([a, b]) => Math.max(a, b)));
          assert.equal(Math.max(...slow76), row.v76_max_queue_vehicles);
          assert.equal(slow76.filter(n => n >= 2).length * record.step, row.v76_queue_s);
        } else if (study === "archive") {
          assert.equal(record.exitStudy, undefined);
        }
      }
    }
    if (!preview) {
      assert.equal(group.length, 5);
      assert.equal(window.AREBIC_DEMOS[network + "_arebic"].study, "pair");
      assert.equal(window.AREBIC_DEMOS[network + "_archive"].study, "archive");
    }
    for (const record of group) await checkRecord(record);
  }
  assert.equal(loaded.size, new Set(records.flatMap(record => record.chunks)).size);
  if (!preview) assert.equal(fs.readdirSync(path.join(root, "tracks")).filter(n => n.endsWith(".js")).length, loaded.size);
  await assert.rejects(ensure({...records[0]}, 0), /Unknown replay/);
  const minutes = records.reduce((total, record) => total + record.chunks.length, 0);
  if (!preview) assert.equal(minutes, 600);
  console.log("Verified", minutes, "replay minutes in", loaded.size, "unique chunks");
}

main().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
