"use strict";

// Geometry is prepared from the same SUMO lane lengths as the controller.
// Keep the distance along the lane, even where its drawn length differs.
(() => {
  const {en, t} = window.AREBIC_LANG || {en: false, t: ko => ko};
  const finite = Number.isFinite;
  function valid(coverage) {
    return positive(coverage?.range_m) && Array.isArray(coverage.lanes) &&
      coverage.lanes.length > 0 && coverage.lanes.every(s =>
        typeof s.junction === "string" && positive(s.width) && positive(s.length) &&
        finite(s.offset) && s.offset >= 0 && s.offset + s.length <= coverage.range_m + 1e-6 &&
        typeof s.start === "boolean" && Array.isArray(s.points) && s.points.length > 1 &&
        s.points.every(p => Array.isArray(p) && p.length === 2 && p.every(finite)));
  }
  const positive = n => finite(n) && n > 0;
  function draw(c, lanes, scale, area) {
    c.save();
    c.lineCap = "butt";
    for (const s of lanes) {
      if (area && (s.right < area.left || s.left > area.right ||
                   s.top < area.bottom || s.bottom > area.top)) continue;
      const [[x, y], ...rest] = s.points;
      c.beginPath();
      c.moveTo(x, -y);
      for (const [u, v] of rest) c.lineTo(u, -v);
      c.strokeStyle = "#1966a6cc";
      c.lineWidth = s.width;
      c.stroke();
      if (!s.start || scale < .65) continue;
      // One bright bar perpendicular to each travel lane at first contact.
      const tangent = rest.find(([u, v]) => u !== x || v !== y);
      if (!tangent) continue;
      const dx = tangent[0] - x, dy = tangent[1] - y;
      const k = s.width * .5 / Math.hypot(dx, dy);
      c.beginPath();
      c.moveTo(x - dy*k, -y - dx*k);
      c.lineTo(x + dy*k, -y + dx*k);
      c.lineWidth = Math.max(2.5 / scale, .62);
      c.strokeStyle = "#95e6ff";
      c.stroke();
    }
    c.restore();
  }

  function range(lanes, node) {
    if (node?.priority) return t("우선통행 · RSE 없음", "Priority junction · No RSE");
    const lengths = lanes.filter(l => l.start && (!node || l.junction === node.id))
      .map(l => (l.length + l.offset).toFixed(2));
    if (!lengths.length) return t("해당 차로 없음", "No matching lanes");
    const max = Math.max(...lengths).toFixed(2), min = Math.min(...lengths).toFixed(2);
    return (min === max ? max : node ? min + "–" + max : t("최대 ", "Up to ") + max) + " m";
  }

  function validPlan(p) {
    return Array.isArray(p) && p.length === 6 && typeof p[0] === "string" && finite(p[1]) &&
      finite(p[2]) && Number.isInteger(p[3]) &&
      ((p[3] > 0 && finite(p[4])) || (p[3] === 0 && p[4] === null)) &&
      ["T", "R", "L", "U", "?"].includes(p[5]);
  }
  function rows(cars, junction, tracking, follow) {
    const list = cars.filter(car => validPlan(car[10]) && car[10][0] === junction)
      .sort((a, b) => (a[10][3] || Infinity) - (b[10][3] || Infinity));
    const turns = {L:t("좌회전", "Left"), R:t("우회전", "Right"), T:t("직진", "Through"), U:t("유턴", "U-turn"), "?":t("미확정", "Unknown")};
    const pending = list.filter(c => !c[10][3]).length;
    const table = document.getElementById("requestRows");
    document.getElementById("requestScope").textContent =
      !junction ? t("신호 교차로를 선택하세요", "Select a signalized junction") :
      en ? (junction === "J" ? "Single junction" : "Junction " + junction) +
        " · " + (list.length - pending) + " planned · " + pending + " held" :
      (junction === "J" ? "단일 교차로" : junction + "번 교차로") +
        " · 계획 " + (list.length - pending) + "대 · 보류 " + pending + "대";
    const body = list.map(car => {
      const [id, , , , speed, cv, granted, , , acceleration, p] = car;
      const tr = document.createElement("tr");
      if (tracking === id) tr.classList.add("selected");
      const values = [p[3] || "–", id, turns[p[5]], p[1].toFixed(1), (speed * 3.6).toFixed(1),
        finite(acceleration) ? acceleration.toFixed(2) : "–", p[2], p[4] ?? "–",
        !p[3] ? t("보류", "Held") : granted ? t("허가", "Granted") : t("계획", "Planned")];
      values.forEach((value, i) => {
        const cell = document.createElement("td");
        if (i === 1) {
          const button = document.createElement("button");
          button.textContent = (cv ? "CV " : t("일반 ", "Non-CV ")) + id;
          button.onclick = () => follow(id);
          cell.append(button);
        } else cell.textContent = value;
        if (i === 8 && granted) cell.classList.add("admitted");
        tr.append(cell);
      });
      return tr;
    });
    table.replaceChildren(...body);
  }
  window.AREBIC_RSE = {valid, draw, range, rows, validPlan};
})();
