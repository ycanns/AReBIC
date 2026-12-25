"use strict";

(() => {
  // Upper bound counts simultaneous events, including the displayed frame.
  // It works in either playback direction and after an arbitrary seek.
  function count(times, frame) {
    let low = 0, high = times.length;
    while (low < high) {
      const mid = Math.floor((low + high) / 2);
      if (times[mid] <= frame) low = mid + 1;
      else high = mid;
    }
    return low;
  }

  function prepare(record, streamed) {
    if (!Array.isArray(record?.frames) || !record.frames.length) return null;
    // Only the viewer identifies a published stream. Never use a local
    // file's stream flag, chunk names or network name to look up side data.
    let od;
    if (streamed === true) {
      if (!Array.isArray(record.chunks) || !record.chunks.length ||
          !record.chunks.every(k => typeof k === "string" && k.length)) return null;
      od = window.AREBIC_OD?.[record.chunks.join(".")];
    } else od = record.od;
    if (!Array.isArray(od?.origins) || !Array.isArray(od.destinations)) return null;

    const size = record.frames.length;
    const valid = times => Array.isArray(times) && times.every((t, i) =>
      Number.isInteger(t) && t >= 0 && t < size && (!i || t >= times[i - 1]));
    const scheduled = new Int32Array(size), moving = new Int32Array(size);
    const points = [], series = [], keys = new Set();
    let peak = 0, total = 0, departed = 0, arrived = 0;
    for (const [kind, nodes, sign] of [["O", od.origins, 1], ["D", od.destinations, -1]]) {
      for (const node of nodes) {
        if (!node || typeof node.id !== "string" || !node.id.trim()) return null;
        const {id, x, y, due, actual} = node;
        const key = kind + ":" + id;
        if (keys.has(key) || !Number.isFinite(x) || !Number.isFinite(y) ||
            !valid(due) || !due.length || !valid(actual) || actual.length > due.length ||
            actual.some((t, i) => t < due[i])) return null;
        keys.add(key);
        for (const t of due) scheduled[t] += sign;
        for (const t of actual) moving[t] += sign;
        if (kind === "O") {
          total += due.length;
          departed += actual.length;
        } else arrived += actual.length;
        peak = Math.max(peak, due.length);
        const point = {key, id, x, y, kind, total: due.length, due: 0, actual: 0};
        points.push(point);
        series.push({point, due, actual});
      }
    }
    // Both sides use the same scheduled departure times. Actual arrivals
    // can lag departures, and some requests may never enter the network.
    let active = 0;
    for (let i = 0; i < size; ++i) {
      active += moving[i];
      if (scheduled[i] || active < 0) return null;
    }
    const summary = record.summary ?? {};
    if (!total || (summary.requested !== undefined && summary.requested !== total) ||
        (summary.departed !== undefined && summary.departed !== departed) ||
        (summary.arrived !== undefined && summary.arrived !== arrived)) return null;

    function update(frame) {
      for (const {point, due, actual} of series) {
        point.due = count(due, frame);
        point.actual = count(actual, frame);
      }
    }
    update(0);
    return {points, peak, total, update};
  }

  window.AREBIC_ENDPOINTS = {prepare};
})();
