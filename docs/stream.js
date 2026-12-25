"use strict";

// Public data only. Local replay JSON cannot supply script names or URLs.
// Each file contains one independent minute and works from file:// as well.
(() => {
  const index = window.AREBIC_HOUR;
  if (!index && !window.AREBIC_IMPROVED?.maps) return;
  const demos = window.AREBIC_DEMOS;
  const published = new Set();
  // Queue samples belong to exactly one run. Never attach another policy's
  // time series, or use the playback's rounded coordinates to classify stops.
  function exitStudy(row) {
    const {summary, pooled, frames} = row;
    const variant = summary.policy === "arebic" ? "baseline" : "improved";
    const match = window.AREBIC_EXITS?.rows?.find(item => item.variant === variant &&
      item.network_sha256 === pooled?.network_sha256 &&
      ["network", "seed", "demand_sha256", "arrived", "ssam_conflicts", "collisions", "total_delay_s"]
        .every(k => item[k] === summary[k]));
    if (!match || ![match.q76, match.slow76].every(series =>
      Array.isArray(series) && series.length === frames.length &&
      series.every(pair => Array.isArray(pair) && pair.length === 2 &&
        pair.every(n => Number.isInteger(n) && n >= 0)))) return;
    const q76 = match.q76.map(([a, b]) => a + b);
    const slow76 = match.slow76.map(([a, b]) => Math.max(a, b));
    if (Math.max(...q76) !== match.v76_max_stopped_vehicles ||
        Math.max(...slow76) !== match.v76_max_queue_vehicles ||
        q76.reduce((sum, n) => sum + n, 0) * summary.step !== match.v76_stopped_s ||
        slow76.filter(n => n >= 2).length * summary.step !== match.v76_queue_s) return;
    return {row: match, q76, slow76};
  }
  // A network name alone cannot identify the road layout. Attach the map
  // from the same experiment as the trajectory and keep the old three-way
  // baseline under a separate URL when both studies are available.
  function register(study, manifest) {
    for (const [key, row] of Object.entries(manifest.records)) {
      const network = row.summary.network;
      const map = manifest.maps[network];
      const name = demos[key] ? network + "_archive" : key;
      const {center, lanes, junctions} = map;
      demos[name] = {...row.summary, ...row, center, lanes, junctions, map, study};
      if (study === "pair") demos[name].exitStudy = exitStudy(row);
      published.add(demos[name]);
    }
  }
  if (window.AREBIC_IMPROVED?.maps) register("pair", window.AREBIC_IMPROVED);
  if (index) register("archive", index);

  // Decode each minute to compact typed arrays. Materialize ordinary JS
  // vehicle arrays only for the few frames currently being displayed.
  function decode(bytes, rows) {
    const view = new DataView(bytes);
    const frames = rows.map(row => new Int32Array(row[4] * 4));
    const cursor = new Uint32Array(rows.length);
    let offset = 0;
    while (offset < view.byteLength) {
      const id = view.getUint16(offset, true);
      const first = view.getUint8(offset + 2);
      const end = first + view.getUint8(offset + 3);
      if (end <= first || end > rows.length) throw new Error("Invalid track length");
      let x = view.getInt32(offset + 4, true), y = view.getInt32(offset + 8, true);
      offset += 12;
      for (let tick = first; tick < end; tick++) {
        if (tick > first) {
          x += view.getInt8(offset++);
          y += view.getInt8(offset++);
        }
        const heading = view.getUint16(offset, true), speed = view.getUint8(offset + 2);
        offset += 3;
        const target = frames[tick];
        let p = cursor[tick];
        target[p++] = id;
        target[p++] = x;
        target[p++] = y;
        target[p++] = heading | (speed << 16);
        cursor[tick] = p;
      }
    }
    if (frames.some((a, i) => a.length !== cursor[i])) throw new Error("Vehicle count mismatch");
    return frames;
  }

  const pending = new Map(), cache = new Map(), ready = new Map();
  function accept(key, b64) {
    const entry = pending.get(key);
    if (!entry) return;
    pending.delete(key);
    entry(b64);
  }

  function read(key) {
    if (!/^[0-9a-f]{20}$/.test(key)) throw new Error("Invalid replay ID");
    return new Promise((resolve, reject) => {
      const script = document.createElement("script");
      pending.set(key, resolve);
      script.src = "tracks/" + key + ".js";
      script.onload = script.onerror = () => {
        script.remove();
        if (pending.delete(key)) reject(new Error("Missing trajectory data"));
      };
      document.head.append(script);
    });
  }

  async function unpack(record, block, key) {
    const encoded = await read(key);
    const bytes = Uint8Array.fromBase64 ? Uint8Array.fromBase64(encoded)
      : Uint8Array.from(atob(encoded), c => c.charCodeAt(0));
    const stream = new Blob([bytes]).stream().pipeThrough(new DecompressionStream("gzip"));
    const raw = await new Response(stream).arrayBuffer();
    return decode(raw, record.frames.slice(block * record.block, (block + 1) * record.block));
  }

  function minute(record, block) {
    const key = record.chunks[block];
    if (!cache.has(key)) {
      const job = unpack(record, block, key);
      cache.set(key, job);
      const release = result => {
        if (cache.get(key) !== job) return;
        if (result) ready.set(key, result);
        else cache.delete(key);
        for (const other of cache.keys()) {
          // Older pending requests may finish after a policy change or seek.
          // Count decoded minutes only and evict by use, not completion time.
          if (ready.size <= 3) break;
          if (ready.has(other)) {
            cache.delete(other);
            ready.delete(other);
          }
        }
      };
      job.then(release, () => release(null));
    }
    const result = cache.get(key);
    cache.delete(key);
    cache.set(key, result);
    return result;
  }

  function carsAt(sample) {
    const vehicles = [];
    for (let i = 0; i < sample.length; i += 4) {
      const id = sample[i], state = sample[i + 3];
      vehicles.push(["v" + (id & 32767), sample[i + 1] / 10, sample[i + 2] / 10,
                     (state & 32767) / 10, (state >>> 16) / 10, !!(id & 32768), !!(state & 32768)]);
    }
    return vehicles;
  }

  let generation = 0;
  const visible = new Set();
  function hydrate(record, frame) {
    ++generation;
    if (!published.has(record)) return;
    const block = Math.floor(frame / record.block);
    const last = Math.min(frame + 1, record.frames.length - 1);
    const next = Math.floor(last / record.block);
    const a = ready.get(record.chunks[block]), b = ready.get(record.chunks[next]);
    if (!a || !b) return;
    for (const row of visible) {
      if (row !== record.frames[frame] && row !== record.frames[last]) row[2] = null;
    }
    visible.clear();
    for (let i = frame; i <= last; i++) {
      const row = record.frames[i];
      const samples = i < (block + 1) * record.block ? a : b;
      if (!row[2]) row[2] = carsAt(samples[i % record.block]);
      visible.add(row);
    }
    if (frame % record.block >= record.block * .7 && record.chunks[block + 1]
        && !cache.has(record.chunks[block + 1])) {
      minute(record, block + 1).catch(() => {}); // Retry normally at the boundary.
    }
  }

  async function ensure(record, frame) {
    if (!published.has(record) || !Number.isInteger(frame) || !record.frames[frame]) {
      throw new Error("Unknown replay or frame");
    }
    const ticket = ++generation;
    const block = Math.floor(frame / record.block);
    const next = Math.floor(Math.min(frame + 1, record.frames.length - 1) / record.block);
    await Promise.all([minute(record, block), minute(record, next)]);
    if (ticket === generation) hydrate(record, frame);
  }

  window.AREBIC_STREAM = {accept, ensure, hydrate};
})();
