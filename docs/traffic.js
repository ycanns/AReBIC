"use strict";

(() => {
  // Entries are sorted, zero-based frame indices. Repeated indices count
  // simultaneous crossings. Keep the full series so seeking never recounts.
  function prepare(record, streamed) {
    const {frames} = record;
    // Only the viewer can identify a bundled stream. An imported replay may
    // contain arbitrary values for its own stream and chunks properties.
    const meta = streamed
      ? window.AREBIC_TRAFFIC_DATA?.[record.chunks.join(".")]
      : record.traffic;
    const laneKm = Number.isFinite(meta?.lane_km) && meta.lane_km > 0 ? meta.lane_km : null;

    function series(entries, legacy = false) {
      if (!legacy && !Array.isArray(entries)) return null;
      const total = [], recent = [];
      let count = 0, start = 0;
      for (const [i, [time, arrived, vehicles]] of frames.entries()) {
        if (legacy) {
          // Older local files have only vehicle conservation. A decrease
          // (e.g. a teleport) makes this reconstruction unreliable.
          const departed = arrived + vehicles.length;
          if (departed < count) return null;
          count = departed;
        } else {
          while (entries[count] === i) count++;
        }
        total.push(count);
        // (time - 60, time], using the actual timestamps, even for replays
        // sampled at a different interval from the simulation step.
        while (start < i && frames[start][0] + 60 <= time) start++;
        recent.push(count - (start ? total[start - 1] : 0));
      }
      // Unconsumed events are malformed, out of order or outside the replay.
      return legacy || count === entries.length ? {recent, total} : null;
    }

    const network = series(meta?.entries, !streamed && meta == null);
    const junctions = meta?.junctions;
    let selected, cached;
    function junction(id) {
      if (id == null || !junctions || typeof junctions !== "object" ||
          Array.isArray(junctions) || !Object.hasOwn(junctions, id)) return null;
      if (id !== selected) {
        selected = id;
        cached = series(junctions[id]);
      }
      return cached;
    }
    return {laneKm, network, junction};
  }

  window.AREBIC_TRAFFIC = {prepare};
})();
