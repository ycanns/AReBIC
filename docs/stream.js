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
  function decode(bytes, rows, selected) {
    const view = new DataView(bytes);
    const frames = rows.map(row => selected === undefined ? new Int32Array(row[4] * 4) : []);
    const cursor = new Uint32Array(rows.length);
    let offset = 0;
    while (offset < view.byteLength) {
      const id = view.getUint16(offset, true);
      const first = view.getUint8(offset + 2);
      const end = first + view.getUint8(offset + 3);
      if (end <= first || end > rows.length) throw new Error("Invalid track length");
      if (selected !== undefined && (id & 32767) !== selected) {
        // Skip other trips without allocating all vehicles for this minute.
        // One 15-byte absolute pose followed by 5-byte deltas (hourly._pack).
        offset += 15 + 5 * (end - first - 1);
        if (offset > view.byteLength) throw new Error("Truncated track");
        continue;
      }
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
        if (pending.get(key) === resolve) {
          pending.delete(key);
          reject(new Error("Missing trajectory data"));
        }
      };
      document.head.append(script);
    });
  }

  async function inflate(key) {
    const encoded = await read(key);
    const bytes = Uint8Array.fromBase64 ? Uint8Array.fromBase64(encoded)
      : Uint8Array.from(atob(encoded), c => c.charCodeAt(0));
    const stream = new Blob([bytes]).stream().pipeThrough(new DecompressionStream("gzip"));
    return new Response(stream).arrayBuffer();
  }

  // A seek and a trajectory request may need the same file concurrently.
  // Share that work, but only playback may promote a minute into the LRU.
  const inflating = new Map();
  async function unpack(record, block, key, selected) {
    if (!inflating.has(key)) {
      inflating.set(key, inflate(key).finally(() => inflating.delete(key)));
    }
    const raw = await inflating.get(key);
    return decode(raw, record.frames.slice(block * record.block, (block + 1) * record.block), selected);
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

  async function tripMinute(record, block, vehicle) {
    const key = record.chunks[block];
    const rows = await (cache.get(key) || unpack(record, block, key, vehicle));
    return rows.map((sample, tick) => {
      for (let i = 0; i < sample.length; i += 4) {
        if ((sample[i] & 32767) === vehicle) {
          return [block * record.block + tick, sample[i + 1] / 10, sample[i + 2] / 10,
                  (sample[i + 3] >>> 16) / 10];
        }
      }
      return null;
    });
  }

  // Start at the clicked frame and expand one minute at a time in each
  // direction. A missing sample or a jump (same limit as position in the
  // viewer) terminates that side of the trip, even at a minute boundary.
  async function trajectory(record, id, frame, onUpdate, isCurrent = () => true) {
    if (!published.has(record) || !Number.isInteger(frame) || !record.frames[frame]) {
      throw new Error("Unknown replay or frame");
    }
    if (typeof id !== "string" || !/^v(0|[1-9]\d*)$/.test(id) || Number(id.slice(1)) >= 32768) {
      throw new Error("Unknown vehicle ID");
    }
    if (!isCurrent()) return;
    const vehicle = Number(id.slice(1)), block = Math.floor(frame / record.block);
    const samples = await tripMinute(record, block, vehicle);
    if (!isCurrent()) return;
    const origin = samples[frame % record.block];
    if (!origin) {
      onUpdate([]);
      return;
    }
    let points = [origin];
    const limit = 24 * record.step;
    const queue = [];
    function extend(rows, minute, direction) {
      let last = direction < 0 ? points[0] : points[points.length - 1];
      let i = last[0] + direction - minute * record.block;
      const added = [];
      while (i >= 0 && i < rows.length) {
        const next = rows[i];
        if (!next) break;
        const dx = next[1] - last[1], dy = next[2] - last[2];
        if (dx * dx + dy * dy > limit * limit) break;
        added.push(next);
        last = next;
        i += direction;
      }
      if (added.length) points = direction < 0 ? added.reverse().concat(points) : points.concat(added);
      if ((i < 0 || i >= rows.length) && record.chunks[minute + direction]) {
        queue.push([minute + direction, direction]);
      }
      return added.length > 0;
    }
    extend(samples, block, -1);
    extend(samples, block, 1);
    onUpdate(points);
    while (queue.length && isCurrent()) {
      const [minute, direction] = queue.shift();
      const rows = await tripMinute(record, minute, vehicle);
      if (!isCurrent()) return;
      if (extend(rows, minute, direction)) onUpdate(points);
    }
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

  window.AREBIC_STREAM = {accept, ensure, hydrate, trajectory};
})();
