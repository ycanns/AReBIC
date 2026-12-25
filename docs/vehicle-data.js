"use strict";

(() => {
  // Each published run is sorted by vehicle, then by frame. Keep only the
  // last decoded index and use a lower bound to find one vehicle's events.
  let cached;
  function archived(record, id) {
    if (!Array.isArray(record.chunks) || !/^v(0|[1-9]\d*)$/.test(id)) return [];
    const text = window.AREBIC_VEHICLE_EVENTS?.[record.chunks.join(".")];
    if (typeof text !== "string" || !text) return [];
    if (cached?.text !== text) {
      let bytes;
      try { bytes = atob(text); } catch { return []; }
      if (bytes.length % 8) return [];
      cached = {text, bytes};
    }
    const {bytes} = cached;
    const word = i => bytes.charCodeAt(i) | bytes.charCodeAt(i + 1) << 8;
    const vehicle = Number(id.slice(1));
    let low = 0, high = bytes.length / 8;
    while (low < high) {
      const mid = Math.floor((low + high) / 2);
      if (word(mid * 8) < vehicle) low = mid + 1;
      else high = mid;
    }
    const rows = [];
    for (let i = low * 8; i < bytes.length && word(i) === vehicle; i += 8) {
      rows.push([word(i + 2), String(word(i + 4)), word(i + 6)]);
    }
    return rows;
  }

  // Earlier local replays have no event log. Use recorded requests and
  // permission transitions only. A plan rank or nearby RSE is not a grant.
  function legacy(record, id) {
    const single = (record.network ?? "single") === "single";
    const signals = new Set(single ? ["J"] : Object.keys(record.summary?.grants_by_signal ?? {}));
    const approaches = new Map();
    if (Array.isArray(record.junctions)) {
      for (const node of record.junctions) if (node && !node.priority) signals.add(String(node.id));
    }
    if (Array.isArray(record.coverage?.lanes)) {
      for (const lane of record.coverage.lanes) {
        if (typeof lane?.junction !== "string") continue;
        signals.add(lane.junction);
        if (lane.lane && lane.lane === lane.target) approaches.set(lane.lane, lane.junction);
      }
    }
    const rows = [], seen = new Map(), contacts = new Map();
    let previous;
    for (const [frame, [time, , vehicles]] of record.frames.entries()) {
      const car = vehicles?.find(v => v[0] === id);
      if (!car) {
        previous = null;
        continue;
      }
      const lane = car[8], plan = car[10];
      const continuous = previous && Math.hypot(car[1] - previous[1], car[2] - previous[2])
        <= 24 * (time - record.frames[frame - 1][0]);
      seen.set(time, frame);
      if (record.mode === "arebic") {
        const junction = plan?.[0] ?? (single ? "J" : approaches.get(lane));
        const first = seen.get(plan?.[2]);
        if (junction && first !== undefined && contacts.get(junction) !== first) {
          signals.add(junction);
          rows.push([first, junction, 0]);
          contacts.set(junction, first);
        }
        if (junction && car[6] && (seen.size === 1 || (continuous && !previous[6]))) {
          rows.push([frame, junction, 1]);
        }
      }
      // An internal lane split is still the same crossing. Numeric node
      // names alone cannot distinguish a VA signal from a priority node.
      const entered = /^:(J|\d+)_/.exec(lane)?.[1];
      if (continuous && previous[8] && !previous[8].startsWith(":") && signals.has(entered)) {
        rows.push([frame, entered, 2]);
      }
      previous = car;
    }
    return rows;
  }

  function events(record, streamed, id) {
    // Only the viewer can identify a bundled stream. Locally supplied
    // stream/chunks properties never select a public run's event index.
    let rows;
    if (streamed === true) rows = archived(record, id);
    else if (Object.hasOwn(record, "vehicle_events")) {
      const index = record.vehicle_events;
      rows = index && Object.hasOwn(index, id) ? index[id] : [];
    } else rows = legacy(record, id);
    if (!Array.isArray(rows)) return [];
    const result = [];
    for (const row of rows) {
      if (!Array.isArray(row) || row.length !== 3) continue;
      const [frame, junction, type] = row;
      if (!Number.isInteger(frame) || frame < 0 || frame >= record.frames.length ||
          typeof junction !== "string" || !/^(J|\d+)$/.test(junction) ||
          ![0, 1, 2].includes(type) || (record.mode === "fixed" && type !== 2)) continue;
      result.push({frame, junction, type});
    }
    return result.sort((a, b) => a.frame - b.frame || a.type - b.type);
  }

  window.AREBIC_VEHICLE_DATA = {events};
})();
