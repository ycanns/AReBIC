"use strict";

// Public data only. Local replay JSON cannot supply script names or URLs.
// Each file contains one independent minute and works from file:// as well.
(() => {
  const index = window.AREBIC_HOUR;
  if (!index) return;
  const demos = window.AREBIC_DEMOS;
  window.AREBIC_JUNCTIONS = {};
  window.AREBIC_MARKINGS = {};
  for (const [network, map] of Object.entries(index.maps)) {
    window.AREBIC_JUNCTIONS[network] = map.junctions;
    window.AREBIC_MARKINGS[network] = map.markings;
  }
  const published = new Set();
  // The optional upgrade shares the corresponding base network geometry.
  // Keep the three original records available when it is absent.
  const records = {...index.records};
  for (const network of ["va", "district"]) {
    const key = network + "_improved";
    const row = window.AREBIC_IMPROVED?.records?.[key];
    if (index.maps[network] && row?.summary?.network === network && row.summary.policy === "improved") {
      records[key] = row;
    }
  }
  for (const [key, row] of Object.entries(records)) {
    const {center, lanes, junctions} = index.maps[row.summary.network];
    demos[key] = {...row.summary, ...row, center, lanes, junctions};
    published.add(demos[key]);
  }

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
