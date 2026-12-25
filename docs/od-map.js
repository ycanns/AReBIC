"use strict";

(() => {
  const {en, t, bullets} = window.AREBIC_LANG;
  const palette = {O: "#ffb45b", D: "#55d6ff"};
  const fmt = n => n.toLocaleString(t("ko-KR", "en-US"));
  const name = p => {
    const arm = /^([NESW])_(in|out)$/.exec(p.id);
    if (en && arm) return {N:"North", E:"East", S:"South", W:"West"}[arm[1]];
    return arm ? ({N:"북", E:"동", S:"남", W:"서"})[arm[1]] + "쪽" : p.id;
  };

  // Keep the same physical scale and display positions as counts change.
  // Displace crowded symbols on screen only, connecting each to its lane.
  function layout(points, peak, width, height, scale, focus, mode, obstacles) {
    const visible = [];
    const unit = Math.min(width * .067, height * .098, 40) / Math.sqrt(peak);
    for (const point of points) {
      if (mode !== "both" && point.kind !== mode) continue;
      const x = (point.x - focus[0]) * scale, y = (focus[1] - point.y) * scale;
      if (Math.abs(x) > width / 2 || Math.abs(y) > height / 2) continue;
      const r = Math.max(4, unit * Math.sqrt(point.total));
      visible.push({point, unit, r, x, y, ax:x, ay:y});
    }
    visible.sort((a, b) => b.r - a.r);
    const placed = [];
    for (const p of visible) {
      const gap = p.r + 3;
      const w = width / 2 - gap, h = height / 2 - gap;
      let best = Infinity;
      // Search from the true endpoint, keeping bubbles clear of junction
      // markers, controls and larger symbols even on a narrow overview.
      for (let i = 0; i < 320; ++i) {
        const angle = i * 2.39996, radius = 5 * Math.sqrt(i);
        const x = Math.max(-w, Math.min(w, p.ax + radius * Math.cos(angle)));
        const y = Math.max(-h, Math.min(h, p.ay + radius * Math.sin(angle)));
        let penalty = 0;
        for (const b of obstacles) {
          const dx = Math.max(0, b.left - x, x - b.right), dy = Math.max(0, b.top - y, y - b.bottom);
          if (dx * dx + dy * dy < gap * gap) penalty += 100;
        }
        for (const other of placed) {
          const d = (other.x - x) ** 2 + (other.y - y) ** 2;
          if (d < (gap + other.r) ** 2) penalty += gap + other.r - Math.sqrt(d);
        }
        if (penalty < best) {
          p.x = x;
          p.y = y;
          best = penalty;
        }
        if (!penalty) break;
      }
      placed.push(p);
    }
    return placed;
  }

  function create(fit, locate, redraw) {
    const el = id => document.getElementById(id);
    const mode = el("odMode"), list = el("odList"), toggle = el("odToggle");
    const tip = el("odTip"), key = el("odKey");
    let data, bubbles = [], rows = [], pinned, hover, width, height;

    function table(kind, title, action, pending) {
      const points = data.points.filter(p => p.kind === kind).sort((a, b) => b.total - a.total);
      const div = document.createElement("div"), table = document.createElement("table");
      div.className = "odScroll";
      div.tabIndex = 0;
      table.createCaption().textContent = title + t(" " + points.length + "곳", " (" + points.length + ")");
      const header = table.createTHead().insertRow();
      for (const text of [t("지점", "Location"), t("전체", "Total"), t("누적 배정", "Assigned"), action, pending]) {
        const th = document.createElement("th");
        th.scope = "col";
        th.textContent = text;
        header.append(th);
      }
      const body = table.createTBody();
      for (const point of points) {
        const tr = body.insertRow(), button = document.createElement("button");
        const th = document.createElement("th");
        th.scope = "row";
        button.type = "button";
        button.textContent = name(point);
        button.title = t(title + " " + point.id + " 확대", "Zoom to " + point.id);
        button.onclick = () => {
          if (mode.value !== "both") mode.value = point.kind;
          pinned = point;
          hover = null;
          fillTable();
          locate(point);
        };
        th.append(button);
        tr.append(th);
        tr.insertCell().textContent = fmt(point.total);
        rows.push({point, tr, due:tr.insertCell(), actual:tr.insertCell(), pending:tr.insertCell()});
      }
      div.append(table);
      return div;
    }

    function fillTable() {
      if (list.hidden) return;
      for (const {point, tr, due, actual, pending} of rows) {
        due.textContent = fmt(point.due);
        actual.textContent = fmt(point.actual);
        pending.textContent = fmt(point.due - point.actual);
        tr.classList.toggle("chosen", pinned === point);
        actual.style.setProperty("--share", (point.due ? 100 * point.actual / point.due : 0) + "%");
      }
    }

    function prepare(record, streamed, initialMode) {
      data = window.AREBIC_ENDPOINTS.prepare(record, streamed);
      bubbles = [];
      rows = [];
      pinned = hover = null;
      tip.hidden = key.hidden = true;
      el("odTools").hidden = !data;
      if (!data) {
        list.hidden = true;
        toggle.setAttribute("aria-expanded", false);
        return;
      }
      if (["both", "O", "D", "off"].includes(initialMode)) mode.value = initialMode;
      el("odTables").replaceChildren(table("O", t("출발지", "Origins"), t("출발", "Departed"), t("대기", "Waiting")), table("D", t("도착지", "Destinations"), t("도착", "Arrived"), t("미도착", "Pending")));
      bullets(el("odNote"), [
        t("전체 수요 " + fmt(data.total) + "대 · 지점 이름을 눌러 확대", "Total demand of " + fmt(data.total) + " vehicles · Select a location to zoom in"),
        t("누적 배정은 현재까지 출발 요청 시각이 된 차량 수", "Assigned demand counts departure requests due by the current time"),
        t("미도착은 출발 대기와 운행 중인 차량의 합계", "Outstanding arrivals include vehicles waiting to depart and those still in transit")
      ]);
    }

    function update(frame) {
      if (!data) return;
      data.update(frame);
      let requested = 0, departed = 0, arrived = 0;
      for (const p of data.points) {
        if (p.kind === "O") {
          requested += p.due;
          departed += p.actual;
        } else arrived += p.actual;
      }
      el("odDue").textContent = fmt(requested) + t("대", "");
      el("odOut").textContent = fmt(departed) + t("대", "");
      el("odIn").textContent = fmt(arrived) + t("대", "");
      fillTable();
      showTip();
    }

    function position(w, h, scale, focus, markers) {
      width = w;
      height = h;
      hover = null;
      bubbles = [];
      if (data && mode.value !== "off") {
        const reserved = markers.map(m => {
          const pad = scale >= .25 ? 18 : 6;
          return {left:m.x - pad, right:m.x + pad, top:m.y - pad, bottom:m.y + pad};
        });
        // Static UI exclusions avoid a layout read on every tracking frame.
        const left = -w/2, top = -h/2, right = w/2, bottom = h/2;
        reserved.push({left, right:left+(w < 480 ? 111 : 139), top, bottom:top+(w < 480 ? 102 : 152)},
          {left:right-48, right, top, bottom:top+52}, {left:right-136, right, top:bottom-62, bottom},
          {left, right:left+112, top:bottom-52, bottom});
        if (!el("routeKey").hidden) reserved.push({left:right-159, right, top, bottom:top+115});
        bubbles = layout(data.points, data.peak, w, h, scale, focus, mode.value, reserved);
      }
      key.hidden = !data || mode.value === "off";
      const note = key.querySelector("small");
      const hint = bubbles.length ? t("원 안은 실제 / 누적 배정 대수", "Actual / assigned vehicles") : t("전체 보기로 출발지와 도착지를 확인하세요.", "Fit the network to see origins and destinations");
      if (note.textContent !== hint) note.textContent = hint;
      showTip();
    }

    function showTip() {
      const bubble = bubbles.find(b => b.point === (hover || pinned));
      tip.hidden = !bubble;
      if (!bubble) return;
      const {point:p, x, y, r} = bubble;
      const origin = p.kind === "O";
      tip.classList.toggle("pinned", !hover && !!pinned);
      tip.style.setProperty("--od-color", palette[p.kind]);
      el("odName").textContent = (origin ? t("출발지 ", "Origin ") : t("도착지 ", "Destination ")) + name(p);
      el("odNumbers").textContent = (origin ? t("출발 ", "Departed ") : t("도착 ", "Arrived ")) + fmt(p.actual) +
        t(" / 누적 배정 ", " / assigned ") + fmt(p.due) + t("대", "");
      el("odRemainder").textContent = (origin ? t("출발 대기 ", "Waiting ") : t("미도착 ", "Pending ")) + fmt(p.due - p.actual) +
        t("대 · 전체 수요 ", " · Total ") + fmt(p.total) + t("대", "");
      tip.style.left = Math.max(5, Math.min(width - 219, width/2 + x - 107)) + "px";
      tip.style.top = Math.max(4, Math.min(height - 94,
        height/2 + y + (height/2 + y > r + 98 ? -r - 94 : r + 5))) + "px";
    }

    function draw(c) {
      if (!bubbles.length) return;
      c.save();
      c.textAlign = "center";
      c.textBaseline = "middle";
      c.lineJoin = "round";
      function circle(x, y, r, color, line = 0) {
        if (r <= 0) return;
        c.beginPath();
        c.arc(x, y, r, 0, 2 * Math.PI);
        if (line) { c.lineWidth = line; c.strokeStyle = color; c.stroke(); }
        else { c.fillStyle = color; c.fill(); }
      }
      for (const {x, y, ax, ay, r, point:p} of bubbles) {
        if ((x - ax) ** 2 + (y - ay) ** 2 <= r ** 2) continue;
        c.beginPath();
        c.moveTo(ax, ay);
        c.lineTo(x, y);
        c.lineWidth = 1;
        c.strokeStyle = palette[p.kind] + "bd";
        c.stroke();
        circle(ax, ay, 2, palette[p.kind]);
      }
      for (const {x, y, r, point:p, unit} of bubbles) {
        const color = palette[p.kind], due = unit * Math.sqrt(p.due), actual = unit * Math.sqrt(p.actual);
        circle(x, y, r+1, "#091e29e0");
        circle(x, y, due, color + "44");
        circle(x, y, actual, color + "db");
        circle(x, y, due, color, 1.6);
        c.setLineDash([3, 3]);
        circle(x, y, r, color + "ca", 1.2);
        c.setLineDash([]);
        if (p === pinned || p === hover) circle(x, y, r+2, "white", 2);
        if (r < 12) continue;
        const count = p.actual + "/" + p.due;
        c.font = "bold 11px system-ui, sans-serif";
        c.lineWidth = 3;
        c.strokeStyle = "#0b2635";
        c.fillStyle = "white";
        const label = (s, dy) => {
          c.strokeText(s, x, y + dy);
          c.fillText(s, x, y + dy);
        };
        if (c.measureText(count).width <= r * 1.9) label(count, 0);
        else if (r >= 16 && c.measureText(String(p.due)).width < 1.65 * r) {
          label(p.actual, -7);
          label(p.due, 7);
          c.fillRect(x - r * .6, y - .5, r * 1.2, 1);
        } else label(p.kind === "O" ? t("출", "O") : t("도", "D"), 0);
      }
      c.restore();
    }

    function hit({x, y}, touch) {
      let best, distance = Infinity;
      for (const b of bubbles) {
        const gap = Math.hypot(x - b.x, y - b.y);
        if (gap < distance && gap <= Math.max(touch ? 13 : 6, b.r + 1)) {
          best = b.point;
          distance = gap;
        }
      }
      return best;
    }
    function inspect(point) {
      if (point === hover) return;
      hover = point;
      showTip();
    }
    function pin(point) {
      hover = null;
      pinned = pinned === point ? null : point;
      fillTable();
      showTip();
      redraw();
    }
    mode.onchange = () => { pinned = null; fillTable(); redraw(); };
    el("odFit").onclick = () => {
      if (mode.value === "off") mode.value = "both";
      fit();
    };
    toggle.onclick = () => {
      list.hidden = !list.hidden;
      toggle.setAttribute("aria-expanded", !list.hidden);
      fillTable();
    };
    el("odClose").onclick = () => pin(null);
    return {prepare, update, position, draw, hit, inspect, pin};
  }
  window.AREBIC_OD_MAP = {create, layout};
})();
