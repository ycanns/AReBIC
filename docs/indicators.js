"use strict";

// SUMO right, left and emergency are bits 0, 1 and 2. Historical hourly
// streams have only lane histories, stored separately as inferred intervals.
(() => {
  const label = mask => ["", "우측", "좌측", "양쪽"][mask] || "";
  const actual = car => Number.isInteger(car[7]) && car[7] >= 0
    ? ((car[7] & 4) ? 3 : car[7] & 3) : 0;
  const on = time => Math.floor(time * 2 + 1e-7) % 2 === 0;

  function archived(record, add) {
    const key = record.chunks.join(".");
    const text = window.AREBIC_TURNS?.[key];
    if (!text) return;
    const binary = atob(text);
    const word = i => binary.charCodeAt(i) | (binary.charCodeAt(i + 1) << 8);
    // See arebic.indicators._encode. Frames are global, so a lamp can stay
    // active across a minute boundary without fetching adjacent chunks.
    let id, p = 0;
    while (p < binary.length) {
      const item = word(p);
      p += 2;
      if (item & 0x8000) {
        id = "v" + (item & 32767);
        continue;
      }
      const start = item & 8191, mask = item & 0x2000 ? 2 : 1;
      const detail = (item & 0x4000) ? binary.charCodeAt(p++) : 0xf3;
      const lead = (detail >> 4) === 15 ? null : detail >> 4;
      let after = detail & 15;
      if (after === 15) {
        after = word(p);
        p += 2;
      }
      add(id, start, start + (lead || 0) + after, mask, lead);
    }
  }

  function local(record, add) {
    // SUMO can omit an indicator on instantaneous lane changes and can
    // switch it off before the vehicle leaves a turn. Only fill such gaps
    // for observed lane changes or mapped turn lanes. Never infer a turn
    // from heading drift, a curved through lane or a discontinuity.
    const traces = new Map();
    for (let i = 0; i < record.frames.length; ++i) {
      for (const car of record.frames[i][2]) {
        const id = car[0], lane = car[8];
        if (typeof lane !== "string") continue;
        let seq = traces.get(id);
        if (!seq) traces.set(id, seq = []);
        const old = seq[seq.length - 1];
        if (old && old.lane === lane && old.end === i - 1) old.end = i;
        else seq.push({lane, first:i, end:i});
      }
    }
    for (const [id, seq] of traces) {
      let prev, last = -1;
      for (const span of seq) {
        const {lane, first, end} = span;
        const adjacent = prev?.end === first - 1;
        const edge = lane.slice(0, lane.lastIndexOf("_"));
        const mask = record.turns?.[lane];
        if (adjacent && prev.edge === edge && edge) {
          const n = Number(lane.slice(edge.length + 1)), old = Number(prev.lane.slice(edge.length + 1));
          if (Number.isInteger(n) && Number.isInteger(old) && n !== old) {
            const a = Math.max(last + 1, prev.first, first - Math.floor(1.5 / record.step));
            add(id, a, first, n > old ? 2 : 1, null);
            last = first;
          }
        }
        if (mask === 1 || mask === 2) {
          const lead = adjacent && !prev.lane.startsWith(":") ? Math.floor(7 / record.step) : 0;
          const a = Math.max(last + 1, lead ? prev.first : first, first - lead);
          if (a <= end) add(id, a, end, mask, Math.max(0, first - a));
          last = end;
        }
        prev = {...span, edge};
      }
    }
  }

  function create(record) {
    const intervals = new Map(), examples = [[], [], []];
    function add(id, first, end, mask, lead) {
      let path = intervals.get(id);
      if (!path) intervals.set(id, path = []);
      path.push({first, end, mask});
      // Skip lane changes, split-link continuations and very short forks.
      // Seek just before entry, to an illuminated phase, suitable for replay.
      if (!lead || (end - first - lead) * record.step < .5) return;
      const entry = first + lead;
      for (let i = Math.max(first, entry - Math.round(1.5 / record.step)); i <= entry; ++i) {
        if (!on(record.frames[i][0])) continue;
        if (!record.stream) {
          const car = record.frames[i][2].find(v => v[0] === id);
          if (!car || (actual(car) && actual(car) !== mask)) continue;
        }
        examples[mask].push({id, frame:i});
        break;
      }
    }
    if (record.stream && Array.isArray(record.chunks)) archived(record, add);
    else local(record, add);
    for (const list of examples) list.sort((a, b) => a.frame - b.frame);

    function indicator(car, frame) {
      const mask = actual(car);
      if (mask) return mask;
      const path = intervals.get(car[0]);
      if (path) for (const e of path) {
        if (e.first > frame) break;
        if (frame <= e.end) return e.mask;
      }
      return 0;
    }
    indicator.estimated = (car, frame) => !actual(car) && indicator(car, frame) !== 0;
    indicator.example = (mask, startFrame = 0) => {
      const list = examples[mask];
      return list?.find(e => e.frame >= startFrame) || list?.[0] || null;
    };
    return indicator;
  }

  // drawCar has already rotated the canvas so the front bumper is at y=0.
  // Positive x always denotes the driver's right, independent of bearing.
  function draw(c, length, w, mask, clock) {
    if (!mask || !on(clock)) return;
    const r = Math.min(length * .2, Math.max(1.35, w * .185));
    c.save();
    for (const side of [1, 2]) {
      if (!(mask & side)) continue;
      const x = (side === 1 ? 1 : -1) * w * .415;
      for (const y of [length * .075, length * .94]) {
        c.beginPath();
        c.arc(x, y, r * 1.9, 0, 2 * Math.PI);
        c.fillStyle = "rgba(255,157,14,.38)";
        c.fill();
        c.beginPath();
        c.arc(x, y, r, 0, 2 * Math.PI);
        c.fillStyle = "#ffab0a";
        c.fill();
        c.strokeStyle = "#703100";
        c.lineWidth = Math.max(.7, r * .32);
        c.stroke();
      }
    }
    c.restore();
  }

  window.AREBIC_INDICATORS = {create, draw, label};
})();
