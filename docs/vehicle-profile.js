"use strict";

(() => {
  const {t, bullets} = window.AREBIC_LANG || {t: ko => ko};
  // Only differentiate adjacent observations of the same continuous trip.
  // A replay's SUMO acceleration takes precedence, including a recorded zero.
  function samples(frames, points) {
    return points.map(([frame, , , speed, measured], i) => {
      const time = frames[frame][0], previous = points[i - 1];
      const dt = previous && time - frames[previous[0]][0];
      const acceleration = Number.isFinite(measured) ? measured
        : dt > 0 && frame === previous[0] + 1 ? (speed - previous[3]) / dt : null;
      return {frame, time, speed: speed * 3.6, acceleration};
    });
  }

  // Keep multiple permissions together until crossing the stop line.
  // Two visits to the same junction must not share an entry or grant.
  function visits(events) {
    const open = new Map(), result = [];
    for (const event of events) {
      const {junction, type} = event;
      let group = open.get(junction);
      if (!group || type === 0) {
        group = {junction, events: []};
        result.push(group);
        open.set(junction, group);
      }
      group.events.push(event);
      if (type === 2) open.delete(junction);
    }
    return result;
  }

  const names = [t("통신 시작", "Contact"), t("진입 허가", "Granted"), t("실제 진입", "Entered")];
  const colors = ["#1c73bc", "#ae5904", "#8044b1"];
  const fmt = seconds => Number(seconds.toFixed(3)) + t("초", " s");
  const label = junction => junction === "J" ? t("단일 교차로", "Single junction") : t(junction + "번 교차로", "Junction " + junction);
  const symbol = ["●", "▲", "◆"];
  const last = a => a[a.length - 1];

  function create(seek) {
    const el = id => document.getElementById(id);
    const panel = el("vehiclePanel"), plot = el("vehiclePlot"), menu = el("vehicleVisit");
    const wide = el("wideProfile"), zoom = el("visitZoom"), marks = el("visitEvents");
    const compact = matchMedia("(max-width: 945px)");
    let record, series = [], events, groups, cv, current, selected, cropped, expanded = false;
    let preview, chart, locked, legacy, plottedWidth;

    function place() {
      const inline = compact.matches || expanded;
      wide.hidden = compact.matches;
      wide.textContent = expanded ? t("오른쪽에 표시", "Side panel") : t("넓게 보기", "Expand");
      wide.setAttribute("aria-expanded", expanded);
      if (inline) el("controls").after(panel);
      else document.querySelector("aside").prepend(panel);
      if (series.length) draw();
    }
    compact.addEventListener("change", place);
    wide.onclick = () => {
      expanded = !expanded;
      place();
      panel.scrollIntoView({block: "nearest"});
    };
    new ResizeObserver(() => {
      if (series.length && plot.clientWidth !== plottedWidth) draw();
    }).observe(plot);

    const time = frame => record.frames[frame][0];
    const eventName = type => type === 0 && !cv ? t("최초 검지", "Detected") : names[type];
    function clear() {
      panel.hidden = true;
      record = chart = preview = null;
      series = [];
      plot.replaceChildren();
    }

    function select(data, streamed, car, frame) {
      record = data;
      current = frame;
      cv = Boolean(car[5]);
      preview = selected = chart = null;
      series = [];
      locked = cropped = false;
      legacy = !streamed && !data.vehicle_events;
      events = window.AREBIC_VEHICLE_DATA.events(record, streamed, car[0]);
      plot.replaceChildren();
      marks.replaceChildren();
      el("visitTools").hidden = true;
      el("sampleSpeed").textContent = el("sampleAcceleration").textContent = "–";
      el("sampleTime").textContent = fmt(time(frame));
      el("profileSource").textContent = t("차량 기록을 읽는 중…", "Loading vehicle history…");
      el("vehicleName").textContent = car[0];
      el("vehicleKind").textContent = cv ? t("커넥티드 차량", "Connected vehicle") : t("일반 차량", "Conventional vehicle");
      panel.hidden = false;
      place();
    }

    function nearest() {
      // Prefer the current visit, then the nearest previous or next one.
      let best, distance = Infinity;
      for (const group of groups) {
        const d = Math.max(group.events[0].frame - current, current - last(group.events).frame, 0);
        if (d < distance) {
          best = group;
          distance = d;
        }
      }
      return best;
    }

    function setSamples(points) {
      if (!points.length) return;
      const start = points[0][0], end = last(points)[0];
      series = samples(record.frames, points);
      groups = visits(events.filter(e => start <= e.frame && e.frame <= end));
      const previous = selected?.events[0];
      selected = (locked && groups.find(g => g.events.includes(previous))) || nearest();
      menu.replaceChildren(...groups.map((group, i) => {
        const entry = last(group.events);
        const when = entry.type === 2 ? fmt(time(entry.frame)) + t(" 진입", " entry") : t("진입 미기록", "No entry recorded");
        return new Option(label(group.junction) + " · " + when, i);
      }));
      el("visitTools").hidden = !groups.length;
      menu.disabled = groups.length === 1;
      const raw = points.every(p => Number.isFinite(p[4]));
      const source = [raw ? t("SUMO 가감속도", "Acceleration from SUMO") : t("가감속도는 연속 속도 표본의 차이로 계산", "Acceleration estimated from successive speeds")];
      if (record.mode === "fixed") source.push(t("신호 제어 · 개별 통신과 허가 없음", "Signal control without individual grants"));
      else if (!cv) source.push(t("일반 차량은 통신 대신 검지 시각 표시", "First detection for conventional vehicles"));
      else source.push(record.orchestrate || record.hybrid
        ? t("OBU–RSE 최초 요청 기준", "Contact at first OBU–RSE request") : t("OBU–RSE 첫 검지 기록 기준", "Contact at first OBU–RSE detection"));
      if (legacy) source.push(t("이전 파일은 일부 시점을 확인할 수 없습니다.", "Some events unavailable in older records"));
      bullets(el("profileSource"), source);
      renderEvents();
      draw();
    }

    function renderEvents() {
      marks.replaceChildren();
      if (!selected) {
        marks.textContent = t("이 구간에는 신호 교차로 기록이 없습니다.", "No signal events in this interval");
        return;
      }
      menu.value = String(groups.indexOf(selected));
      for (const type of [0, 1, 2]) {
        const cell = document.createElement("div");
        const title = document.createElement("span");
        title.textContent = symbol[type] + " " + eventName(type);
        title.style.color = colors[type];
        cell.append(title);
        const matched = selected.events.filter(e => e.type === type);
        if (!matched.length) {
          const empty = document.createElement("small");
          empty.textContent = record.mode === "fixed" ? t("해당 없음", "N/A") : "–";
          cell.append(empty);
        }
        for (const event of matched) {
          const button = document.createElement("button");
          button.type = "button";
          button.dataset.event = type;
          button.textContent = fmt(time(event.frame));
          button.setAttribute("aria-label", t("", "Go to ") + label(event.junction) + " " + eventName(type) +
            " " + button.textContent + t("로 이동", ""));
          button.onclick = () => go(event.frame);
          cell.append(button);
        }
        marks.append(cell);
      }
    }

    function go(frame) {
      preview = null;
      seek(frame);
      cursorAt();
    }

    menu.onchange = () => {
      selected = groups[Number(menu.value)];
      locked = true;
      preview = null;
      renderEvents();
      draw();
      go(selected.events[0].frame);
    };
    zoom.onclick = () => {
      cropped = !cropped;
      locked = cropped;
      preview = null;
      if (!locked) selected = nearest();
      renderEvents();
      draw();
      if (cropped && (current < chart.rows[0].frame || current > last(chart.rows).frame)) {
        go(selected.events[0].frame);
      }
    };

    function draw() {
      if (!series.length) return;
      const width = plottedWidth = plot.clientWidth;
      if (!width) return;
      const left = 31, right = width - 15;
      const start = series[0].frame;
      let rows = series;
      if (cropped && selected) {
        const from = time(selected.events[0].frame) - 5, to = time(last(selected.events).frame) + 5;
        rows = series.filter(s => s.time >= from && s.time <= to);
      }
      zoom.textContent = cropped ? t("전체 시간", "Full trip") : t("구간 확대", "Zoom in");
      zoom.setAttribute("aria-pressed", cropped);
      const a = rows[0].time, b = last(rows).time;
      const x = t => b === a ? (left + right) / 2 : left + (right - left) * (t - a) / (b - a);
      plot.setAttribute("viewBox", "0 0 " + width + " 222");
      plot.replaceChildren();
      function svg(tag, attrs, text) {
        const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
        for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, value);
        if (text !== undefined) node.textContent = text;
        plot.append(node);
        return node;
      }
      const line = (x1, y1, x2, y2, stroke, opts) => svg("line", {x1, y1, x2, y2, stroke, ...opts});
      const ticks = b === a ? 0 : Math.min(rows.length - 1, Math.max(2, Math.floor((right - left) / 62)));
      for (let i = 0; i <= ticks; i++) {
        const t = rows[ticks ? Math.round(i * (rows.length - 1) / ticks) : 0].time;
        line(x(t), 26, x(t), 197, "#e8eeee");
        const anchor = ticks && !i ? "start" : ticks && i === ticks ? "end" : "middle";
        svg("text", {x: x(t), y: 215, "text-anchor": anchor}, fmt(t));
      }
      const speedMax = 10 * Math.max(1, Math.ceil(rows.reduce((n, s) => Math.max(n, s.speed), 0) / 10));
      const limit = Math.max(1, Math.ceil(rows.reduce((n, s) => Math.max(n, Math.abs(s.acceleration ?? 0)), 0)));
      function trace(field, top, low, high, color) {
        const y = v => top + 75 * (high - v) / (high - low);
        for (const v of [high, (low + high) / 2, low]) {
          line(left, y(v), right, y(v), v === 0 ? "#acbfc5" : "#e3eaec");
          svg("text", {x: left - 6, y: y(v) + 4, "text-anchor": "end"}, v);
        }
        let path = "", pen = "M";
        for (const row of rows) {
          const v = row[field];
          if (v == null) { pen = "M"; continue; }
          path += pen + x(row.time).toFixed(2) + " " + y(v).toFixed(2);
          pen = "L";
        }
        svg("path", {d: path, fill: "none", stroke: color, "stroke-width": 1.8,
          "stroke-linejoin": "round", "data-series": field});
        return {field, y, color};
      }
      const lines = [trace("speed", 26, 0, speedMax, "#00796f"),
                     trace("acceleration", 122, -limit, limit, "#355ca6")];
      for (const group of groups) for (const e of group.events) {
        const t = time(e.frame);
        if (t < a || t > b) continue;
        const px = x(t), stroke = colors[e.type], active = selected === group;
        line(px, 25, px, 198, stroke, {"stroke-dasharray": "3 3", opacity: active ? .9 : .35,
          "stroke-width": active ? 1.5 : 1, "data-event": e.type, "data-frame": e.frame});
        // Separate rows keep simultaneous contact, grant and crossing visible.
        const shape = ["M-3.5 0a3.5 3.5 0 1 0 7 0a3.5 3.5 0 1 0 -7 0",
          "M0 -4L4 3H-4Z", "M0 -4L4 0L0 4L-4 0Z"][e.type];
        const mark = svg("path", {d: shape, fill: stroke, opacity: active ? 1 : .55,
          transform: "translate(" + px + " " + (5 + 8 * e.type) + ")"});
        const title = document.createElementNS(mark.namespaceURI, "title");
        title.textContent = label(e.junction) + " · " + eventName(e.type) + " " + fmt(t);
        mark.append(title);
        mark.onclick = event => {
          event.stopPropagation();
          locked = false;
          go(e.frame);
        };
      }
      const cursor = line(0, 24, 0, 198, "#132e3a", {"stroke-width": 1.2});
      const probe = line(0, 24, 0, 198, "#546b76", {"stroke-dasharray": "2 2"});
      for (const item of lines) item.dot = svg("circle", {r: 3.8, fill: item.color, stroke: "white", "stroke-width": 1.4});
      chart = {start, x, rows, cursor, probe, lines};
      plot.setAttribute("aria-valuemin", a);
      plot.setAttribute("aria-valuemax", b);
      cursorAt();
    }

    function cursorAt() {
      if (!chart) return;
      const {start, rows, x, cursor, probe, lines} = chart;
      const picked = preview ?? current;
      const inside = i => i >= rows[0].frame && i <= last(rows).frame;
      for (const [node, i] of [[cursor, current], [probe, preview]]) {
        const visible = i != null && inside(i);
        node.setAttribute("visibility", visible ? "visible" : "hidden");
        if (visible) for (const attr of ["x1", "x2"]) node.setAttribute(attr, x(time(i)));
      }
      const row = series[picked - start];
      for (const {field, dot, y} of lines) {
        const visible = row?.[field] != null && inside(picked);
        dot.setAttribute("visibility", visible ? "visible" : "hidden");
        if (visible) {
          dot.setAttribute("cx", x(row.time));
          dot.setAttribute("cy", y(row[field]));
        }
      }
      const pinned = Math.max(rows[0].frame, Math.min(last(rows).frame, current));
      plot.setAttribute("aria-valuenow", time(pinned));
      plot.setAttribute("aria-valuetext", fmt(time(current)) + (inside(current) ? "" : t(" · 표시 구간 밖", " · outside visible range")));
      el("sampleTime").textContent = (preview != null ? t("조회 ", "Preview ") : t("현재 ", "Now ")) + fmt(time(picked));
      el("sampleSpeed").textContent = row ? row.speed.toFixed(1) : "–";
      el("sampleAcceleration").textContent = row?.acceleration == null ? "–" : row.acceleration.toFixed(2);
    }

    function update(frame) {
      if (current === frame) return;
      current = frame;
      if (!chart) return;
      const next = locked ? selected : nearest();
      if (selected !== next) {
        selected = next;
        renderEvents();
        draw();
      } else cursorAt();
    }

    function locate(event) {
      const {rows, x} = chart;
      const px = event.clientX - plot.getBoundingClientRect().left;
      let low = 0, high = rows.length - 1;
      while (low < high) {
        const mid = Math.floor((low + high) / 2);
        if (x(rows[mid].time) < px) low = mid + 1;
        else high = mid;
      }
      if (low && px - x(rows[low - 1].time) < x(rows[low].time) - px) low--;
      return rows[low].frame;
    }
    plot.onpointermove = event => {
      if (!chart || event.pointerType !== "mouse") return;
      preview = locate(event);
      cursorAt();
    };
    plot.onpointerleave = () => { preview = null; cursorAt(); };
    plot.onclick = event => {
      if (!chart) return;
      go(locate(event));
    };
    plot.onkeydown = event => {
      if (!chart) return;
      const lo = chart.rows[0].frame, hi = last(chart.rows).frame;
      const keys = {ArrowLeft: current - 1, ArrowRight: current + 1, Home: lo, End: hi};
      if (!Object.hasOwn(keys, event.key)) return;
      event.preventDefault();
      go(Math.min(hi, Math.max(lo, keys[event.key])));
    };
    return {clear, select, samples: setSamples, update};
  }
  window.AREBIC_PROFILE = {create, samples, visits};
})();
