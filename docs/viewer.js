"use strict";

// Classic scripts keep this viewer usable directly from file://.
const el = id => document.getElementById(id);
const timeline = el("timeline");
const roads = el("roads");
const cars = el("cars");
const networkButtons = document.querySelectorAll("[data-network]");
const policyButtons = [...document.querySelectorAll("[data-policy]")];
const networkOf = record => record.network || "single";
const policyOf = record => record.policy ?? record.summary.policy ?? record.mode;
const bundled = new Map(Object.entries(window.AREBIC_DEMOS || {}));
const requestedDemo = new URLSearchParams(window.location.search).get("demo");
let lastDemo = bundled.has(requestedDemo) ? requestedDemo
  : bundled.has("demo") ? "demo" : bundled.keys().next().value;
let demos = bundled;
const laneWidth = 3.66;
const stopLine = 3 * laneWidth + 6.5; // Matches the geometry in arebic/scenario.py
let data, speeds, nextCars, width, height, scale;
let frame = 0, zoom = 1, playing = false, clock = 0, previousTick, animation;
let targets = [], drag, redraw;
let focus, bounds, roadPath, maxZoom;
let conflicts = [], selectedEvent = -1, eventFrame = -1;

function valid(record) {
  const list = Array.isArray;
  const finite = Number.isFinite;
  const point = p => list(p) && p.length === 2 && p.every(n => finite(n) && Math.abs(n) < 1e10);
  const count = n => Number.isInteger(n) && n >= 0;
  const flag = f => typeof f === "boolean" || f === 1 || f === 0;
  const car = v => list(v) && (typeof v[0] === "string" || count(v[0])) &&
    v.slice(1, 5).every(finite) && flag(v[5]) && flag(v[6]);
  const s = record?.summary;
  return s && ["single", "va", "district"].includes(networkOf(record)) &&
    finite(record.step) && record.step > 0 && Number.isInteger(record.seed) &&
    ["arebic", "fixed"].includes(record.mode) && finite(record.penetration) &&
    record.penetration >= 0 && record.penetration <= 1 && point(record.center) &&
    list(record.lanes) && record.lanes.length &&
    record.lanes.every(lane => list(lane) && lane.length > 1 && lane.every(point)) &&
    list(record.frames) && record.frames.length &&
    record.frames.every((f, i, all) => list(f) && finite(f[0]) &&
      (!i || f[0] > all[i - 1][0]) && count(f[1]) && list(f[2]) && f[2].every(car)) &&
    [s.arrived, s.collisions, s.teleports].every(count) &&
    [s.mean_duration_s, s.mean_waiting_s].every(n => n === null || finite(n));
}

// Build the static road geometry once. SUMO y coordinates increase northward.
function prepareMap() {
  roadPath = new Path2D();
  let left = Infinity, right = -Infinity, bottom = Infinity, top = -Infinity;
  for (const lane of data.lanes) {
    lane.forEach(([x, y], i) => {
      left = Math.min(left, x);
      right = Math.max(right, x);
      bottom = Math.min(bottom, y);
      top = Math.max(top, y);
      if (i === 0) roadPath.moveTo(x, -y);
      else roadPath.lineTo(x, -y);
    });
  }
  bounds = {left, right, bottom, top, center: [(left + right) / 2, (bottom + top) / 2]};
}

function zoomAt(factor, x = 0, y = 0) {
  if (!data || !scale) return;
  const next = Math.max(1, Math.min(maxZoom, zoom * factor));
  // Keep the location under the cursor fixed while zooming.
  const delta = (1 - zoom / next) / scale;
  focus = [focus[0] + x * delta, focus[1] - y * delta];
  zoom = next;
  drawRoads();
}

function spacing(pixels) {
  const metres = pixels / scale;
  const unit = 10 ** Math.floor(Math.log10(metres));
  return unit * (metres / unit >= 5 ? 5 : metres / unit >= 2 ? 2 : 1);
}

function drawRoads() {
  if (!data) return;
  width = roads.clientWidth;
  height = roads.clientHeight;
  if (!width || !height) return;
  const single = networkOf(data) === "single";
  const {left, right, bottom, top} = bounds;
  const fitScale = 0.91 * Math.min(width / Math.max(right - left, 1), height / Math.max(top - bottom, 1));
  maxZoom = Math.max(1, Math.min(width, height) / (70 * fitScale));
  zoom = Math.min(maxZoom, zoom);
  scale = fitScale * zoom;
  if (zoom === 1) focus = [...bounds.center];
  focus[0] = Math.max(left, Math.min(right, focus[0]));
  focus[1] = Math.max(bottom, Math.min(top, focus[1]));
  const dpi = window.devicePixelRatio || 1;
  for (const canvas of [roads, cars]) {
    if (canvas.width !== Math.round(width * dpi)) canvas.width = Math.round(width * dpi);
    if (canvas.height !== Math.round(height * dpi)) canvas.height = Math.round(height * dpi);
    canvas.getContext("2d").setTransform(dpi, 0, 0, dpi, width * dpi / 2, height * dpi / 2);
  }
  const c = roads.getContext("2d");
  c.clearRect(-width / 2, -height / 2, width, height);
  el("vehicle").hidden = true;
  const line = (x, y, x2, y2, color, weight = 1) => {
    c.beginPath();
    c.moveTo(x, y);
    c.lineTo(x2, y2);
    c.strokeStyle = color;
    c.lineWidth = weight;
    c.stroke();
  };
  const metres = spacing(86);
  const step = metres * scale;
  // Align the grid with the network even while panning.
  const dx = ((data.center[0] - focus[0]) * scale) % step;
  const dy = ((focus[1] - data.center[1]) * scale) % step;
  for (let n = -Math.ceil(width / (2 * step)) - 1; n <= width / (2 * step) + 1; n++) {
    line(n * step + dx, -height / 2, n * step + dx, height / 2, "#15303c");
  }
  for (let n = -Math.ceil(height / (2 * step)) - 1; n <= height / (2 * step) + 1; n++) {
    line(-width / 2, n * step + dy, width / 2, n * step + dy, "#15303c");
  }
  c.save();
  c.scale(scale, scale);
  c.translate(-focus[0], focus[1]);
  c.lineJoin = c.lineCap = "round";
  const strokes = single ? [["#1c3946", 6], ["#778993", 1.7], ["#354b58", 0.35]]
    : scale < 0.3 ? [["#587785", 0.9]] : [["#8da4ac", 1.2], ["#3c5866", 0.1]];
  for (const [color, margin] of strokes) {
    c.lineWidth = (single ? laneWidth : 3.5) + margin / scale;
    c.strokeStyle = color;
    c.stroke(roadPath);
  }
  c.restore();
  c.font = "11px ui-monospace, monospace";
  if (single) drawJunction(c, line);
  const x = 20 - width / 2, y = height / 2 - 20;
  c.fillStyle = "#0d232ed9";
  c.fillRect(x - 6, y - 24, step + 18, 32);
  c.fillStyle = "#dcebf0";
  c.textAlign = "left";
  c.fillText(metres >= 1000 ? metres / 1000 + " km" : metres + " m", x, y - 8);
  line(x, y, x + step, y, c.fillStyle, 2);
  for (const offset of [0, step]) line(x + offset, y, x + offset, y - 5, c.fillStyle);
  el("fit").disabled = el("out").disabled = zoom === 1;
  cars.classList.toggle("overview", zoom === 1);
  el("in").disabled = zoom === maxZoom;
  drawCars();
}

function drawJunction(c, line) {
  const [x, y] = data.center;
  const ends = [bounds.top - y, bounds.right - x, y - bounds.bottom, x - bounds.left];
  c.save();
  c.translate((x - focus[0]) * scale, (focus[1] - y) * scale);
  const lane = laneWidth * scale, edge = -stopLine * scale;
  const steps = [100, 200, 300].map(ft => [ft, edge - ft * 0.3048 * scale]);
  for (let arm = 0; arm < 4; arm++) {
    c.save();
    c.rotate(arm * Math.PI / 2);
    const far = -ends[arm] * scale;
    line(0, edge, 0, far, "#bfab7b", Math.max(1, 0.44 * scale));
    c.setLineDash([3 * scale, 4 * scale]);
    for (const x of [-2, -1, 1, 2]) line(x * lane, edge, x * lane, far, "#80939c");
    c.setLineDash([]);
    line(-3 * lane, edge, 0, edge, "#e4f1f3", Math.max(1.4, 0.6 * scale));
    for (const [, y] of steps) {
      c.fillStyle = "#49dbca0d";
      c.fillRect(-3 * lane, y, 3 * lane, edge - y);
      line(-3.5 * lane, y, 0, y, "#56d4c6", Math.max(1, scale * 0.45));
    }
    c.restore();
  }
  c.fillStyle = "#94e6d9";
  c.font = "11px ui-monospace, monospace";
  c.textAlign = width < 400 ? "left" : "right";
  if (zoom > 1.2) {
    const labelX = width < 400 ? 3 * lane + 8 : -3.5 * lane - 6;
    for (const [ft, y] of steps) c.fillText(ft + " ft", labelX, y + 4);
  }
  c.restore();
}

function drawCars() {
  const c = cars.getContext("2d");
  c.clearRect(-width / 2, -height / 2, width, height);
  const [time, , vehicles] = data.frames[frame];
  const fraction = (clock - time) / ((data.frames[frame + 1]?.[0] ?? time) - time || 1);
  const length = Math.max(6, 4.76 * scale), w = Math.max(3.4, 1.5 * scale);
  targets = [];
  for (const car of vehicles) {
    const [id, x, y, heading, speed, cv, grant] = car;
    const next = nextCars.get(id) || car;
    const px = (x - focus[0] + (next[1] - x) * fraction) * scale;
    const py = (focus[1] - y - (next[2] - y) * fraction) * scale;
    if (Math.abs(px) > width / 2 + length || Math.abs(py) > height / 2 + length) continue;
    if (scale < 0.8 && networkOf(data) !== "single") {
      c.beginPath();
      c.arc(px, py, 3, 0, 2 * Math.PI);
      c.fillStyle = cv ? "#60f0d5" : "#e9edef";
      c.fill();
      c.lineWidth = 1;
      c.strokeStyle = "#112833";
      c.stroke();
      if (grant && data.mode === "arebic") {
        c.beginPath();
        c.arc(px, py, 5, 0, 2 * Math.PI);
        c.strokeStyle = "#ffcf66";
        c.lineWidth = 1.8;
        c.stroke();
      }
      targets.push([px, py, id, speed, grant]);
      continue;
    }
    const turn = (next[3] - heading + 540) % 360 - 180;
    const angle = (heading + turn * fraction) * Math.PI / 180;
    c.save();
    c.translate(px, py); // The SUMO position is at the front bumper.
    c.rotate(angle);
    if (grant && data.mode === "arebic") {
      c.strokeStyle = "#ffcf66";
      c.lineWidth = 1.8;
      c.strokeRect(-w / 2 - 2, -2, w + 4, length + 4);
    }
    c.fillStyle = cv ? "#60f0d5" : "#e9edef";
    c.fillRect(-w / 2, 0, w, length);
    c.fillStyle = "#153947";
    c.fillRect(-w * 0.4, length * 0.22, w * 0.8, length * 0.21);
    c.fillRect(-w * 0.4, length * 0.74, w * 0.8, length * 0.12);
    c.restore();
    targets.push([px - Math.sin(angle) * length / 2, py + Math.cos(angle) * length / 2, id, speed, grant]);
  }
  drawConflicts(c);
}

function drawConflicts(c) {
  c.save();
  for (let i = 0; i < conflicts.length; i++) {
    const event = conflicts[i];
    const age = clock - event.time;
    const selected = !playing && i === selectedEvent && frame === eventFrame;
    if (!playing && frame === eventFrame && !selected) continue;
    if (!selected && (age < 0 || age >= 1.5)) continue;
    const x = (event.x - focus[0]) * scale, y = (focus[1] - event.y) * scale;
    const progress = selected ? 0 : age / 1.5;
    c.globalAlpha = 1 - progress;
    c.beginPath();
    c.arc(x, y, 15 + 14 * progress, 0, 2 * Math.PI);
    c.strokeStyle = "#4a2410";
    c.lineWidth = 5;
    c.stroke();
    c.strokeStyle = "#ff9a43";
    c.lineWidth = 3;
    c.stroke();
  }
  c.restore();
}

function showConflicts() {
  const id = value => typeof value === "string" || Number.isSafeInteger(value);
  conflicts = Array.isArray(data.conflicts) ? data.conflicts.filter(e =>
    e && [e.time, e.x, e.y, e.ttc, e.pet].every(Number.isFinite) &&
    Math.abs(e.x) < 1e10 && Math.abs(e.y) < 1e10 &&
    e.time >= 0 && e.time <= data.frames[data.frames.length - 1][0] &&
    e.ttc >= 0 && e.pet >= 0 && typeof e.type === "string" && id(e.first) && id(e.second)
  ) : [];
  const menu = el("conflict");
  menu.replaceChildren();
  menu.add(new Option("상충 위치 보기 · " + conflicts.length + "건", "-1"));
  const kinds = new Map([["rear end", "후미 상충"], ["lane change", "차로 변경"], ["crossing", "교차"]]);
  conflicts.forEach((e, i) => {
    const kind = kinds.get(e.type.toLowerCase()) || e.type;
    const label = e.time + "초 · " + kind + " · TTC " + e.ttc + "초 · PET " + e.pet + "초";
    menu.add(new Option(label, i));
  });
  el("eventControls").hidden = !conflicts.length;
  if (conflicts.length) el("safety").hidden = false;
  chooseEvent(-1);
}

function chooseEvent(index) {
  if (!Number.isInteger(index) || index < -1 || index >= conflicts.length) return;
  selectedEvent = index;
  eventFrame = -1;
  const event = conflicts[index];
  el("conflict").value = String(index);
  el("previousEvent").disabled = index <= 0;
  el("nextEvent").disabled = index >= conflicts.length - 1;
  el("eventPair").textContent = event
    ? (index + 1) + " / " + conflicts.length + " · 차량 " + event.first + " ↔ " + event.second : "";
  if (!event) return;
  const i = data.frames.findIndex(f => f[0] >= event.time);
  const earlier = i > 0 && event.time - data.frames[i - 1][0] < data.frames[i][0] - event.time;
  eventFrame = earlier ? i - 1 : i;
  selectFrame(eventFrame);
  focus = [event.x, event.y];
  zoom = Math.max(1, maxZoom * 70 / 110);
  clock = data.frames[frame][0];
  drawRoads();
  setPlaying(false);
  if (cars.getBoundingClientRect().top < 0) cars.scrollIntoView({block: "center"});
}

function graphX(time) {
  const start = data.frames[0][0];
  return 300 * (time - start) / (data.frames[data.frames.length - 1][0] - start || 1);
}

function plot() {
  speeds = data.frames.map(([, , vehicles]) => vehicles.length
    ? vehicles.reduce((sum, v) => sum + v[4], 0) * 3.6 / vehicles.length : null);
  const peak = speeds.reduce((high, v) => Math.max(high, v), 1);
  let path = "", cmd = "M";
  const stride = Math.ceil(speeds.length / 600);
  for (let i = 0; i < speeds.length; i += stride) {
    if (speeds[i] === null) {
      cmd = "M";
      continue;
    }
    path += cmd + graphX(data.frames[i][0]).toFixed(2) + " " + (55 - 52 * speeds[i] / peak).toFixed(2);
    cmd = "L";
  }
  el("trace").setAttribute("d", path);
  el("elapsed").setAttribute("d", path);
}

function selectFrame(i) {
  frame = i;
  const [time, count, vehicles] = data.frames[i];
  nextCars = new Map(data.frames[i + 1]?.[2].map(v => [v[0], v]) || []);
  el("vehicle").hidden = true;
  timeline.value = i;
  timeline.setAttribute("aria-valuetext", time + "초");
  el("time").textContent = time;
  el("active").textContent = vehicles.length;
  el("grants").textContent = data.mode === "fixed" ? "–" : vehicles.filter(v => v[6]).length;
  el("arrivals").textContent = count;
  el("speed").textContent = speeds[i]?.toFixed(1) ?? "–";
  const x = graphX(time);
  el("progress").setAttribute("width", x);
  for (const attr of ["x1", "x2"]) el("cursor").setAttribute(attr, x);
}

function tick(now) {
  clock += (now - previousTick) / 1000 * Number(el("rate").value);
  previousTick = now;
  let i = frame;
  while (i + 1 < data.frames.length && data.frames[i + 1][0] <= clock) i++;
  if (i !== frame) selectFrame(i);
  if (i === data.frames.length - 1) setPlaying(false);
  else {
    drawCars();
    animation = requestAnimationFrame(tick);
  }
}

function setPlaying(value) {
  cancelAnimationFrame(animation);
  playing = value;
  if (playing && frame === data.frames.length - 1) selectFrame(0);
  // Pausing or scrubbing always shows an actual sampled frame.
  clock = data.frames[frame][0];
  drawCars();
  el("toggle").setAttribute("aria-label", playing ? "일시 정지" : "재생");
  el("icon").setAttribute("d", playing ? "M4 3h4v14H4ZM12 3h4v14h-4Z" : "M5 3v14l12-7Z");
  el("status").textContent = playing ? "재생 중" : "일시 정지";
  el("status").classList.toggle("playing", playing);
  if (playing) {
    previousTick = performance.now();
    animation = requestAnimationFrame(tick);
  }
}

// The 600 s McT7F9 study is separate from the selected replay. Its rows
// are exported in optimizer rank order, with IDs from the evaluation order.
function showComparison(local) {
  const panel = el("comparison");
  const study = window.AREBIC_COMPARISON;
  panel.hidden = true;
  if (local || networkOf(data) !== "single" || !Array.isArray(study?.rows) ||
      !Array.isArray(study.pareto_candidates)) return;
  const base = study.rows.find(r => r.candidate === 1);
  const best = study.rows.find(r => r.candidate === study.best);
  if (!base || !best) return;
  panel.hidden = false;
  const body = el("plans");
  if (body.childElementCount) return;
  const time = best.system_time_s - base.system_time_s;
  const count = best.ssam_conflicts - base.ssam_conflicts;
  const change = (value, unit) => value === 0 ? "같았습니다."
    : Math.abs(value).toLocaleString("ko-KR") + unit + (value < 0 ? " 줄었습니다." : " 늘었습니다.");
  el("tradeoff").textContent = "기준 #1과 비교해 #" + best.candidate + "의 총 소요 시간은 " +
    change(time, "대·초") + " SSAM 상충은 " + change(count, "건");
  el("timeWinner").textContent = "시간 최소 #" + best.candidate;
  el("paretoList").textContent = "파레토 " + study.pareto_candidates.map(id => "#" + id).join(" · ");
  for (const row of study.rows) {
    const tr = document.createElement("tr");
    if (row === best) tr.className = "winner";
    else if (row === base) tr.className = "base";
    else if (study.pareto_candidates.includes(row.candidate)) tr.className = "pareto";
    const id = document.createElement("th");
    id.scope = "row";
    id.textContent = "#" + row.candidate + (row.feasible ? "" : " 제외");
    tr.append(id);
    const seconds = row.system_time_s.toLocaleString("ko-KR", {minimumFractionDigits: 3});
    for (const value of [row.cycle_s, row.greens.join("·"), seconds, row.arrived, row.ssam_conflicts]) {
      const cell = document.createElement("td");
      cell.textContent = value;
      tr.append(cell);
    }
    body.append(tr);
  }
}

function showAnalysis(summary) {
  const region = summary.regional;
  el("region").hidden = networkOf(data) === "single" || !region;
  if (!el("region").hidden) {
    const number = n => Number.isFinite(n) ? n.toLocaleString("ko-KR") : "–";
    el("edges").textContent = number(region.edges);
    el("signalsCount").textContent = number(region.signals);
    el("volume").textContent = Number.isFinite(region.hourly_volume) ? number(region.hourly_volume) + "대" : "–";
    el("demandScale").textContent = summary.scale ?? data.scale ?? "–";
    el("regionalControl").textContent = regionalControlText();
    const commands = el("adviceTotals");
    commands.hidden = data.mode !== "arebic";
    commands.textContent = "누적 진입 허가 " + number(summary.grants) + "건 · CV 속도 명령 " +
      number(summary.speed_commands) + "건";
  }
  const greens = summary.greens;
  const showGreens = networkOf(data) === "single" && data.mode === "fixed" &&
    Array.isArray(greens) && greens.length === 4 && greens.every(g => Number.isFinite(g) && g > 0);
  el("signals").hidden = !showGreens;
  if (showGreens) {
    const bar = document.querySelector(".phaseBar");
    const times = document.querySelectorAll(".phases dd");
    bar.replaceChildren();
    greens.forEach((green, i) => {
      times[i].textContent = green + "초";
      for (const duration of [green, 3, 2]) {
        const segment = document.createElement("span");
        segment.style.flexGrow = duration;
        bar.append(segment);
      }
    });
    el("cycle").textContent = "주기 " + greens.reduce((total, g) => total + g + 5, 0) + "초";
  }
  el("geometryWarning").hidden = !summary.ssm_geometry_warning;
  el("safety").hidden = el("geometryWarning").hidden;
  for (const key of ["ssm", "ssam"]) {
    const row = el(key);
    const count = summary[key + "_conflicts"];
    row.hidden = !Number.isInteger(count) || count < 0;
    if (row.hidden) continue;
    el("safety").hidden = false;
    row.cells[1].textContent = count + "건";
    ["ttc", "pet"].forEach((metric, index) => {
      const value = summary[key + "_min_" + metric + "_s"];
      row.cells[index + 2].textContent = Number.isFinite(value) ? value + "초" : "–";
    });
  }
}

let filename;
function choices(network) {
  return [...demos].filter(([, record]) => networkOf(record) === network);
}

function modeTitle(record) {
  if (policyOf(record) === "optimized") return "최적화 신호";
  return record.mode === "arebic" ? "AReBIC" : "고정 신호";
}

function regionalControlText() {
  if (data.mode === "arebic") {
    return "신호 교차로마다 AReBIC이 차량별 이동 경로의 상충을 확인해 진입을 허가하고 CV에 목표 속도를 보냅니다. 노란 테두리는 진입 허가를 받은 차량입니다.";
  }
  if (policyOf(data) === "optimized") {
    const plan = data.summary.regional_plan;
    const timing = /^(demand|uniform)-(\d+)$/.exec(plan);
    const setting = timing
      ? timing[1] === "uniform" ? "모든 진입 차로에 녹색 " + timing[2] + "초를 배정합니다."
        : "진입 차로별 녹색은 평균 " + timing[2] + "초로, 최소 5초를 확보하고 나머지를 수요에 따라 배분합니다."
      : plan === "fixed" ? "기준안인 차로별 녹색 12초가 선택됐습니다." : "";
    return "같은 수요로 시험한 신호안 중 충돌과 강제 이동이 없고 총 지체가 가장 짧은 계획을 선택했습니다. " +
      setting + " 각 녹색 뒤에는 황색 3초와 전적색 3초가 이어집니다.";
  }
  return "신호 교차로에서는 진입 차로별로 녹색 12초, 황색 3초, 전적색 3초를 차례로 배정합니다.";
}

// The simulator fingerprints the full demand XML. Compare that fingerprint,
// the observation window and the experimental conditions for all policies.
function sameTrial(records) {
  const base = records[0], source = base.summary;
  return typeof source.demand_sha256 === "string" && /^[a-f0-9]{64}$/i.test(source.demand_sha256) &&
    Number.isInteger(source.requested) && source.requested >= 0 &&
    Number.isInteger(base.duration) && base.duration > 0 && Number.isFinite(base.scale) && base.scale >= 0 &&
    records.every(record => record.summary.demand_sha256 === source.demand_sha256 &&
      ["network", "duration", "step", "seed", "scale", "penetration"].every(k => record[k] === base[k]) &&
      record.summary.requested === source.requested);
}

function validBundle(records) {
  if (!Array.isArray(records) || records.length !== 3 || !records.every(valid) ||
      !sameTrial(records) || !["va", "district"].includes(records[0].network) ||
      !policyButtons.every(button => records.some(r => r.policy === button.dataset.policy))) return false;
  const [base] = records;
  const lanes = JSON.stringify(base.lanes);
  return records.every(record => {
    const s = record.summary;
    const end = record.frames[record.frames.length - 1];
    return record.mode === (record.policy === "arebic" ? "arebic" : "fixed") &&
      ["network", "policy", "mode", "duration", "step", "seed", "scale", "penetration"]
        .every(k => record[k] === s[k]) &&
      [s.not_departed, s.departed, s.in_network].every(n => Number.isInteger(n) && n >= 0) &&
      s.requested === s.not_departed + s.departed && s.departed === s.in_network + s.arrived &&
      [s.total_delay_s, s.system_time_s, s.vehicle_km].every(n => Number.isFinite(n) && n >= 0) &&
      end[0] === record.duration && end[1] === s.arrived &&
      record.frames.length === base.frames.length &&
      record.frames.every((frame, i) => frame[0] === base.frames[i][0]) &&
      record.center.every((x, i) => x === base.center[i]) && JSON.stringify(record.lanes) === lanes;
  });
}

function showPolicies(local) {
  const network = networkOf(data);
  const panel = el("policyComparison");
  panel.hidden = true;
  for (const button of policyButtons) button.onclick = null;
  if (local || network === "single") return;
  const samples = choices(network).filter(([name]) => name !== "local");
  const group = policyButtons.map(button =>
    samples.find(([, record]) => policyOf(record) === button.dataset.policy));
  if (group.some(entry => !entry)) return;
  const records = group.map(([, record]) => record);
  const base = records[0], source = base.summary;
  const matched = sameTrial(records);
  panel.hidden = false;
  el("mismatch").hidden = matched;
  el("policyResults").hidden = !matched;
  el("matchedDemand").textContent = matched
    ? "수요 파일 일치 · 출발 요청 " + source.requested.toLocaleString("ko-KR") + "대 · " +
      base.duration + "초 · 시드 " + base.seed + " · CV " + Number((base.penetration * 100).toFixed(2)) + "%"
    : "";
  policyButtons.forEach((button, index) => {
    const [key, record] = group[index];
    button.setAttribute("aria-pressed", record === data);
    button.onclick = () => { if (record !== data) load(key); };
  });
  if (!matched) return;
  const rows = records.map(record => record.summary);
  const perRequest = row => row.requested > 0 && Number.isFinite(row.total_delay_s)
    ? row.total_delay_s / row.requested : null;
  metricTable("efficiency", records, [
    ["총 지체", "대·초", "total_delay_s", 1, true],
    ["요청당 지체", "초", perRequest, 2],
    ["총 소요 시간", "대·초", "system_time_s", 1],
    ["총주행 거리", "대·km", "vehicle_km", 2],
    ["출발", "대", "departed"],
    ["도착", "대", "arrived"],
    ["종료 시 운행 중", "대", "in_network"],
    ["미출발", "대", "not_departed"]
  ]);
  metricTable("risk", records, [
    ["SSAM 상충", "건/1,000대·km", "ssam_per_1000_vehicle_km", 2, true],
    ["SSAM 상충", "건", "ssam_conflicts"],
    ["SSAM 최소 TTC", "초", "ssam_min_ttc_s", 2],
    ["SSAM 최소 PET", "초", "ssam_min_pet_s", 2],
    ["SUMO SSM 상충", "건/1,000대·km", "ssm_per_1000_vehicle_km", 2],
    ["SUMO SSM 상충", "건", "ssm_conflicts"],
    ["충돌", "건", "collisions"],
    ["강제 이동", "건", "teleports"]
  ]);
  el("policyWarning").hidden = !rows.some(row => row.ssm_geometry_warning);
}

function metricTable(id, records, metrics) {
  const table = el(id);
  const heading = document.createElement("tr");
  for (const record of [null, ...records]) {
    const cell = document.createElement("th");
    cell.scope = "col";
    cell.textContent = record ? modeTitle(record) : "지표";
    if (record === data) cell.className = "chosen";
    heading.append(cell);
  }
  table.tHead.replaceChildren(heading);
  const body = table.tBodies[0];
  body.replaceChildren();
  for (const [label, unit, key, digits = 0, primary = false] of metrics) {
    const row = document.createElement("tr");
    if (primary) row.className = "primaryMetric";
    const name = document.createElement("th");
    name.scope = "row";
    name.textContent = label;
    const suffix = document.createElement("small");
    suffix.textContent = " (" + unit + ")";
    name.append(suffix);
    row.append(name);
    const values = records.map(({summary}) => typeof key === "function" ? key(summary) : summary[key]);
    const peak = Math.max(0, ...values.filter(Number.isFinite));
    values.forEach((value, i) => {
      const cell = document.createElement("td");
      if (records[i] === data) cell.className = "chosen";
      const warn = typeof key === "string" && key.startsWith("ssm_") && records[i].summary.ssm_geometry_warning;
      cell.textContent = Number.isFinite(value)
        ? value.toLocaleString("ko-KR", {maximumFractionDigits: digits}) + (warn ? "*" : "") : "–";
      if (primary) {
        const delta = document.createElement("small");
        delta.textContent = i === 0 ? "기준" : "–";
        if (i && Number.isFinite(value) && Number.isFinite(values[0]) && values[0] > 0) {
          const change = (value / values[0] - 1) * 100;
          delta.textContent = change.toLocaleString("ko-KR",
            {signDisplay: "exceptZero", maximumFractionDigits: 1}) + "%";
        }
        cell.append(delta);
        if (peak && Number.isFinite(value)) cell.style.setProperty("--bar", (100 * value / peak) + "%");
      }
      if (["collisions", "teleports"].includes(key) && value > 0) cell.classList.add("incident");
      row.append(cell);
    });
    body.append(row);
  }
}

function showChoices(key) {
  const network = networkOf(data);
  for (const button of networkButtons) {
    button.disabled = !choices(button.dataset.network).length;
    button.setAttribute("aria-pressed", button.dataset.network === network);
  }
  const select = el("example");
  select.replaceChildren();
  for (const [name, record] of choices(network)) {
    const cv = Number((100 * record.penetration).toFixed(2));
    const title = name === "optimized" ? "최적화 신호" : modeTitle(record);
    select.add(new Option(name === "local" ? filename : title + " · CV " + cv + "%", name));
  }
  select.value = key;
  const local = key === "local";
  const prefix = local ? modeTitle(data) +
    " · CV " + Number((data.penetration * 100).toFixed(2)) + "% · " : "";
  const replayStep = data.replay_step ?? data.step;
  const simulation = replayStep === data.step ? "" : "계산 " + data.step + "초 · ";
  el("settings").textContent = prefix + simulation + "기록 " + replayStep + "초 · 시드 " + data.seed;
}

function fileError(message) {
  el("error").hidden = false;
  el("error").textContent = message;
}

function openRecord(file, name) {
  const comparison = file?.format === "arebic-comparison-v1";
  if (comparison && !validBundle(file.records)) {
    fileError("비교 기록의 세 제어 방식과 도로망, 수요, 실험 조건이 일치하는지 확인하세요.");
    return;
  }
  if (!comparison && !valid(file)) {
    fileError("기록을 읽을 수 없습니다. --replay로 만든 replay.json 또는 comparison.replay.json을 여세요.");
    return;
  }
  // Keep local data in a separate collection, even for the same VA network.
  // Nothing from the file is placed in the URL, storage, or bundled examples.
  filename = name;
  demos = comparison ? new Map(policyButtons.map(button => {
    const key = button.dataset.policy;
    return [key, file.records.find(record => record.policy === key)];
  })) : new Map([["local", file]]);
  el("imported").hidden = false;
  el("importName").textContent = (comparison ? "내 비교 실험 · " : "내 주행 기록 · ") + name;
  data = null;
  load(comparison ? "fixed" : "local");
}

function load(key) {
  const record = demos.get(key);
  if (!valid(record)) {
    fileError("주행 기록을 읽을 수 없습니다. 다른 기록을 선택하세요.");
    return;
  }
  if (demos === bundled) lastDemo = key;
  const local = key === "local";
  const compare = Boolean(data) && !local && networkOf(data) === networkOf(record);
  const resume = compare && playing;
  const time = compare && data.frames[frame][0];
  data = record;
  const fixed = data.mode === "fixed", s = data.summary;
  const seconds = value => value === null ? "–" : value.toFixed(1) + "초";
  el("error").hidden = true;
  showChoices(key);
  showAnalysis(s);
  showComparison(local);
  showPolicies(local);
  showConflicts();
  el("grantKey").hidden = fixed;
  if (networkOf(data) !== "single") {
    el("method").textContent = "세 방식은 신호 교차로의 제어 방법만 바꿉니다. 신호가 없는 교차로는 모두 같은 우선 통행 규칙을 따릅니다.";
    if (data.replay_step > data.step) {
      el("method").textContent += " 이 예제는 " + data.step + "초마다 시뮬레이션과 안전 분석에 필요한 정보를 수집하고, 웹에서는 " + data.replay_step + "초 간격으로 기록을 재생합니다.";
    }
  } else if (key === "optimized") {
    el("method").textContent = "여러 신호 주기와 녹색 시간 조합을 같은 수요로 시험한 뒤, 충돌과 강제 이동이 없는 후보 중 차량이 소요한 총시간이 가장 짧은 계획을 선택했습니다. 출발을 기다리거나 아직 도착하지 않은 차량의 시간도 포함합니다.";
  } else {
    el("method").textContent = fixed
      ? "고정 신호는 미리 정한 순서와 시간에 따라 차량을 보냅니다. 개별 진입 허가는 적용하지 않습니다."
      : "AReBIC은 차량별 경로에서 같은 지점을 점유하는 시간을 예측해 진입 순서를 정합니다. 청록색 선은 정지선까지 300, 200, 100 ft가 남은 지점입니다.";
  }
  el("total").textContent = s.arrived + "대";
  el("remaining").textContent = s.in_network != null ? s.in_network + "대" : "–";
  el("pending").textContent = s.not_departed != null ? s.not_departed + "대" : "–";
  el("duration").textContent = seconds(s.mean_duration_s);
  el("waiting").textContent = seconds(s.mean_waiting_s);
  el("collisions").textContent = s.collisions + "건";
  el("teleports").textContent = s.teleports + "건";
  for (const metric of ["collisions", "teleports"]) {
    el(metric).classList.toggle("warning", s[metric] > 0);
  }
  timeline.max = data.frames.length - 1;
  el("controls").disabled = data.frames.length < 2;
  el("end").textContent = data.frames[data.frames.length - 1][0];
  plot();
  // Keep the same simulation time when comparing runs with different steps.
  let index = local ? 0 : Math.floor(data.frames.length / 2);
  if (compare) {
    index = data.frames.findIndex(f => f[0] >= time);
    if (index < 0) index = data.frames.length - 1;
  }
  prepareMap();
  if (!compare) {
    focus = [...data.center];
    zoom = networkOf(data) === "single" ? 2.6 : 1;
  }
  selectFrame(index);
  clock = data.frames[frame][0];
  drawRoads();
  setPlaying(resume);
}

el("toggle").onclick = () => setPlaying(!playing);
el("rewind").onclick = () => { chooseEvent(-1); selectFrame(0); setPlaying(false); };
timeline.oninput = () => { chooseEvent(-1); selectFrame(Number(timeline.value)); setPlaying(false); };
el("conflict").onchange = event => {
  chooseEvent(Number(event.target.value));
  drawCars();
};
el("previousEvent").onclick = () => chooseEvent(selectedEvent - 1);
el("nextEvent").onclick = () => chooseEvent(selectedEvent + 1);
el("out").onclick = () => zoomAt(1 / 1.6);
el("in").onclick = () => zoomAt(1.6);
el("fit").onclick = () => zoomAt(0);
el("example").onchange = event => load(event.target.value);
for (const button of networkButtons) {
  button.disabled = true;
  button.onclick = () => {
    const network = button.dataset.network;
    if (network !== networkOf(data)) load(choices(network)[0][0]);
  };
}
el("open").onclick = () => el("file").click();
el("restoreExamples").onclick = () => {
  el("imported").hidden = true;
  el("importName").textContent = "";
  filename = undefined;
  data = null;
  demos = bundled;
  load(lastDemo);
};
el("file").onchange = async event => {
  const file = event.target.files[0];
  if (!file) return;
  event.target.value = "";
  let record;
  try { record = JSON.parse(await file.text()); }
  catch { record = null; }
  openRecord(record, file.name);
};
function pan(dx, dy) {
  if (!data || zoom === 1) return;
  focus[0] -= dx / scale;
  focus[1] += dy / scale;
  if (!redraw) redraw = requestAnimationFrame(() => {
    redraw = null;
    drawRoads();
  });
}

cars.addEventListener("wheel", event => {
  if (!data || event.ctrlKey) return;
  const delta = event.deltaY * (event.deltaMode === 0 ? 1 : 16);
  const factor = Math.exp(-Math.max(-300, Math.min(300, delta)) * 0.004);
  if ((factor < 1 && zoom === 1) || (factor > 1 && zoom === maxZoom)) return;
  event.preventDefault();
  zoomAt(factor, event.offsetX - width / 2, event.offsetY - height / 2);
}, {passive: false});

cars.onkeydown = event => {
  const moves = {ArrowUp: [0, 50], ArrowDown: [0, -50], ArrowLeft: [50, 0], ArrowRight: [-50, 0]};
  if (Object.hasOwn(moves, event.key)) pan(...moves[event.key]);
  else if (event.key === "+" || event.key === "=") zoomAt(1.6);
  else if (event.key === "-") zoomAt(1 / 1.6);
  else if (event.key === "Home") zoomAt(0);
  else return;
  event.preventDefault();
};

cars.onpointerdown = event => {
  if (!event.isPrimary || event.button !== 0) return;
  cars.setPointerCapture(event.pointerId);
  drag = event;
  inspectCar(event);
};
cars.onpointermove = event => {
  if (!event.isPrimary) return;
  if (drag) {
    pan(event.clientX - drag.clientX, event.clientY - drag.clientY);
    drag = event;
  } else inspectCar(event);
};
cars.onlostpointercapture = () => { drag = null; };

function inspectCar(event) {
  const x = event.offsetX - width / 2, y = event.offsetY - height / 2;
  let distance = Math.max(12, 2.6 * scale);
  const label = el("vehicle");
  label.hidden = true;
  for (const [px, py, id, speed, grant] of targets) {
    const d = Math.hypot(x - px, y - py);
    if (d < distance) {
      label.textContent = id + " · " + (speed * 3.6).toFixed(1) + " km/h" +
        (grant && data.mode === "arebic" ? " · 진입 허가" : "");
      label.hidden = false;
      distance = d;
    }
  }
}
cars.onpointerleave = event => {
  if (event.pointerType === "mouse") el("vehicle").hidden = true;
};
document.onvisibilitychange = () => { if (document.hidden && playing) setPlaying(false); };
new ResizeObserver(drawRoads).observe(roads);
load(lastDemo);
