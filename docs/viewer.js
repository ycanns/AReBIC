"use strict";

// Classic scripts keep this viewer usable directly from file://.
const {t, en, bullets} = window.AREBIC_LANG;
const locale = en ? "en-US" : "ko-KR";
const sec = t("초", " s");
const vehiclesUnit = t("대", "");
const eventsUnit = t("건", "");
const junctionName = id => en ? "Junction " + id : id + "번 교차로";
const conflictZone = t("299·300번 상충 구역", "Conflict zone 299/300");
const seedLabel = seed => seed === "pooled" ? t("시드 1~3 합산", "Seeds 1–3 pooled") : t("시드 ", "Seed ") + seed;

const el = id => document.getElementById(id);
const timeline = el("timeline");
const roads = el("roads");
const cars = el("cars");
const networkButtons = document.querySelectorAll("[data-network]");
const policyButtons = [...document.querySelectorAll("[data-policy]")];
const originalButtons = policyButtons.filter(button => button.dataset.policy !== "improved");
const networkOf = record => record.network || "single";
const policyOf = record => record.policy ?? record.summary.policy ?? record.mode;
const isHybrid = record => record.hybrid || policyOf(record) === "hybrid";
const hasRequestPlans = record => record.orchestrate || isHybrid(record);
const bundled = new Map(Object.entries(window.AREBIC_DEMOS || {}));
for (const [name, record] of Object.entries(window.AREBIC_REQUESTS || {})) bundled.set(name, record);
const rse = window.AREBIC_RSE;
const lamps = window.AREBIC_INDICATORS;
let coverage = [], showCoverage = true, blinker, lastTable, requestView;
const query = new URLSearchParams(window.location.search);
const requestedDemo = query.get("demo");
let initialJunction = query.get("junction");
let initialVehicle = query.get("vehicle");
let lastDemo = bundled.has(requestedDemo) ? requestedDemo
  : bundled.has("single_requests") ? "single_requests" : bundled.keys().next().value;
let demos = bundled;
const laneWidth = 3.66;
const stopLine = 3 * laneWidth + 6.5; // Matches the geometry in arebic/scenario.py
let data, speeds, nextCars, width, height, scale;
let frame = 0, zoom = 1, playing = false, clock = 0, previousTick, animation;
let targets = [], drag, redraw, followed = null;
let focus, bounds, roadPath, maxZoom, fitScale, roadLines, detail;
let junctions = [], signals = [], markers = [], selectedJunction = null;
let traffic, junctionCounts, route;
const profile = window.AREBIC_PROFILE.create(i => {
  chooseEvent(-1);
  selectFrame(i);
  setPlaying(false);
});
const od = window.AREBIC_OD_MAP.create(() => zoomAt(0), point => {
  if (route) route.view = "free";
  focus = [point.x, point.y];
  zoom = zoomFor(260);
  drawRoads();
}, () => drawRoads());
const priorityChanges = new Map([
  ["32", [
    t("도로망 변환 중 생긴 교차를 없애기 위해 우측 분기 연결부를 오른쪽으로 7 m(두 차로 폭) 이동",
      "Right fork shifted 7 m (two lanes) to the right to remove a crossing introduced during network conversion")
  ]],
  ["82", [
    t("두 분기가 갈라지기 전 교차로 내부 직진 차로에서만 승용차의 오른쪽 차로 변경 제한",
      "Rightward lane changes by cars restricted only on the internal through lane before the split")
  ]],
  ["299", [
    t("299번과 300번을 한 교차로로 연결", "Junctions 299 and 300 combined into a single junction"),
    t("원본 상충 구역을 반영해 511→341 차량은 진입 전에 340→342의 두 직진 차로에 양보",
      "Vehicles on 511→341 yield before entry to both through lanes on 340→342, following the original conflict zone"),
    t("직진 차량은 후미가 구역을 벗어날 때까지 차로 유지", "Through vehicles stay in lane until their rear clears the zone")
  ]],
  ["302", [
    t("349→348 직진 차량의 교차로 내부 차로 변경 제한", "Through vehicles on 349→348 must stay in lane inside the junction"),
    t("344번에서 오는 차량은 진입 전 양보", "Vehicles approaching from 344 yield before entry"),
    t("정체 때 두 직진 경로가 겹치는 내부 공간을 단일 상충 구역으로 처리",
      "One conflict zone covers the space where the two through movements can overlap in congestion")
  ]],
  ["335", [
    t("교차로 내부 대기 공간이 짧아 v546에서 회전하는 두 경로 모두 진입 전 양보",
      "Both turns from v546 yield before entry because there is little room to wait inside the junction")
  ]]
]);
const pointers = new Map();
let readGeneration = 0, buffering = false, pooled = false;
let scrubTimer;
let conflicts = [], selectedEvent = -1, eventFrame = -1;
let pairRecords = [];
let queueSeries = "slow76";

function valid(record, remote = false) {
  const list = Array.isArray;
  const finite = Number.isFinite;
  const point = p => list(p) && p.length === 2 && p.every(n => finite(n) && Math.abs(n) < 1e10);
  const count = n => Number.isInteger(n) && n >= 0;
  const flag = f => typeof f === "boolean" || f === 1 || f === 0;
  const car = v => list(v) && (typeof v[0] === "string" || count(v[0])) &&
    v.slice(1, 5).every(finite) && flag(v[5]) && flag(v[6]) &&
    (v.length === 7 || (count(v[7]) && v[7] < 8 && typeof v[8] === "string" && finite(v[9]) &&
      (v.length === 10 || rse.validPlan(v[10]))));
  const s = record?.summary;
  return s && ["single", "va", "district"].includes(networkOf(record)) &&
    finite(record.step) && record.step > 0 && Number.isInteger(record.seed) &&
    ["arebic", "fixed"].includes(record.mode) && finite(record.penetration) &&
    record.penetration >= 0 && record.penetration <= 1 && point(record.center) &&
    list(record.lanes) && record.lanes.length &&
    record.lanes.every(lane => list(lane) && lane.length > 1 && lane.every(point)) &&
    list(record.frames) && record.frames.length &&
    record.frames.every((f, i, all) => list(f) && finite(f[0]) &&
      (!i || f[0] > all[i - 1][0]) && count(f[1]) &&
      (remote && record.stream === true ? (f[3] === null || finite(f[3])) && count(f[4])
        : list(f[2]) && f[2].every(car))) &&
    [s.arrived, s.collisions, s.teleports].every(count) &&
    [s.mean_duration_s, s.mean_waiting_s].every(n => n === null || finite(n));
}

// Keep a modest overscan around a close-up so vehicle tracking rarely has to
// rebuild the visible paths. Canvas backing stores never grow with map zoom.
function lineBounds(points) {
  let left = Infinity, right = -Infinity, bottom = Infinity, top = -Infinity;
  for (const [x, y] of points) {
    left = Math.min(left, x);
    right = Math.max(right, x);
    bottom = Math.min(bottom, y);
    top = Math.max(top, y);
  }
  return {left, right, bottom, top, points};
}

function pathFor(lines, area) {
  const path = new Path2D();
  for (const {left, right, bottom, top, points} of lines) {
    if (area && (right < area.left || left > area.right || top < area.bottom || bottom > area.top)) continue;
    path.moveTo(points[0][0], -points[0][1]);
    for (let i = 1; i < points.length; i++) path.lineTo(points[i][0], -points[i][1]);
  }
  return path;
}

function visibleRoads() {
  const dx = width / (2 * scale), dy = height / (2 * scale);
  const [x, y] = focus;
  if (detail && detail.left < x - dx && detail.right > x + dx &&
      detail.bottom < y - dy && detail.top > y + dy) return detail;
  detail = {left: x - dx - 100, right: x + dx + 100, bottom: y - dy - 100, top: y + dy + 100};
  for (const [name, lines] of Object.entries(roadLines)) detail[name] = pathFor(lines, detail);
  return detail;
}

function prepareJunctions(nodes, priorityNodes) {
  const points = list => Array.isArray(list) ? list.filter(n => n && Number.isFinite(n.x) && Number.isFinite(n.y)
    && (Number.isInteger(n.id) || typeof n.id === "string"))
    .map(n => ({id: String(n.id), x: n.x, y: n.y})).sort((a, b) => Number(a.id) - Number(b.id)) : [];
  signals = points(nodes);
  const priority = points(priorityNodes).filter(n => priorityChanges.has(n.id))
    .map(n => ({...n, priority: true}));
  junctions = [...signals, ...priority];
  const menu = el("junction");
  menu.replaceChildren(new Option(t("전체 보기 · ", "All junctions · ") + junctions.length + t("곳", ""), ""));
  for (const [label, group] of [[t("신호 교차로 ", "Signalized · ") + signals.length + t("곳", ""), signals],
                               [t("분석한 우선통행 교차로", "Priority junctions studied"), priority]]) {
    if (!group.length) continue;
    const section = document.createElement("optgroup");
    section.label = label;
    for (const node of group) {
      const title = node.id === "299" ? conflictZone : junctionName(node.id);
      section.append(new Option(title, node.id));
    }
    menu.append(section);
  }
  el("junctionControls").hidden = !junctions.length;
  el("priorityGuide").hidden = !priority.length;
  el("stopGuide").hidden = !data.stops || demos !== bundled || !signals.length;
  el("exitGuide").hidden = !pairRecords.includes(data) || !data.exitStudy;
  selectedJunction = junctions.find(n => n.id === selectedJunction?.id) ?? null;
  if (selectedJunction) menu.value = selectedJunction.id;
  showJunctionReport();
}

// SUMO y coordinates increase northward. Only show the packaged road markings
// on local files if the underlying geometry matches the shipped road network.
function prepareMap() {
  const network = networkOf(data);
  let map = demos === bundled ? data.map : null;
  if (!map && network !== "single") {
    const lanes = JSON.stringify(data.lanes);
    map = [window.AREBIC_IMPROVED, window.AREBIC_HOUR].map(index => index?.maps?.[network])
      .find(candidate => candidate && JSON.stringify(candidate.lanes) === lanes);
  }
  const markings = map?.markings;
  const region = data.coverage ?? map?.coverage;
  coverage = data.mode === "arebic" && rse.valid(region) ?
    region.lanes.map(s => ({...s, ...lineBounds(s.points)})) : [];
  const tools = el("coverageTools");
  tools.hidden = !coverage.length;
  el("coverageToggle").setAttribute("aria-pressed", showCoverage);
  blinker = lamps.create(data);
  const inferred = streamed() && window.AREBIC_TURNS?.[data.chunks.join(".")];
  el("turnTools").hidden = !inferred && !data.turns;
  el("mapTools").hidden = tools.hidden && el("turnTools").hidden;
  el("lampSource").textContent = inferred ? t("주행 경로 기반 추정", "Inferred from paths")
    : t("SUMO · 경로 보완", "SUMO + paths");
  el("turnRight").disabled = !blinker.example(1);
  el("turnLeft").disabled = !blinker.example(2);
  el("requestPanel").hidden = !hasRequestPlans(data);
  lastTable = null;
  requestView = null;
  prepareJunctions(data.junctions ?? map?.junctions, demos === bundled && map?.priority);
  roadLines = {
    lanes: data.lanes.map(lineBounds),
    dividers: (markings?.dividers || []).map(lineBounds),
    stops: (markings?.stops || []).map(lineBounds)
  };
  roadPath = pathFor(roadLines.lanes);
  detail = null;
  let left = Infinity, right = -Infinity, bottom = Infinity, top = -Infinity;
  for (const lane of roadLines.lanes) {
    left = Math.min(left, lane.left);
    right = Math.max(right, lane.right);
    bottom = Math.min(bottom, lane.bottom);
    top = Math.max(top, lane.top);
  }
  bounds = {left, right, bottom, top, center: [(left + right) / 2, (bottom + top) / 2]};
}

// This diagnostic is always for the entire displayed seed, never a moving
// window or the three-seed comparison. Sum the counts before taking ratios.
function showJunctionReport() {
  plotTraffic();
  const panel = el("junctionReport");
  panel.hidden = true;
  el("siteTools").hidden = true;
  el("exitLive").hidden = true;
  el("junction302").hidden = true;
  priorReplay.select(selectedJunction?.priority ? selectedJunction.id : null);
  if (demos !== bundled || networkOf(data) === "single") return;
  const node = selectedJunction;
  el("priorityNote").hidden = !node?.priority;
  el("entryStats").hidden = Boolean(node?.priority);
  if (node?.priority) {
    el("junctionScope").textContent = node.id === "299" ? conflictZone
      : en ? "Priority junction " + node.id : node.id + "번 우선통행 교차로";
    el("reportRun").textContent = t("모든 방식 공통 · 신호 없이 우선통행", "Same right of way under all policies · No signals");
    bullets(el("priorityNote"), priorityChanges.get(node.id));
    if (["299", "302"].includes(node.id) && pairRecords.includes(data)) {
      el("reportRun").textContent = modeTitle(data) + " · " + seedLabel(data.seed) + t(" · 전체 1시간", " · Full hour");
      showSiteTools();
      if (node.id === "302") {
        el("junction302").hidden = false;
        const row = data.exitStudy?.row;
        el("current302").textContent = row ? t("시드 1 · 반경 30 m 교차형 상충 ", "Seed 1 · Crossing conflicts within 30 m ") +
          row.j302_crossing.toLocaleString(locale) + t("건 · SUMO 충돌 ", " · SUMO collisions ") + row.j302_collisions + eventsUnit : "";
      }
    }
    panel.hidden = false;
    return;
  }
  if (!data.stops || !signals.length) return;
  const totals = {entries: 0, stopped: 0, rolling: 0, pending: 0, pending_stopped: 0, interrupted: 0};
  for (const signal of node ? [node] : signals) {
    const row = data.stops[signal.id];
    for (const key of Object.keys(totals)) {
      if (!Number.isInteger(row?.[key]) || row[key] < 0) return;
      totals[key] += row[key];
    }
  }
  const {entries, stopped, rolling, pending, pending_stopped, interrupted} = totals;
  if (entries !== stopped + rolling || pending_stopped > pending) return;
  const count = n => n.toLocaleString(locale) + eventsUnit;
  const percent = entries ? 100 * stopped / entries : null;
  const rate = percent === null ? "–" : percent > 99.9 && rolling ? t("99.9% 초과", ">99.9%")
    : percent < 0.1 && stopped ? t("0.1% 미만", "<0.1%") : percent.toFixed(1) + "%";
  el("junctionScope").textContent = node
    ? (en ? "Signalized junction " + node.id : node.id + "번 신호 교차로")
    : t("전체 신호 교차로 ", "All signalized junctions · ") + signals.length + t("곳", "");
  el("reportRun").textContent = modeTitle(data) + " · " + seedLabel(data.seed) +
    t(" · 전체 ", " · Full run · ") + (data.duration === 3600 ? t("1시간", "1 h") : data.duration + sec);
  el("stopRate").textContent = t("진입 전 정지율 ", "Stop rate before entry ") + rate;
  el("entryCount").textContent = t("정지선 통과 ", "Entries ") + count(entries);
  el("afterStop").textContent = t("정지 후 진입 ", "After stopping ") + count(stopped);
  el("withoutStop").textContent = t("무정지 진입 ", "Without stopping ") + count(rolling);
  const status = [t("종료 시 미진입 ", "Awaiting entry at end ") + count(pending) +
    (pending ? t(" (정지 이력 ", " (stopped ") + count(pending_stopped) + ")" : "")];
  if (interrupted) status.push(t("관측 중단 ", "Interrupted observations ") + count(interrupted));
  const last = node && data.stops[node.id].last_entry_s;
  if (entries && Number.isFinite(last)) status.push(t("마지막 진입 ", "Last entry ") + last.toLocaleString(locale) + sec);
  el("entryStatus").textContent = status.join(" · ");
  if (node?.id === "67" && pairRecords.includes(data)) {
    showSiteTools();
    if (data.exitStudy) showQueue();
  }
  panel.hidden = false;
}

function updateQueue() {
  if (el("exitLive").hidden || !data.exitStudy) return;
  const [outer, inner] = data.exitStudy.row[queueSeries][frame];
  el("exitNow").textContent = t("v76 · 0번 차로 ", "v76 · Lane 0 ") + outer + t("대 · 1번 차로 ", " · Lane 1 ") + inner + vehiclesUnit;
  const x = 600 * frame / (data.frames.length - 1);
  for (const key of ["x1", "x2"]) el("exitCursor").setAttribute(key, x);
}

function showQueue() {
  const slow = queueSeries === "slow76";
  el("queueMotion").setAttribute("aria-pressed", slow);
  el("queueStop").setAttribute("aria-pressed", !slow);
  const series = data.exitStudy[queueSeries];
  const peak = Math.max(...series), peakFrame = series.indexOf(peak);
  // Use a common y scale when switching controllers. Each 30-second
  // column keeps the largest single measurement in that interval.
  const metric = slow ? "v76_max_queue_vehicles" : "v76_max_stopped_vehicles";
  const ceiling = Math.max(1, ...pairRecords.map(r => r.exitStudy?.row[metric] ?? 0));
  const peaks = Array(120).fill(0);
  series.forEach((count, i) => {
    const column = Math.floor(i * peaks.length / series.length);
    peaks[column] = Math.max(peaks[column], count);
  });
  el("exitBars").setAttribute("d", peaks.map((count, i) =>
    "M" + i * 5 + " 40v-" + (count * 40 / ceiling) + "h4V40Z").join(""));
  el("exitRange").textContent = (slow ? t("두 차로 중 큰 값", "Larger lane count") : t("두 차로 합계", "Both lanes combined")) +
    t(" · 30초별 최대 · 0~", " · Peak per 30 s · 0–") + ceiling + t("대", " veh");
  el("exitLive").hidden = false;
  const button = el("jumpPeak");
  button.disabled = peak === 0;
  button.textContent = button.disabled ? (slow ? t("저속 차량 없음", "No slow vehicles") : t("정지 차량 없음", "No stopped vehicles"))
    : (slow ? t("저속", "Slow") : t("정지", "Stopped")) + t(" 최대 ", " peak ") + peak +
      t("대 · ", " · Jump to ") + data.frames[peakFrame][0] + t("초로 이동", " s");
  button.onclick = () => {
    goToJunction(selectedJunction);
    selectFrame(peakFrame);
    setPlaying(false);
    cars.scrollIntoView({block: "center"});
  };
  updateQueue();
}

function showSiteTools() {
  const other = pairRecords.find(record => record !== data);
  el("siteTools").hidden = false;
  el("switchController").textContent = en ? modeTitle(other) + " at the same time" : "같은 시각의 " + modeTitle(other) + " 보기";
  el("switchController").onclick = () => load(networkOf(other) + "_" + policyOf(other));
  const crossing = selectedJunction.id === "299";
  const radius = el("siteRadius");
  const menu = el("siteEvent");
  radius.hidden = selectedJunction.id !== "67";
  menu.hidden = selectedJunction.id === "302";
  if (menu.hidden) return;
  const wide = !crossing && radius.value === "100";
  const key = crossing ? "crossing299" : wide ? "indices" : "indices30";
  const kind = crossing ? "crossing" : "rear end";
  // Use the exact SSAM selection. The replay rounds its coordinates to 1 cm.
  const ids = window.AREBIC_PAIRED[key]?.[networkOf(data)]?.[policyOf(data)];
  menu.hidden = !Array.isArray(ids) || ids.some(i => conflicts[i]?.type !== kind);
  if (menu.hidden) return;
  menu.disabled = !ids.length;
  menu.setAttribute("aria-label", crossing
    ? t("299·300번 반경 30 m 교차형 상충 선택", "Select a crossing conflict within 30 m of 299/300")
    : t("67번 반경 ", "Select a rear-end conflict within ") + (wide ? 100 : 30) + t(" m 추돌형 상충 선택", " m of junction 67"));
  const options = ids.map(i => {
    const e = conflicts[i];
    return new Option(e.time + sec + " · TTC " + e.ttc + sec + " · " + e.first + " ↔ " + e.second, i);
  });
  const title = (crossing ? t("반경 30 m 교차형 상충", "Crossing conflicts within 30 m") : t("추돌형 상충", "Rear-end conflicts")) +
    " · " + ids.length.toLocaleString(locale) + eventsUnit;
  menu.replaceChildren(new Option(title, "-1"), ...options);
  menu.onchange = () => chooseEvent(Number(menu.value), selectedJunction);
}

function clearTracking() {
  followed = null;
  route = null;
  profile.clear();
  el("routeKey").hidden = true;
  el("tracking").hidden = true;
  el("vehicle").hidden = true;
  cars.classList.remove("target");
}

function clearJunction() {
  if (!selectedJunction) return;
  selectedJunction = null;
  el("junction").value = "";
  showJunctionReport();
}

function zoomFor(metres) {
  return Math.max(1, Math.min(maxZoom, Math.min(width, height) / (metres * fitScale)));
}

function goToJunction(node) {
  if (route) route.view = "free";
  chooseEvent(-1);
  selectedJunction = node;
  el("junction").value = node.id;
  showJunctionReport();
  focus = [node.x, node.y];
  zoom = zoomFor(hasRequestPlans(data) && !node.priority ? 265 : width < 500 ? 80 : 110);
  drawRoads();
}

function busyJunction() {
  const vehicles = data.frames[frame][2];
  if (!vehicles?.length || !signals.length) return;
  let best, peak = -1, minDistance = Infinity;
  for (const node of signals) {
    let count = 0, nearest = Infinity;
    for (const v of vehicles) {
      const dx = v[1] - node.x, dy = v[2] - node.y;
      const distance = dx * dx + dy * dy;
      if (distance <= 75 * 75) count++;
      nearest = Math.min(nearest, distance);
    }
    if (count > peak || (count === peak && nearest < minDistance)) {
      best = node;
      peak = count;
      minDistance = nearest;
    }
  }
  goToJunction(best);
}

// Resolve a shared junction and vehicle only in the named public record,
// once the first frame has loaded. IDs are reused across simulations.
function openInitialView() {
  if (!initialJunction && !initialVehicle) return;
  if (demos !== bundled || bundled.get(requestedDemo) !== data) {
    initialJunction = initialVehicle = null;
    return;
  }
  if (buffering) return;
  const requested = initialJunction, vehicle = initialVehicle;
  initialJunction = initialVehicle = null;
  if (requested === "busy") busyJunction();
  else {
    const id = requested === "300" && pairRecords.includes(data) ? "299" : requested;
    const node = junctions.find(n => String(n.id) === id);
    if (node) goToJunction(node);
  }
  if (vehicle && data.frames[frame][2].some(car => car[0] === vehicle)) follow(vehicle);
}

function zoomAt(factor, x = 0, y = 0) {
  if (!data || !scale) return;
  const next = Math.max(1, Math.min(maxZoom, zoom * factor));
  if (route && (route.view !== "follow" || next === 1 || x || y)) route.view = "free";
  // Keep the location under the cursor fixed while zooming.
  const delta = (1 - zoom / next) / scale;
  focus = [focus[0] + x * delta, focus[1] - y * delta];
  zoom = next;
  if (zoom === 1) focus = [...bounds.center];
  drawRoads();
}

function spacing(pixels) {
  const metres = pixels / scale;
  const unit = 10 ** Math.floor(Math.log10(metres));
  return unit * (metres / unit >= 5 ? 5 : metres / unit >= 2 ? 2 : 1);
}

function drawRoads(repaint = true) {
  if (!data) return;
  width = roads.clientWidth;
  height = roads.clientHeight;
  if (!width || !height) return;
  const single = networkOf(data) === "single";
  const {left, right, bottom, top} = bounds;
  fitScale = 0.91 * Math.min(width / Math.max(right - left, 1), height / Math.max(top - bottom, 1));
  maxZoom = Math.max(1, Math.min(width, height) / (30 * fitScale));
  if (route?.view === "fit" && route.bounds) {
    const b = route.bounds;
    focus = [(b.left + b.right) / 2, (b.bottom + b.top) / 2];
    zoom = Math.max(1, Math.min(width * .79 / Math.max(45, b.right - b.left),
      height * .68 / Math.max(45, b.top - b.bottom)) / fitScale);
  }
  zoom = Math.min(maxZoom, zoom);
  scale = fitScale * zoom;
  if (zoom === 1 && route?.view !== "free") focus = [...bounds.center];
  focus[0] = Math.max(left, Math.min(right, focus[0]));
  focus[1] = Math.max(bottom, Math.min(top, focus[1]));
  // Keep the selected junction's report while inspecting its lanes.
  if (selectedJunction && (zoom === 1 || scale < 0.75 ||
      Math.abs(selectedJunction.x - focus[0]) * scale > width / 2 ||
      Math.abs(selectedJunction.y - focus[1]) * scale > height / 2)) clearJunction();
  const dpi = Math.min(window.devicePixelRatio || 1, 3, 8192 / Math.max(width, height));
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
  const close = !single && scale > 0.75 ? visibleRoads() : null;
  const strokes = single ? [["#1c3946", 6], ["#778993", 1.7], ["#354b58", 0.35]]
    : scale < 0.3 ? [["#587785", 0.9]] : [["#8da4ac", 1.2], ["#3c5866", 0.1]];
  for (const [color, margin] of strokes) {
    c.lineWidth = (single ? laneWidth : 3.5) + margin / scale;
    c.strokeStyle = color;
    c.stroke(close?.lanes || roadPath);
  }
  const showRange = showCoverage && coverage.length && (single || scale > .3);
  if (showRange) rse.draw(c, coverage, scale, close);
  el("rseKey").hidden = !showRange;
  el("lampKey").hidden = el("turnTools").hidden || (!single && scale < .75);
  el("coverageRange").textContent = rse.range(coverage, selectedJunction);
  el("fitCoverage").disabled = Boolean(selectedJunction?.priority);
  if (close) {
    c.lineCap = "butt";
    if (selectedJunction?.id === "67" && pairRecords.includes(data) && data.map.exit76?.length) {
      c.lineWidth = 3.35;
      c.strokeStyle = "#097e76";
      c.stroke(pathFor(data.map.exit76.map(lineBounds)));
    }
    c.strokeStyle = "#a7bcc5";
    c.lineWidth = Math.max(0.16, 0.9 / scale);
    c.setLineDash([3, 4]);
    c.stroke(close.dividers);
    c.setLineDash([]);
    c.strokeStyle = "#e1eff1";
    c.lineWidth = Math.max(0.42, 1.3 / scale);
    c.stroke(close.stops);
  }
  c.restore();
  if (pairRecords.includes(data) && ["67", "299", "302"].includes(selectedJunction?.id)) {
    const x = (selectedJunction.x - focus[0]) * scale, y = (focus[1] - selectedJunction.y) * scale;
    c.save();
    c.strokeStyle = "#ffcf89";
    c.setLineDash([6, 5]);
    c.lineWidth = 1.5;
    c.beginPath();
    c.arc(x, y, 30 * scale, 0, Math.PI * 2);
    c.stroke();
    c.restore();
  }
  markers = [];
  if (scale < 0.75) {
    for (const node of junctions) {
      const x = (node.x - focus[0]) * scale, y = (focus[1] - node.y) * scale;
      if (Math.abs(x) < width / 2 + 8 && Math.abs(y) < height / 2 + 8) markers.push({x, y, node});
    }
  }
  el("junctionKey").hidden = !markers.some(marker => !marker.node.priority);
  el("priorityKey").hidden = !markers.some(marker => marker.node.priority);
  od.position(width, height, scale, focus, markers);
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
  el("out").disabled = zoom === 1;
  el("fit").disabled = zoom === 1 && route?.view !== "free";
  cars.classList.toggle("overview", zoom === 1 && !route);
  el("in").disabled = zoom === maxZoom;
  if (repaint !== false) drawCars();
}

function drawJunction(c, line) {
  const [x, y] = data.center;
  const ends = [bounds.top - y, bounds.right - x, y - bounds.bottom, x - bounds.left];
  c.save();
  c.translate((x - focus[0]) * scale, (focus[1] - y) * scale);
  const lane = laneWidth * scale, edge = -stopLine * scale;
  const steps = showCoverage && coverage.length ?
    [100, 200, 300].map(ft => [ft, edge - ft * 0.3048 * scale]) : [];
  for (let arm = 0; arm < 4; arm++) {
    c.save();
    c.rotate(arm * Math.PI / 2);
    const far = -ends[arm] * scale;
    line(0, edge, 0, far, "#bfab7b", Math.max(1, 0.44 * scale));
    c.setLineDash([3 * scale, 4 * scale]);
    for (const x of [-2, -1, 1, 2]) line(x * lane, edge, x * lane, far, "#80939c");
    c.setLineDash([]);
    line(-3 * lane, edge, 0, edge, "#e4f1f3", Math.max(1.4, 0.6 * scale));
    for (const [ft, y] of steps) {
      if (ft !== 300) line(-3 * lane, y, 0, y, "#56d4c6", Math.max(1, scale * 0.45));
    }
    c.restore();
  }
  c.fillStyle = "#94e6d9";
  c.font = "11px ui-monospace, monospace";
  c.textAlign = width < 400 ? "left" : "right";
  if (zoom > 1.2) {
    const labelX = width < 400 ? 3 * lane + 8 : -3.5 * lane - 6;
    for (const [ft, y] of steps) c.fillText(ft === 300 ? "91.44 m" : ft + " ft", labelX, y + 4);
  }
  c.restore();
}

// SUMO positions refer to the front bumper. Use shortest-turn headings and
// never interpolate a discontinuous jump (for example, a SUMO teleport).
function position(car, fraction) {
  const [id, x, y, heading, speed] = car;
  const next = nextCars.get(id);
  if (!next || fraction === 0) return [x, y, heading * Math.PI / 180, speed];
  const dx = next[1] - x, dy = next[2] - y;
  const limit = 24 * (data.frames[frame + 1][0] - data.frames[frame][0]);
  if (dx * dx + dy * dy > limit * limit) return [x, y, heading * Math.PI / 180, speed];
  const turn = (next[3] - heading + 540) % 360 - 180;
  return [x + dx * fraction, y + dy * fraction, (heading + turn * fraction) * Math.PI / 180,
    speed + (next[4] - speed) * fraction];
}

function follow(id) {
  clearTracking();
  followed = id;
  zoom = Math.max(zoom, zoomFor(85));
  drawRoads();
}

// Follow the same continuous portion of a recorded trip in either direction.
// Never draw a straight line across a missing observation or a teleport.
function localRoute(car) {
  const point = (i, v) => [i, v[1], v[2], v[4], v[9]];
  const points = [point(frame, car)];
  for (const direction of [-1, 1]) {
    let last = car;
    for (let i = frame + direction; data.frames[i]; i += direction) {
      const next = data.frames[i][2].find(v => v[0] === car[0]);
      const gap = Math.abs(data.frames[i][0] - data.frames[i - direction][0]);
      if (!next || Math.hypot(next[1] - last[1], next[2] - last[2]) > 24 * gap) break;
      points.push(point(i, next));
      last = next;
    }
    if (direction < 0) points.reverse();
  }
  return points;
}

function startRoute(car) {
  const trip = {points: [], anchor: frame, loading: streamed(), view: route?.view ?? "follow"};
  route = trip;
  profile.select(data, streamed(), car, frame);
  const status = el("routeStatus");
  const current = () => route === trip;
  const accept = points => {
    if (!current()) return;
    trip.points = points;
    trip.bounds = points.length ? lineBounds(points.map(p => [p[1], p[2]])) : null;
    profile.samples(points);
  };
  el("fitRoute").disabled = true;
  status.hidden = !trip.loading;
  if (!trip.loading) {
    accept(localRoute(car));
    return;
  }
  status.textContent = t("경로 불러오는 중", "Loading path");
  window.AREBIC_STREAM.trajectory(data, car[0], frame, points => {
    if (!current()) return;
    accept(points);
    if (trip.view === "fit") drawRoads();
    else drawCars();
  }, current).then(() => {
    if (!current()) return;
    trip.loading = false;
    status.hidden = true;
    drawCars();
  }).catch(() => {
    if (!current()) return;
    trip.loading = false;
    status.textContent = t("경로 일부 누락", "Partial path");
  });
}

function drawRoute(c, car, x, y) {
  const coversFrame = route?.points.length && frame >= route.points[0][0] &&
    frame <= route.points[route.points.length - 1][0];
  if (car && (!route || (!coversFrame && route.anchor !== frame &&
      (!route.loading || Math.abs(frame - route.anchor) > data.block)))) startRoute(car);
  el("routeKey").hidden = false;
  profile.update(frame);
  const points = route.points;
  el("fitRoute").disabled = !points.length;
  if (!points.length) return;
  const at = frame - points[0][0];
  const i = Math.max(0, Math.min(points.length - 1, at));
  if (!car) {
    // Keep the full recorded segment available when time moves past it.
    // Its endpoint anchors the line only. Never draw a phantom vehicle.
    x = points[i][1];
    y = points[i][2];
    el("fitRoute").textContent = at < 0 ? t("첫 시점으로", "Go to start") : t("마지막 시점으로", "Go to end");
  } else {
    el("fitRoute").textContent = route.view === "follow" ? t("경로 전체 보기", "Fit path") : t("차량 따라가기", "Follow vehicle");
    if (i !== at) return;
  }
  c.save();
  c.lineJoin = c.lineCap = "round";
  const weight = Math.min(5, Math.max(2.6, .68 * scale));
  for (const past of [true, false]) {
    // Split at the interpolated bumper, including between two samples.
    c.beginPath();
    c.moveTo((x - focus[0]) * scale, (focus[1] - y) * scale);
    for (let j = past ? i : i + 1; j >= 0 && j < points.length; j += past ? -1 : 1) {
      c.lineTo((points[j][1] - focus[0]) * scale, (focus[1] - points[j][2]) * scale);
    }
    c.setLineDash(past ? [] : [10, 9]);
    c.lineWidth = weight + 2.8;
    c.strokeStyle = "#041622cc";
    c.stroke();
    c.lineWidth = weight;
    c.strokeStyle = past ? "#67ffcb" : "#ff98ce";
    c.stroke();
  }
  c.restore();
}

el("fitRoute").onclick = () => {
  if (!route?.bounds) return;
  const first = route.points[0][0], last = route.points[route.points.length - 1][0];
  if (frame < first || frame > last) {
    route.view = "follow";
    selectFrame(frame < first ? first : last);
    setPlaying(false);
  } else route.view = route.view === "follow" ? "fit" : "follow";
  if (route.view === "follow") zoom = zoomFor(85);
  drawRoads();
};

function drawCar(c, length, w, cv, grant, tracked, bodyColor) {
  const box = (x, y, width, height, radius) => {
    c.beginPath();
    if (c.roundRect) c.roundRect(x, y, width, height, radius);
    else c.rect(x, y, width, height);
  };
  if (tracked) {
    c.strokeStyle = "#94c6ff";
    c.lineWidth = 2;
    box(-w / 2 - 6, -6, w + 12, length + 12, 5);
    c.stroke();
  }
  if (grant && data.mode === "arebic") {
    c.strokeStyle = "#ffcf66";
    c.lineWidth = 1.8;
    box(-w / 2 - 2, -2, w + 4, length + 4, 3);
    c.stroke();
  }
  c.fillStyle = bodyColor || (cv ? "#60f0d5" : "#e9edef");
  box(-w / 2, 0, w, length, w * 0.26);
  c.fill();
  if (length < 9) return;
  c.fillStyle = "#153947";
  c.fillRect(-w * 0.4, length * 0.22, w * 0.8, length * 0.2);
  c.fillRect(-w * 0.4, length * 0.73, w * 0.8, length * 0.12);
  if (length < 18) return;
  for (const side of [-0.4, 0.17]) {
    c.fillStyle = "#fffde4";
    c.fillRect(side * w, length * 0.03, 0.23 * w, 0.06 * length);
    c.fillStyle = "#be473f";
    c.fillRect(side * w, length * 0.92, 0.23 * w, 0.05 * length);
  }
}

function lampText(car) {
  const mask = blinker(car, frame);
  if (!mask) return "";
  const signal = en ? ["", "Right signal", "Left signal", "Both signals"][mask] : lamps.label(mask) + " 지시등";
  return " · " + signal + (blinker.estimated(car, frame) ? t(" (추정)", " (inferred)") : "");
}

function showRequests(vehicles) {
  if (!hasRequestPlans(data)) return;
  const tracked = followed !== null && vehicles.find(v => v[0] === followed);
  const junction = networkOf(data) === "single" ? "J" :
    tracked?.[10]?.[0] ?? (selectedJunction?.priority ? null : selectedJunction?.id);
  const key = JSON.stringify([frame, junction, followed]);
  if (key === lastTable) return;
  lastTable = key;
  const vertical = el("requestScroll"), horizontal = el("requestWidth");
  // Remember the user's position even if a shorter list temporarily clamps
  // scrollTop. Reset only when a new recording or junction is selected.
  if (requestView?.junction !== junction || !requestView) {
    requestView = {junction, top: 0, left: 0};
  } else {
    if (vertical.scrollTop !== requestView.appliedTop) requestView.top = vertical.scrollTop;
    if (horizontal.scrollLeft !== requestView.appliedLeft) requestView.left = horizontal.scrollLeft;
  }
  rse.rows(vehicles, junction, followed, id => { setPlaying(false); follow(id); });
  vertical.scrollTop = requestView.top;
  horizontal.scrollLeft = requestView.left;
  requestView.appliedTop = vertical.scrollTop;
  requestView.appliedLeft = horizontal.scrollLeft;
}

function drawCars() {
  if (!data || !scale) return;
  const c = cars.getContext("2d");
  c.clearRect(-width / 2, -height / 2, width, height);
  const [time, , vehicles] = data.frames[frame];
  targets = [];
  if (buffering) el("routeKey").hidden = true;
  if (buffering || !vehicles) return;
  const fraction = Math.max(0, Math.min(1,
    (clock - time) / ((data.frames[frame + 1]?.[0] ?? time) - time || 1)));
  const length = Math.max(6, 4.76 * scale), w = Math.max(3.4, 1.5 * scale);
  if (followed !== null) {
    const car = vehicles.find(v => v[0] === followed);
    if (car) {
      const [x, y, angle, speed] = position(car, fraction);
      const centre = [x - Math.sin(angle) * 2.38, y - Math.cos(angle) * 2.38];
      if ((!route || route.view === "follow") && Math.hypot(centre[0] - focus[0], centre[1] - focus[1]) * scale > 0.3) {
        focus = centre;
        drawRoads(false);
      }
      drawRoute(c, car, x, y);
      el("tracking").hidden = false;
      const vehicle = (car[5] ? "CV " : t("일반 ", "Non-CV ")) + car[0];
      el("trackedId").textContent = route.view === "follow"
        ? t(vehicle + " 추적 중", "Following " + vehicle) : vehicle + t(" 선택", " selected");
      const plan = car[10];
      el("trackedSpeed").textContent = (speed * 3.6).toFixed(1) + " km/h" + lampText(car) +
        (plan ? " · " + plan[1] + " m · " + (plan[3] ? t("계획 ", "Rank ") + plan[3] + t("번", "") : t("보류", "Held")) : "") +
        (car[6] && data.mode === "arebic" ? t(" · 진입 허가", " · Granted") : "");
    } else if (route) {
      drawRoute(c, null);
      el("tracking").hidden = false;
      el("trackedId").textContent = followed + t(" 선택", " selected");
      el("trackedSpeed").textContent = t("현재 시각에 차량 기록 없음", "No vehicle sample at this time");
    } else clearTracking();
  }
  showRequests(vehicles);
  const overview = scale < 0.75 && networkOf(data) !== "single";
  const padding = 22 * (data.replay_step ?? data.step) + 8;
  const dx = width / (2 * scale) + padding, dy = height / (2 * scale) + padding;
  for (const car of vehicles) {
    if (Math.abs(car[1] - focus[0]) > dx || Math.abs(car[2] - focus[1]) > dy) continue;
    const [x, y, angle, speed] = position(car, fraction);
    const px = (x - focus[0]) * scale, py = (focus[1] - y) * scale;
    if (Math.abs(px) > width / 2 + length || Math.abs(py) > height / 2 + length) continue;
    const id = car[0], cv = car[5], grant = car[6];
    if (overview) {
      c.fillStyle = cv ? "#60f0d5" : "#e9edef";
      const size = scale < 0.08 ? 2.5 : 4;
      c.fillRect(px - size / 2, py - size / 2, size, size);
      if (grant && data.mode === "arebic") {
        c.strokeStyle = "#ffcf66";
        c.lineWidth = 1;
        c.strokeRect(px - size, py - size, 2 * size, 2 * size);
      }
      targets.push([px, py, id, speed, grant, cv, 0, size, size]);
      continue;
    }
    c.save();
    c.translate(px, py);
    c.rotate(angle);
    drawCar(c, length, w, cv, grant, id === followed);
    lamps.draw(c, length, w, blinker(car, frame), clock);
    c.restore();
    targets.push([px - Math.sin(angle) * length / 2, py + Math.cos(angle) * length / 2,
      id, speed, grant, cv, angle, w, length, car]);
  }
  c.font = "bold 11px ui-monospace, monospace";
  c.textAlign = "center";
  for (const {x, y, node} of markers) {
    const labels = scale >= 0.25;
    c.beginPath();
    if (node.priority) {
      const r = labels ? 17 : 6;
      c.moveTo(x, y - r);
      c.lineTo(x + r, y);
      c.lineTo(x, y + r);
      c.lineTo(x - r, y);
      c.closePath();
      c.fillStyle = "#34264bdf";
    } else {
      c.arc(x, y, labels ? 13 : 4.5, 0, Math.PI * 2);
      c.fillStyle = labels ? "#0a2d45df" : "#0a2d4550";
    }
    c.fill();
    c.strokeStyle = node.priority ? "#d6b2ff" : "#94c6ff";
    c.lineWidth = 1.5;
    c.stroke();
    if (labels) {
      c.fillStyle = "#e8f4ff";
      c.fillText(node.id, x, y + 4);
    }
  }
  if (overview && followed !== null) {
    const target = targets.find(v => v[2] === followed);
    if (target) {
      c.beginPath();
      c.arc(target[0], target[1], 7, 0, Math.PI * 2);
      c.strokeStyle = "#fff";
      c.lineWidth = 2;
      c.stroke();
    }
  }
  od.draw(c);
  drawConflicts(c);
  const hit = data.incidents?.[Number(el("incident").value)];
  if (streamed() && hit && clock >= hit.time - 3 && clock <= hit.time + 2) {
    c.save();
    const x = (hit.x - focus[0]) * scale, y = (focus[1] - hit.y) * scale;
    c.beginPath();
    c.arc(x, y, Math.max(17, 4 * scale), 0, 2 * Math.PI);
    c.strokeStyle = "#ff6159";
    c.lineWidth = 3;
    c.stroke();
    c.font = "bold 13px system-ui";
    c.textAlign = "center";
    const label = hit.first + " ↔ " + hit.second + " · " + hit.time + sec;
    const w = c.measureText(label).width + 18;
    c.fillStyle = "#481d22";
    c.fillRect(x - w / 2, y - 30 - Math.max(17, 4 * scale), w, 24);
    c.fillStyle = "white";
    c.fillText(label, x, y - 13 - Math.max(17, 4 * scale));
    c.restore();
  }
}

function drawConflicts(c) {
  c.save();
  // Long runs have thousands of events. Find just the recent 1.5 s window.
  let lo = 0, hi = conflicts.length;
  while (lo < hi) {
    const mid = Math.floor((lo + hi) / 2);
    if (conflicts[mid].time <= clock - 1.5) lo = mid + 1;
    else hi = mid;
  }
  if (!playing && frame === eventFrame) {
    lo = selectedEvent;
    hi = selectedEvent + 1;
  }
  for (let i = lo; i < hi; i++) {
    const event = conflicts[i];
    const age = clock - event.time;
    const selected = !playing && i === selectedEvent && frame === eventFrame;
    if (!selected && age < 0) break;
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
  const incident = el("incident");
  const hits = streamed() ? data.incidents || [] : [];
  el("incidentControls").hidden = !hits.length;
  incident.replaceChildren(new Option(t("SUMO 충돌 직전 보기 · ", "Replay before SUMO collisions · ") + hits.length + eventsUnit, "-1"));
  hits.forEach((hit, i) => incident.add(new Option(
    hit.time + sec + " · " + hit.lane + " · " + hit.first + " ↔ " + hit.second, i)));
  const id = value => typeof value === "string" || Number.isSafeInteger(value);
  conflicts = Array.isArray(data.conflicts) ? data.conflicts.filter(e =>
    e && [e.time, e.x, e.y, e.ttc, e.pet].every(Number.isFinite) &&
    Math.abs(e.x) < 1e10 && Math.abs(e.y) < 1e10 &&
    e.time >= 0 && e.time <= data.frames[data.frames.length - 1][0] &&
    e.ttc >= 0 && e.pet >= 0 && typeof e.type === "string" && id(e.first) && id(e.second)
  ).sort((a, b) => a.time - b.time) : [];
  const windows = el("eventWindow");
  windows.replaceChildren();
  windows.hidden = conflicts.length <= 300;
  if (!windows.hidden) {
    for (let i = 0; i < conflicts.length; i += 100) {
      const last = Math.min(i + 99, conflicts.length - 1);
      windows.add(new Option(conflicts[i].time + "–" + conflicts[last].time +
        sec + t(" · 상충 ", " · Conflicts ") + (i + 1) + "–" + (last + 1), i));
    }
  }
  conflictOptions(0);
  el("eventControls").hidden = !conflicts.length;
  if (conflicts.length) el("safety").hidden = false;
  chooseEvent(-1);
}

function conflictOptions(start) {
  const menu = el("conflict");
  menu.replaceChildren();
  menu.add(new Option(t("상충 위치 보기 · ", "Locate conflicts · ") + conflicts.length + eventsUnit, "-1"));
  const kinds = new Map([["rear end", t("추돌형 상충", "Rear-end")], ["lane change", t("차로 변경", "Lane change")],
    ["crossing", t("교차", "Crossing")]]);
  const end = el("eventWindow").hidden ? conflicts.length : Math.min(start + 100, conflicts.length);
  for (let i = start; i < end; i++) {
    const e = conflicts[i];
    const kind = kinds.get(e.type.toLowerCase()) || e.type;
    const label = e.time + sec + " · " + kind + " · TTC " + e.ttc + sec + " · PET " + e.pet + sec;
    menu.add(new Option(label, i));
  }
}

function chooseEvent(index, site = null) {
  if (!Number.isInteger(index) || index < -1 || index >= conflicts.length) return;
  el("incident").value = "-1";
  selectedEvent = index;
  eventFrame = -1;
  const event = conflicts[index];
  const windows = el("eventWindow");
  const page = Math.floor(index / 100) * 100;
  if (event && !windows.hidden && Number(windows.value) !== page) {
    windows.value = String(page);
    conflictOptions(page);
  }
  el("conflict").value = String(index);
  if (!site) el("siteEvent").value = "-1";
  el("previousEvent").disabled = index <= 0;
  el("nextEvent").disabled = index >= conflicts.length - 1;
  el("eventPair").textContent = event
    ? (index + 1) + " / " + conflicts.length + t(" · 차량 ", " · Vehicles ") + event.first + " ↔ " + event.second : "";
  if (!event) return;
  clearTracking();
  if (!site) clearJunction();
  const i = data.frames.findIndex(f => f[0] >= event.time);
  const earlier = i > 0 && event.time - data.frames[i - 1][0] < data.frames[i][0] - event.time;
  eventFrame = earlier ? i - 1 : i;
  selectFrame(eventFrame);
  // Keep the event and intersection visible together when using the site list.
  focus = site ? [(site.x + event.x) / 2, (site.y + event.y) / 2] : [event.x, event.y];
  zoom = zoomFor(site ? Math.max(110, 30 + Math.hypot(event.x - site.x, event.y - site.y)) : 110);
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
  speeds = streamed() ? data.frames.map(row => row[3]) : data.frames.map(([, , vehicles]) => vehicles.length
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

// The graph uses one scale for the two rolling counts, and a separate
// cumulative column. Neither depends on the viewport or on playback speed.
function plotTraffic() {
  const id = networkOf(data) === "single" ? "J" : selectedJunction?.id;
  const name = id === "J" ? t("단일 교차로", "Single junction") : id === "299" && pairRecords.includes(data)
    ? t("299·300번", "299/300") : id != null ? junctionName(id) : t("교차로 미선택", "No junction");
  el("flowName").textContent = name;
  el("siteFlow").classList.toggle("empty", id == null);
  junctionCounts = traffic.junction(id);
  const high = counts => counts?.recent.reduce((a, b) => Math.max(a, b), 1) ?? 1;
  const peak = Math.max(high(traffic.network), high(junctionCounts));
  for (const [key, counts] of [["flowTrace", traffic.network], ["junctionTrace", junctionCounts]]) {
    const path = counts?.recent.map((value, i) => (i ? "L" : "M") +
      graphX(data.frames[i][0]).toFixed(2) + " " + (46 - 43 * value / peak).toFixed(2)).join("");
    el(key).setAttribute("d", path || "");
  }
  el("flowPlot").setAttribute("aria-label", t("최근 60초 진입 대수 추이 · 네트워크 전체", "Entries in the last 60 s · Network") +
    (junctionCounts ? t("와 ", " and ") + name : "") + t(" · 세로축 0~", " · Vertical axis 0–") + peak + t("대", " vehicles"));
  el("flowPlot").style.visibility = traffic.network || junctionCounts ? "visible" : "hidden";
  el("flowName").title = id == null ? t("지도나 교차로 확대 메뉴에서 교차로 선택", "Select a junction on the map or in the menu") : name;
  const length = traffic.laneKm;
  el("density").closest("dl").title = length
    ? t("운행 중인 차량 수 ÷ 내부 연결로를 제외한 전체 차로 길이 ", "Active vehicles ÷ total lane length excluding internal links · ") +
      length.toFixed(2) + " km"
    : t("전체 차로 길이 기록 없음", "Total lane length unavailable");
  if (data.frames[frame]) updateTraffic();
}

function updateTraffic() {
  const [time, , vehicles, , active] = data.frames[frame];
  el("period").textContent = time < 60 ? t("첫 ", "First ") + time + sec : t("최근 60초", "Last 60 s");
  const format = n => n == null ? "–" : n.toLocaleString(locale);
  el("flow").textContent = format(traffic.network?.recent[frame]);
  el("flowTotal").textContent = format(traffic.network?.total[frame]);
  el("junctionFlow").textContent = format(junctionCounts?.recent[frame]);
  el("junctionTotal").textContent = format(junctionCounts?.total[frame]);
  el("density").textContent = traffic.laneKm
    ? ((streamed() ? active : vehicles.length) / traffic.laneKm).toFixed(2) : "–";
  const x = graphX(time);
  el("laterFlow").setAttribute("x", x);
  el("laterFlow").setAttribute("width", 300 - x);
  for (const attr of ["x1", "x2"]) el("flowCursor").setAttribute(attr, x);
}

// An imported JSON file may never opt into fetching remote assets.
function streamed() {
  return demos === bundled && data.stream === true;
}

function presentFrame() {
  const vehicles = data.frames[frame][2], next = data.frames[frame + 1]?.[2];
  nextCars = new Map();
  if (next) for (const v of next) nextCars.set(v[0], v);
  el("grants").textContent = data.mode === "fixed" ? "–" : vehicles.filter(v => v[6]).length;
  el("busy").disabled = vehicles.length === 0;
  el("buffer").hidden = true;
  buffering = false;
}

function selectFrame(i, scrubbing = false) {
  if (scrubTimer) clearTimeout(scrubTimer);
  const generation = ++readGeneration;
  frame = i;
  updateQueue();
  updateTraffic();
  od.update(i);
  if (streamed()) window.AREBIC_STREAM?.hydrate?.(data, i);
  const row = data.frames[i];
  const [time, count, vehicles] = row;
  el("vehicle").hidden = true;
  timeline.value = i;
  timeline.setAttribute("aria-valuetext", time + sec);
  el("time").textContent = time;
  el("active").textContent = streamed() ? row[4] : vehicles.length;
  el("arrivals").textContent = count;
  el("speed").textContent = speeds[i]?.toFixed(1) ?? "–";
  const x = graphX(time);
  el("progress").setAttribute("width", x);
  for (const attr of ["x1", "x2"]) el("cursor").setAttribute(attr, x);
  if (!streamed() || (vehicles && (i + 1 === data.frames.length || data.frames[i + 1][2]))) {
    presentFrame();
    return;
  }
  el("busy").disabled = true;
  el("grants").textContent = "–";
  el("buffer").hidden = false;
  el("retry").hidden = true;
  el("bufferText").textContent = t(time + "초 주행 기록을 불러오는 중…", "Loading replay at " + time + " s…");
  el("tracking").hidden = true;
  buffering = true;
  // Rapid scrubbing and policy changes may complete out of order.
  const record = data;
  // Keep the displayed time responsive while a slider drag crosses many
  // chunks. Request just the final one after a brief pause in the gesture.
  const loadFrame = () => Promise.resolve().then(() => {
    if (generation === readGeneration) return window.AREBIC_STREAM.ensure(record, i);
  }).then(() => {
    if (generation !== readGeneration) return;
    if (!Array.isArray(record.frames[i][2]) ||
        (i + 1 < record.frames.length && !Array.isArray(record.frames[i + 1][2]))) {
      throw new Error("Incomplete trajectory chunk");
    }
    presentFrame();
    openInitialView();
    setPlaying(playing && i < record.frames.length - 1);
  }).catch(() => {
    if (generation !== readGeneration) return;
    setPlaying(false);
    el("bufferText").textContent = t("이 구간의 기록을 불러올 수 없음", "This replay segment could not be loaded");
    el("retry").hidden = false;
  });
  if (scrubbing) scrubTimer = setTimeout(loadFrame, 85);
  else loadFrame();
}

function tick(now) {
  clock += (now - previousTick) / 1000 * Number(el("rate").value);
  previousTick = now;
  let i = frame;
  while (i + 1 < data.frames.length && data.frames[i + 1][0] <= clock) i++;
  if (i !== frame) selectFrame(i);
  if (buffering) {
    drawCars();
    return;
  }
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
  el("toggle").setAttribute("aria-label", playing ? t("일시 정지", "Pause") : t("재생", "Play"));
  el("icon").setAttribute("d", playing ? "M4 3h4v14H4ZM12 3h4v14h-4Z" : "M5 3v14l12-7Z");
  el("status").textContent = playing ? t("재생 중", "Playing") : t("일시 정지", "Paused");
  el("status").classList.toggle("playing", playing);
  if (playing && !buffering) {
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
  const change = (value, unit) => {
    if (!value) return t("변화 없음", "unchanged");
    const magnitude = Math.abs(value).toLocaleString(locale) + unit;
    return en ? (value < 0 ? "down " : "up ") + magnitude : magnitude + (value < 0 ? " 감소" : " 증가");
  };
  const comparison = t(`기준 #1 대비 #${best.candidate}`, `Plan #${best.candidate} vs #1`);
  bullets(el("tradeoff"), [
    comparison + t(" · 총 소요 시간 ", " · Total time ") + change(time, t("대·초", " veh·s")),
    t("SSAM 상충 ", "SSAM conflicts ") + change(count, eventsUnit)
  ]);
  el("timeWinner").textContent = t("시간 최소 #", "Shortest time #") + best.candidate;
  el("paretoList").textContent = t("파레토 ", "Pareto ") + study.pareto_candidates.map(id => "#" + id).join(" · ");
  for (const row of study.rows) {
    const tr = document.createElement("tr");
    if (row === best) tr.className = "winner";
    else if (row === base) tr.className = "base";
    else if (study.pareto_candidates.includes(row.candidate)) tr.className = "pareto";
    const id = document.createElement("th");
    id.scope = "row";
    id.textContent = "#" + row.candidate + (row.feasible ? "" : t(" 제외", " excluded"));
    tr.append(id);
    const seconds = row.system_time_s.toLocaleString(locale, {minimumFractionDigits: 3});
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
    const number = n => Number.isFinite(n) ? n.toLocaleString(locale) : "–";
    el("edges").textContent = number(region.edges);
    el("signalsCount").textContent = number(region.signals);
    el("volume").textContent = Number.isFinite(region.hourly_volume) ? number(region.hourly_volume) + vehiclesUnit : "–";
    const ratio = summary.scale ?? data.scale;
    el("demandScale").textContent = Number.isFinite(ratio) ? Number((100 * ratio).toFixed(2)) + "%" : "–";
    bullets(el("regionalControl"), regionalControlNotes());
    const commands = el("adviceTotals");
    commands.hidden = data.mode !== "arebic";
    if (!commands.hidden) {
      const totals = [
        t("누적 진입 허가 ", "Entry grants ") + number(summary.grants) + eventsUnit,
        t("CV 속도 명령 ", "CV speed commands ") + number(summary.speed_commands) + eventsUnit
      ];
      if ((policyOf(data) === "improved" || isHybrid(data)) && Number.isInteger(summary.queue_messages)) {
        totals.push(t("인접 교차로 대기열 반영 ", "Adjacent queue updates ") + number(summary.queue_messages) + t("회", ""));
      }
      bullets(commands, totals);
    }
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
      times[i].textContent = green + sec;
      for (const duration of [green, 3, 2]) {
        const segment = document.createElement("span");
        segment.style.flexGrow = duration;
        bar.append(segment);
      }
    });
    el("cycle").textContent = t("주기 ", "Cycle ") + greens.reduce((total, g) => total + g + 5, 0) + sec;
  }
  el("geometryWarning").hidden = !summary.ssm_geometry_warning;
  el("ssamOnly").hidden = !Number.isInteger(summary.ssam_conflicts) || Number.isInteger(summary.ssm_conflicts);
  el("safety").hidden = el("geometryWarning").hidden;
  for (const key of ["ssm", "ssam"]) {
    const row = el(key);
    const count = summary[key + "_conflicts"];
    row.hidden = !Number.isInteger(count) || count < 0;
    if (row.hidden) continue;
    el("safety").hidden = false;
    row.cells[1].textContent = count + eventsUnit;
    ["ttc", "pet"].forEach((metric, index) => {
      const value = summary[key + "_min_" + metric + "_s"];
      row.cells[index + 2].textContent = Number.isFinite(value) ? value + sec : "–";
    });
  }
}

let filename;
function choices(network) {
  return [...demos].filter(([, record]) => networkOf(record) === network);
}

function modeTitle(record) {
  if (isHybrid(record)) return t("AReBIC · 결합형", "AReBIC · Hybrid");
  if (record.orchestrate) return t("AReBIC · 요청 순서", "AReBIC · Request order");
  if (policyOf(record) === "optimized") return t("최적화 신호", "Optimized signals");
  if (policyOf(record) === "improved") return t("개선 AReBIC", "Cooperative AReBIC");
  if (demos === bundled && record.study === "pair" && record.mode === "arebic") {
    return t("기존 AReBIC", "Baseline AReBIC");
  }
  return record.mode === "arebic" ? "AReBIC" : t("고정 신호", "Fixed signals");
}

function regionalControlNotes() {
  const zone = t("파란색은 통신 구간, 하늘색 선은 통신 시작점", "Blue shows communication coverage. The light blue line marks its start.");
  const grant = t("노란 테두리는 실제 진입 허가", "A yellow outline marks an entry grant.");
  if (isHybrid(data)) return [
    t("정지선에서 최대 91.44 m 상류부터 차량별 요청과 가감속 관측",
      "Hybrid tracks requests and acceleration up to 91.44 m upstream of the stop line."),
    t("상충 구간 점유 시간과 인접 교차로 대기열에 따라 통과 순서 조정",
      "Conflict zone occupancy and queues at adjacent junctions affect the crossing order."),
    zone, grant
  ];
  if (data.orchestrate) return [
    t("통신 구간에서 차량별 경로·속도·가감속에 따라 매 스텝 진입 순서 재계획",
      "Request order updates the entry plan at each step using each vehicle’s path, speed and acceleration."),
    t("짧은 도로에서는 일대일로 연결된 상류 차로까지 관측",
      "On short roads, observation extends upstream along one-to-one lane connections."),
    zone
  ];
  if (policyOf(data) === "improved") return [
    t("상충 구간 점유 시간 예약", "Cooperative AReBIC reserves time in each conflict zone."),
    t("인접 교차로 대기열에 따라 진입 순서와 CV 접근 속도 조정",
      "Queues at adjacent junctions affect entry order and CV approach speeds."),
    t("67번은 v76 차로별 여유와 이미 허가한 차량을 고려해 다음 진입 조절",
      "Junction 67 checks available space in each v76 lane and outstanding grants before admitting vehicles."),
    t("하류 102번은 v77 대기열 우선 처리", "Junction 102 downstream prioritizes the queue on v77."),
    grant
  ];
  if (data.mode === "arebic") return [
    t("신호 교차로마다 차량별 경로의 상충을 확인한 뒤 진입 허가",
      "AReBIC checks paths for conflicts before granting entry at each signalized junction."),
    t("CV에 목표 속도 전송", "Connected vehicles receive speed targets."),
    grant
  ];
  if (policyOf(data) === "optimized") {
    const plan = data.summary.regional_plan;
    const timing = /^(demand|uniform)-(\d+)$/.exec(plan);
    const notes = [
      t("같은 수요로 비교한 신호안에서 충돌·강제 이동을 고려해 총 지체가 적은 안 선택",
        "Signal plans use the same demand. Selection favors low total delay and accounts for collisions and teleports.")
    ];
    if (timing) {
      const green = timing[2];
      notes.push(timing[1] === "uniform"
        ? t(`모든 진입 차로에 녹색 ${green}초 배정`, `Each approach lane gets ${green} s of green.`)
        : t(`차로별 녹색 평균 ${green}초 · 최소 5초 보장 후 잔여 시간은 수요에 따라 배분`,
            `Average green is ${green} s per lane. Each lane gets at least 5 s, with the rest allocated by demand.`));
    } else if (plan === "fixed") {
      notes.push(t("기준안 선택 · 차로별 녹색 12초", "The selected reference plan provides 12 s of green per lane."));
    }
    notes.push(t("녹색 뒤 황색 3초, 전적색 3초", "Each green ends with 3 s of yellow and 3 s of all-red."));
    return notes;
  }
  return [
    t("신호 교차로에서 진입 차로별로 녹색 12초, 황색 3초, 전적색 3초 순차 배정",
      "At signalized junctions, each approach lane gets 12 s of green, 3 s of yellow and 3 s of all-red in turn.")
  ];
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
  if (!Array.isArray(records) || records.length !== 3 || !records.every(record => valid(record)) ||
      !sameTrial(records) || !["va", "district"].includes(records[0].network) ||
      !originalButtons.every(button => records.some(r => r.policy === button.dataset.policy))) return false;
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
  pairRecords = [];
  el("pairReview").hidden = true;
  for (const button of policyButtons) button.onclick = null;
  if (local || network === "single") return;
  const paired = demos === bundled && data.study === "pair";
  const samples = choices(network).filter(([name, record]) =>
    name !== "local" && (demos !== bundled || record.study === data.study));
  const buttons = paired ? policyButtons.filter(b => ["arebic", "improved"].includes(b.dataset.policy))
    : originalButtons;
  for (const button of policyButtons) button.hidden = !buttons.includes(button);
  const group = buttons.map(button =>
    samples.find(([, record]) => policyOf(record) === button.dataset.policy));
  if (group.some(entry => !entry)) return;
  const records = group.map(([, record]) => record);
  const base = records[0], source = base.summary;
  const matched = sameTrial(records);
  panel.hidden = false;
  el("policyTitle").textContent = paired ? t("상충 구역 복원 후 AReBIC 비교", "AReBIC after conflict zone restoration")
    : demos === bundled ? archiveLabel(data) + t(" · 세 방식 비교", " · Three policies")
    : t("동일 수요에서 제어 방식 비교", "Policy comparison under the same demand");
  el("referencePolicy").textContent = modeTitle(base);
  el("mismatch").hidden = matched;
  el("policyResults").hidden = !matched;
  const canPool = demos === bundled && matched && records.every(r =>
    Number.isInteger(r.pooled?.requested) && r.pooled.requested === base.pooled.requested);
  if (!canPool) pooled = false;
  el("samples").hidden = !canPool;
  el("poolNote").hidden = !pooled;
  el("oneSeed").setAttribute("aria-pressed", !pooled);
  el("allSeeds").setAttribute("aria-pressed", pooled);
  const requested = pooled ? base.pooled.requested : source.requested;
  el("matchedDemand").textContent = matched
    ? (pooled ? t("시드별 동일 수요 · 방식별 출발 요청 ", "Matched demand per seed · Requests per policy ")
      : t("수요 파일 일치 · 출발 요청 ", "Matching demand files · Departure requests ")) +
      requested.toLocaleString(locale) + t("대 · ", " · ") + base.duration + sec +
      (pooled ? t(" × 3회", " × 3 runs") : " · " + seedLabel(base.seed)) + " · CV " + Number((base.penetration * 100).toFixed(2)) + "%"
    : "";
  buttons.forEach((button, index) => {
    const [key, record] = group[index];
    button.textContent = modeTitle(record);
    button.setAttribute("aria-pressed", record === data);
    button.onclick = () => { if (record !== data) load(key); };
  });
  if (!matched) return;
  const rows = records.map(record => pooled ? record.pooled : record.summary);
  if (paired) showPair(network, records, requested);
  const perRequest = row => row.requested > 0 && Number.isFinite(row.total_delay_s)
    ? row.total_delay_s / row.requested : null;
  const reported = ([, , key]) => typeof key === "function" || rows.some(row => Object.hasOwn(row, key));
  metricTable("efficiency", records, rows, [
    [t("총 지체", "Total delay"), t("대·초", "veh·s"), "total_delay_s", 1, true],
    [t("요청당 지체", "Delay per request"), t("초", "s"), perRequest, 2],
    [t("총 소요 시간", "Total system time"), t("대·초", "veh·s"), "system_time_s", 1],
    [t("총주행 거리", "Total distance"), t("대·km", "veh·km"), "vehicle_km", 2],
    [t("출발", "Departed"), t("대", "veh"), "departed"],
    [t("도착", "Arrived"), t("대", "veh"), "arrived"],
    [t("종료 시 운행 중", "Active at end"), t("대", "veh"), "in_network"],
    [t("미출발", "Not departed"), t("대", "veh"), "not_departed"]
  ].filter(reported));
  metricTable("risk", records, rows, [
    [t("SSAM 상충", "SSAM conflicts"), t("건/1,000대·km", "per 1,000 veh·km"), "ssam_per_1000_vehicle_km", 2, true],
    [t("SSAM 상충", "SSAM conflicts"), t("건", "count"), "ssam_conflicts"],
    [t("SSAM 최소 TTC", "Minimum SSAM TTC"), t("초", "s"), "ssam_min_ttc_s", 2],
    [t("SSAM 최소 PET", "Minimum SSAM PET"), t("초", "s"), "ssam_min_pet_s", 2],
    [t("SUMO SSM 상충", "SUMO SSM conflicts"), t("건/1,000대·km", "per 1,000 veh·km"), "ssm_per_1000_vehicle_km", 2],
    [t("SUMO SSM 상충", "SUMO SSM conflicts"), t("건", "count"), "ssm_conflicts"],
    [t("충돌", "Collisions"), t("건", "count"), "collisions"],
    [t("강제 이동", "Teleports"), t("건", "count"), "teleports"]
  ].filter(reported));
  el("policyWarning").hidden = !rows.some(row => row.ssm_geometry_warning);
  el("policyIncidents").hidden = !rows.some(row => row.collisions || row.teleports);
}

function showExits(network, seed, references, controllers) {
  const box = el("exitStudy");
  box.hidden = true;
  const entries = window.AREBIC_EXITS?.rows;
  if (!Array.isArray(entries)) return;
  const rows = ["baseline", "previous", "improved"].map(variant => entries.find(r =>
    r.network === network && r.seed === seed && r.variant === variant));
  // The previous controller is rerun on this road layout, never borrowed
  // from the old study. Only the two endpoint policies have playback data.
  if (!rows.every(r => r && r.network_sha256 === references[0].network_sha256 &&
      r.demand_sha256 === references[0].demand_sha256 && r.requested === references[0].requested) ||
      ![rows[0], rows[2]].every((r, i) => ["arrived", "ssam_conflicts", "j67_rear_end_30m",
        "j67_entries", "j299_crossing", "total_delay_s", "collisions"].every(k => r[k] === references[i][k]))) return;
  el("exitTitle").textContent = t("v76 대기행렬과 302번 안전성 · ", "Queues on v76 and safety at junction 302 · ") + seedLabel(seed);
  const playback = [controllers[0], null, controllers[1]];
  const labels = [t("기존형", "Baseline"), t("직전 개선형", "Previous cooperative"), t("이번 개선형", "Cooperative")];
  metricTable("exitQueue", playback, rows, [
    [t("저속 대기행렬 2대 이상", "Slow queue of 2+ vehicles"), t("초", "s"), "v76_queue_s", 1, true],
    [t("누적 저속 주행시간", "Total time at low speed"), t("대·초", "veh·s"), "v76_slow_vehicle_s", 1],
    [t("한 차로 이상 막힘", "At least one lane blocked"), t("초", "s"), "v76_blocked_s", 1],
    [t("두 차로 모두 막힘", "Both lanes blocked"), t("초", "s"), "v76_both_blocked_s", 1],
    [t("67번 내부까지 정지", "Spillback into junction 67"), t("초", "s"), "v76_spillback_s", 1],
    [t("두 차로 최대 동시 정지", "Most vehicles stopped across both lanes"), t("대", "veh"), "v76_max_stopped_vehicles"],
    [t("차로별 최장 저속 대기행렬", "Longest slow queue per lane"), "m", "v76_max_queue_m", 2],
    [t("차로별 최대 저속 대기", "Largest slow queue per lane"), t("대", "veh"), "v76_max_queue_vehicles"],
    [t("정지한 통행", "Passages with a stop"), t("회", "count"), "v76_stopped_visits"],
    [t("진입 대비 정지율", "Stop rate per entry"), "%", "v76_stop_pct", 2],
    [t("누적 정지시간", "Total stopped time"), t("대·초", "veh·s"), "v76_stopped_s", 1],
    [t("통과 차량 평균 소요시간", "Mean time for completed passages"), t("초", "s"), "v76_mean_passage_s", 2],
    [t("누적 통과시간", "Total passage time"), t("대·초", "veh·s"), "v76_passage_s", 1],
    [t("진입", "Entries"), t("회", "count"), "v76_entries"],
    [t("통과", "Completed passages"), t("회", "count"), "v76_passed"],
    [t("종료 시 남은 차량", "Vehicles remaining at end"), t("대", "veh"), "v76_pending"],
    [t("관측 중단", "Interrupted observations"), t("회", "count"), "v76_interrupted"]
  ], labels);
  metricTable("exitSafety", playback, rows, [
    [t("67번 반경 30 m 추돌형", "Rear-end conflicts within 30 m of 67"), t("건", "count"), "j67_rear_end_30m"],
    [t("반경 30 m 중 v76 관련", "Within 30 m involving v76"), t("건", "count"), "v76_rear_end_30m"],
    [t("반경 30 m 중 두 차량 모두 v76", "Within 30 m, both on v76"), t("건", "count"), "v76_both_rear_end_30m"],
    [t("v76 관련 전체 추돌형", "All rear-end conflicts involving v76"), t("건", "count"), "v76_rear_end"],
    [t("두 차량 모두 v76", "Both vehicles on v76"), t("건", "count"), "v76_both_rear_end"],
    [t("v76 관련 추돌형 상충률", "Rear-end conflict rate involving v76"), t("건/1,000회 진입", "per 1,000 entries"), "v76_rear_per_1000_visits", 2],
    [t("302번 반경 30 m 교차형", "Crossing conflicts within 30 m of 302"), t("건", "count"), "j302_crossing"],
    [t("302번 반경 30 m SUMO 충돌", "SUMO collisions within 30 m of 302"), t("건", "count"), "j302_collisions"],
    [t("302번 349→348 통과", "302 · Through 349→348"), t("회", "count"), "j302_major_passed", 0, true],
    [t("302번 344→347 통과", "302 · Through 344→347"), t("회", "count"), "j302_minor_passed", 0, true],
    [t("302번 349→348 내부 정지", "302 · Stopped inside, 349→348"), t("대·초", "veh·s"), "j302_major_stopped_s", 1],
    [t("302번 344→347 내부 정지", "302 · Stopped inside, 344→347"), t("대·초", "veh·s"), "j302_minor_stopped_s", 1],
    [t("67번 진입", "Entries at 67"), t("회", "count"), "j67_entries"],
    [t("67번 진입 전 정지율", "Stop rate before entry at 67"), "%", "j67_stop_pct", 2],
    [t("도로망 요청당 지체", "Network delay per request"), t("초", "s"), "delay_per_request_s", 2],
    [t("도로망 도착", "Network arrivals"), t("대", "veh"), "arrived"],
    [t("도로망 SSAM 상충", "Network SSAM conflicts"), t("건/1,000대·km", "per 1,000 veh·km"), "ssam_per_1000_vehicle_km", 2],
    [t("도로망 충돌", "Network collisions"), t("건", "count"), "collisions"]
  ], labels);
  box.hidden = false;
}

function showPair(network, records, requested) {
  const paired = window.AREBIC_PAIRED;
  if (!Array.isArray(paired?.rows) || paired.junction !== "67" || paired.radius_m !== 100) return;
  const controllers = records.filter(record => record.mode === "arebic");
  const seed = pooled ? "pooled" : data.seed;
  const rows = controllers.map(record => paired.rows.find(row =>
    row.network === network && row.seed === seed && row.policy === policyOf(record)));
  if (controllers.length !== 2 || rows.some((row, i) => {
    const reference = pooled ? controllers[i].pooled : controllers[i].summary;
    return !row || row.network_sha256 !== controllers[i].pooled?.network_sha256 ||
      row.requested !== requested || row.arrived !== reference.arrived ||
      row.ssam_conflicts !== reference.ssam_conflicts || row.collisions !== reference.collisions ||
      (!pooled && (row.demand_sha256 !== reference.demand_sha256 ||
        row.j67_entries !== controllers[i].stops?.["67"]?.entries));
  })) return;
  pairRecords = controllers;
  showExits(network, seed, rows, controllers);
  el("pairReview").hidden = false;
  el("pairTitle").textContent = t("기존 AReBIC과 개선 AReBIC 비교 · ", "Baseline vs Cooperative AReBIC · ") + seedLabel(seed);
  el("pairScope").textContent = network === "va" ? t("VA 전체망", "Full VA network") : t("VA 부분망", "VA subnetwork");
  const {lane_holds_67: holds, headway_alerts_67: alerts} = rows[1];
  const note = el("laneNote");
  note.hidden = !Number.isInteger(holds);
  if (!note.hidden) {
    const advised = Number.isInteger(alerts);
    const guidance = advised ? t("차로 유지와 차간거리", "lane and headway") : t("차로 유지", "lane");
    const notes = [
      t(`67번에서 일반 차량과 CV 모두 ${guidance} 안내에 응한다고 가정`,
        `At junction 67, all vehicles are assumed to follow ${guidance} guidance.`),
      t("목표 속도는 CV에만 전송", "Only connected vehicles receive speed targets."),
      t("개선형 차로 유지 구간 진입 ", "Cooperative AReBIC · Entries into the lane holding zone ") +
        holds.toLocaleString(locale) + t("회", "")
    ];
    if (advised) notes.push(t("차간거리 안내 반응 ", "Responses to headway guidance ") + alerts.toLocaleString(locale) + t("회", ""));
    bullets(note, notes);
  }
  metricTable("pairedSite", controllers, rows, [
    [t("반경 30 m 추돌형", "Rear-end conflicts within 30 m"), t("건", "count"), "j67_rear_end_30m", 0, true],
    [t("30 m 추돌형 상충률", "Rear-end conflict rate within 30 m"), t("건/1,000회 진입", "per 1,000 entries"), "j67_rear_end_30m_per_1000_entries", 2, true],
    [t("30 m 내 급감속 동반", "With hard braking within 30 m"), t("건", "count"), "j67_rear_end_30m_hard_braking"],
    [t("30 m 내 TTC 0.5초 미만", "TTC below 0.5 s within 30 m"), t("건", "count"), "j67_rear_end_30m_short_ttc"],
    [t("30 m 내 SUMO 충돌", "SUMO collisions within 30 m"), t("건", "count"), "j67_collisions_30m"],
    [t("반경 50 m 추돌형", "Rear-end conflicts within 50 m"), t("건", "count"), "j67_rear_end_50m"],
    [t("반경 100 m 추돌형", "Rear-end conflicts within 100 m"), t("건", "count"), "j67_rear_end"],
    [t("100 m 추돌형 상충률", "Rear-end conflict rate within 100 m"), t("건/1,000회 진입", "per 1,000 entries"), "j67_rear_end_per_1000_entries", 2],
    [t("100 m 내 급감속 동반", "With hard braking within 100 m"), t("건", "count"), "j67_rear_end_hard_braking"],
    [t("100 m 내 TTC 0.5초 미만", "TTC below 0.5 s within 100 m"), t("건", "count"), "j67_rear_end_short_ttc"],
    [t("진입 전 정지율", "Stop rate before entry"), "%", "j67_stop_pct", 2, true],
    [t("진입", "Entries"), t("건", "count"), "j67_entries"],
    [t("정지 후 진입", "Entries after stopping"), t("건", "count"), "j67_stopped"],
    [t("종료 시 미진입", "Awaiting entry at end"), t("건", "count"), "j67_pending"]
  ]);
  metricTable("pairedNetwork", controllers, rows, [
    [t("299·300번 반경 30 m 교차형", "Crossing conflicts within 30 m of 299/300"), t("건", "count"), "j299_crossing", 0, true],
    [t("299·300번 반경 30 m SUMO 충돌", "SUMO collisions within 30 m of 299/300"), t("건", "count"), "j299_collisions"],
    [t("진입 전 정지율", "Stop rate before entry"), "%", "stop_pct", 2, true],
    [t("추돌형 상충", "Rear-end conflicts"), t("건/1,000대·km", "per 1,000 veh·km"), "rear_end_per_1000_vehicle_km", 2, true],
    [t("추돌형 상충", "Rear-end conflicts"), t("건", "count"), "rear_end"],
    [t("교차형 상충", "Crossing conflicts"), t("건/1,000대·km", "per 1,000 veh·km"), "crossing_per_1000_vehicle_km", 2],
    [t("교차형 상충", "Crossing conflicts"), t("건", "count"), "crossing"],
    [t("차로 변경형 상충", "Lane-change conflicts"), t("건/1,000대·km", "per 1,000 veh·km"), "lane_change_per_1000_vehicle_km", 2],
    [t("차로 변경형 상충", "Lane-change conflicts"), t("건", "count"), "lane_change"],
    [t("요청당 지체", "Delay per request"), t("초", "s"), "delay_per_request_s", 2],
    [t("도착", "Arrived"), t("대", "veh"), "arrived"],
    [t("충돌", "Collisions"), t("건", "count"), "collisions"]
  ]);
}

function metricTable(id, records, rows, metrics, labels = records.map(modeTitle)) {
  const table = el(id);
  const heading = document.createElement("tr");
  for (const [column, label] of [t("지표", "Metric"), ...labels].entries()) {
    const cell = document.createElement("th");
    cell.scope = "col";
    cell.textContent = label;
    if (column && records[column - 1] === data) cell.className = "chosen";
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
    const values = rows.map(summary => typeof key === "function" ? key(summary) : summary[key]);
    const peak = Math.max(0, ...values.filter(Number.isFinite));
    values.forEach((value, i) => {
      const cell = document.createElement("td");
      if (records[i] === data) cell.className = "chosen";
      const warn = typeof key === "string" && key.startsWith("ssm_") && rows[i].ssm_geometry_warning;
      cell.textContent = Number.isFinite(value)
        ? value.toLocaleString(locale, {maximumFractionDigits: digits}) + (warn ? "*" : "") : "–";
      if (primary) {
        const delta = document.createElement("small");
        delta.textContent = i === 0 ? t("기준", "Reference") : "–";
        const points = unit === "%";
        if (i && Number.isFinite(value) && Number.isFinite(values[0]) && (points || values[0] > 0)) {
          const change = points ? value - values[0] : (value / values[0] - 1) * 100;
          delta.textContent = change.toLocaleString(locale,
            {signDisplay: "exceptZero", maximumFractionDigits: 1}) + (points ? t("%p", " pp") : "%");
        }
        cell.append(delta);
        if (peak && Number.isFinite(value)) cell.style.setProperty("--bar", (100 * value / peak) + "%");
      }
      if (["collisions", "teleports", "j67_collisions_30m", "j299_collisions", "j302_collisions"].includes(key) && value > 0) {
        cell.classList.add("incident");
      }
      row.append(cell);
    });
    body.append(row);
  }
}

function archiveLabel(record) {
  return record.map?.priority?.some(n => n.id === "299") ? t("신호 실험", "Signal study") : t("복원 전", "Before restoration");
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
    const title = name === "optimized" ? t("최적화 신호", "Optimized signals") : modeTitle(record);
    const archive = demos === bundled && record.study === "archive" ? archiveLabel(record) + " · " : "";
    select.add(new Option(name === "local" ? filename : archive + title + " · CV " + cv + "%", name));
  }
  select.value = key;
  const local = key === "local";
  const prefix = local ? modeTitle(data) +
    " · CV " + Number((data.penetration * 100).toFixed(2)) + "% · " : "";
  const replayStep = data.replay_step ?? data.step;
  const simulation = replayStep === data.step ? "" : t("계산 ", "Step ") + data.step + sec + " · ";
  const demand = hasRequestPlans(data) ? data.duration + sec + " · " : network !== "single" && Number.isFinite(data.scale)
    ? t("수요 ", "Demand ") + Number((100 * data.scale).toFixed(2)) + "% · " +
      (data.duration === 3600 ? t("1시간 · ", "1 h · ") : "") : "";
  el("settings").textContent = prefix + demand + simulation + t("기록 ", "Sample ") + replayStep + sec + " · " + seedLabel(data.seed);
}

function fileError(message) {
  el("error").hidden = false;
  el("error").textContent = message;
}

function openRecord(file, name) {
  const comparison = file?.format === "arebic-comparison-v1";
  if (comparison && !validBundle(file.records)) {
    fileError(t("세 제어 방식의 도로망·수요·실험 조건 일치 여부 확인 필요",
      "Check that all three policies share the same network, demand and experiment settings."));
    return;
  }
  if (!comparison && !valid(file)) {
    fileError(t("기록 읽기 실패 · --replay로 만든 replay.json 또는 comparison.replay.json 선택",
      "Cannot read this file. Open replay.json or comparison.replay.json generated with --replay."));
    return;
  }
  // Keep local data in a separate collection, even for the same VA network.
  // Nothing from the file is placed in the URL, storage, or bundled examples.
  filename = name;
  const localRecord = record => ({...record, stream: false, chunks: undefined});
  demos = comparison ? new Map(originalButtons.map(button => {
    const key = button.dataset.policy;
    return [key, localRecord(file.records.find(record => record.policy === key))];
  })) : new Map([["local", localRecord(file)]]);
  el("imported").hidden = false;
  el("importName").textContent = (comparison ? t("내 비교 실험 · ", "Local comparison · ") : t("내 주행 기록 · ", "Local replay · ")) + name;
  data = null;
  load(comparison ? "fixed" : "local");
}

function load(key, initial = false) {
  const record = demos.get(key);
  if (!valid(record, demos === bundled)) {
    fileError(t("주행 기록 읽기 실패 · 다른 기록 선택", "Cannot read this replay. Choose a different one."));
    return;
  }
  if (demos === bundled) lastDemo = key;
  const local = key === "local";
  const compare = Boolean(data) && !local && networkOf(data) === networkOf(record) &&
    (demos !== bundled || data.study === record.study);
  const resume = compare && playing;
  const time = compare && data.frames[frame][0];
  data = record;
  traffic = window.AREBIC_TRAFFIC.prepare(data, streamed());
  const odMode = initial ? query.get("od") : null;
  od.prepare(data, streamed(), odMode);
  const fixed = data.mode === "fixed", s = data.summary;
  const seconds = value => value === null ? "–" : value.toFixed(1) + sec;
  el("error").hidden = true;
  showChoices(key);
  showAnalysis(s);
  showComparison(local);
  showPolicies(local);
  showConflicts();
  el("grantKey").hidden = fixed;
  const method = el("method");
  if (networkOf(data) !== "single") {
    const notes = isHybrid(data) ? [
      t("교차로 선택 시 차량별 최초 요청 시각과 현재 계획 순번 표시",
        "Select a junction to see each vehicle’s first request time and current rank."),
      t("인접 교차로 정체와 상충 구간 예약에 따라 요청 순서와 계획 순서가 달라질 수 있음",
        "Congestion at adjacent junctions and conflict zone reservations can change the planned order.")
    ] : [
      t("신호 교차로의 제어 방식만 변경", "Only the control policy at signalized junctions varies."),
      t("무신호 교차로에는 모든 방식에 동일한 우선통행 규칙 적용",
        "Unsignalized junctions use the same right-of-way rules in every run.")
    ];
    if (data.replay_step > data.step) {
      notes.push(t(`시뮬레이션·안전 분석 수집 간격 ${data.step}초 · 웹 재생 간격 ${data.replay_step}초`,
        `Simulation and safety measurements every ${data.step} s · Replay samples every ${data.replay_step} s`));
    }
    bullets(method, notes);
  } else if (data.orchestrate) {
    bullets(method, [
      t("정지선 91.44 m 전부터 요청 시각·경로·속도·가감속을 반영해 차량별 통과 시각 계획",
        "Planning starts 91.44 m before the stop line using each vehicle’s request time, path, speed and acceleration."),
      t("실제 진입 허가는 정지선 30.48 m 이내 차로 선두 차량에만 부여",
        "Only the first vehicle in each lane can receive an entry grant within 30.48 m of the stop line.")
    ]);
  } else if (key === "optimized") {
    bullets(method, [
      t("같은 수요로 여러 신호 주기와 녹색 시간 조합 평가", "Cycle lengths and green times were tested under the same demand."),
      t("충돌과 강제 이동이 없는 후보 중 총 소요 시간이 가장 짧은 계획 선택",
        "The selected plan minimizes total system time among plans with zero collisions and teleports."),
      t("출발 대기 및 아직 도착하지 않은 차량의 시간 포함", "Time includes departure queues and unfinished trips.")
    ]);
  } else {
    bullets(method, fixed ? [
      t("미리 정한 순서와 시간에 따라 고정 신호 운영", "Fixed signals follow a preset sequence and timing."),
      t("차량별 진입 허가 미적용", "Vehicles enter without individual grants.")
    ] : [
      t("차량 경로가 겹치는 곳의 점유 시간을 예측해 진입 순서 결정",
        "AReBIC predicts when vehicles occupy shared points along their paths to set the entry order."),
      t("파란 구간은 정지선 91.44 m 전부터 시작 · 청록색 선은 200 ft와 100 ft 지점",
        "The blue zone starts 91.44 m upstream of the stop line. Teal lines mark 200 ft and 100 ft.")
    ]);
  }
  el("total").textContent = s.arrived + vehiclesUnit;
  el("remaining").textContent = s.in_network != null ? s.in_network + vehiclesUnit : "–";
  el("pending").textContent = s.not_departed != null ? s.not_departed + vehiclesUnit : "–";
  el("duration").textContent = seconds(s.mean_duration_s);
  el("waiting").textContent = seconds(s.mean_waiting_s);
  el("collisions").textContent = s.collisions + eventsUnit;
  el("teleports").textContent = s.teleports + eventsUnit;
  for (const metric of ["collisions", "teleports"]) {
    el(metric).classList.toggle("warning", s[metric] > 0);
  }
  timeline.max = data.frames.length - 1;
  el("controls").disabled = data.frames.length < 2;
  el("end").textContent = data.frames[data.frames.length - 1][0];
  plot();
  // Keep the same simulation time when comparing runs with different steps.
  let index = local ? 0 : Math.floor(data.frames.length / 2);
  if (!local && hasRequestPlans(data)) index = Math.max(0, index - 1);
  // Apply shared links once. Switching records and opening local files must
  // not reapply the time or the single-intersection magnification.
  const target = initial && query.get("t") ? Number(query.get("t")) : time;
  if (Number.isFinite(target) && target >= 0) {
    index = data.frames.findIndex(f => f[0] >= target);
    if (index < 0) index = data.frames.length - 1;
  }
  clearTracking();
  if (!compare) clearJunction();
  prepareMap();
  if (!compare) {
    focus = [...data.center];
    zoom = networkOf(data) === "single" ? 2.6 : 1;
    if (odMode && odMode !== "off") zoom = 1;
    const factor = Number(query.get("zoom"));
    if (initial && networkOf(data) === "single" && Number.isFinite(factor) && factor > 1) zoom *= factor;
  }
  selectFrame(index);
  clock = data.frames[frame][0];
  drawRoads();
  if (hasRequestPlans(data) && !initialJunction && !odMode && networkOf(data) !== "single" &&
      !compare && !local) busyJunction();
  openInitialView();
  setPlaying(resume);
}

el("coverageToggle").onclick = () => {
  showCoverage = !showCoverage;
  el("coverageToggle").setAttribute("aria-pressed", showCoverage);
  drawRoads();
};
el("fitCoverage").onclick = () => {
  if (route) route.view = "free";
  showCoverage = true;
  el("coverageToggle").setAttribute("aria-pressed", true);
  if (!selectedJunction && networkOf(data) !== "single") busyJunction();
  if (selectedJunction) focus = [selectedJunction.x, selectedJunction.y];
  else if (networkOf(data) === "single") focus = [...data.center];
  zoom = zoomFor(270);
  drawRoads();
};
function showTurn(mask) {
  const hit = blinker.example(mask, frame + 1);
  if (!hit) return;
  clearTracking();
  clearJunction();
  chooseEvent(-1);
  selectFrame(hit.frame);
  followed = hit.id;
  zoom = zoomFor(54);
  drawRoads();
  setPlaying(false);
}
el("turnLeft").onclick = () => showTurn(2);
el("turnRight").onclick = () => showTurn(1);

el("retry").onclick = () => { selectFrame(frame); setPlaying(false); };
el("oneSeed").onclick = () => { pooled = false; showPolicies(false); };
el("allSeeds").onclick = () => { pooled = true; showPolicies(false); };
el("toggle").onclick = () => {
  if (buffering && !el("retry").hidden) selectFrame(frame);
  setPlaying(!playing);
};
el("junction").onchange = event => {
  const value = event.target.value;
  const node = junctions.find(n => n.id === value);
  if (node) goToJunction(node);
  else zoomAt(0);
};
el("busy").onclick = busyJunction;
for (const id of ["67", "299", "302"]) {
  el("zoom" + id).onclick = () => {
    const site = junctions.find(node => node.id === id);
    if (site) {
      goToJunction(site);
      if (id === "302") el("cause302").open = true;
      (id === "302" ? el("junction302") : cars).scrollIntoView({block: "center"});
    }
  };
}
el("siteRadius").onchange = () => {
  chooseEvent(-1);
  showSiteTools();
  drawCars();
};
el("queueMotion").onclick = () => { queueSeries = "slow76"; showQueue(); };
el("queueStop").onclick = () => { queueSeries = "q76"; showQueue(); };
el("incident").onchange = event => {
  const i = Number(event.target.value);
  const hit = data.incidents?.[i];
  if (!hit || !streamed()) { drawCars(); return; }
  chooseEvent(-1);
  el("incident").value = String(i);
  clearTracking();
  clearJunction();
  selectFrame(data.frames.findIndex(f => f[0] >= hit.time - 3));
  focus = [hit.x, hit.y];
  zoom = zoomFor(65);
  setPlaying(false);
  drawRoads();
  cars.scrollIntoView({block: "center"});
};
el("unfollow").onclick = () => { clearTracking(); drawCars(); };
el("eventWindow").onchange = event => {
  const start = Number(event.target.value);
  conflictOptions(start);
  chooseEvent(start);
};
el("rewind").onclick = () => { chooseEvent(-1); selectFrame(0); setPlaying(false); };
timeline.oninput = () => { chooseEvent(-1); selectFrame(Number(timeline.value), true); setPlaying(false); };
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
    if (network !== networkOf(data)) {
      const suffix = isHybrid(data) && network !== "single" ? "_hybrid"
        : hasRequestPlans(data) ? "_requests" : "_improved";
      const preferred = demos === bundled && network + suffix;
      load(demos.has(preferred) ? preferred : choices(network)[0][0]);
    }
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
  if (!data || (zoom === 1 && !route)) return;
  // Map gestures change the camera, not the selected trip or its history.
  if (route) route.view = "free";
  focus[0] -= dx / scale;
  focus[1] += dy / scale;
  if (!redraw) redraw = requestAnimationFrame(() => {
    redraw = null;
    drawRoads();
  });
}

cars.addEventListener("wheel", event => {
  if (!data) return;
  const delta = event.deltaY * (event.deltaMode === 0 ? 1 : 16);
  const factor = Math.exp(-Math.max(-300, Math.min(300, delta)) * (event.ctrlKey ? 0.02 : 0.004));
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

function mapPoint(event) {
  const rect = cars.getBoundingClientRect();
  return {x: event.clientX - rect.left - width / 2, y: event.clientY - rect.top - height / 2};
}

function hitTest({x, y}, touch) {
  const endpoint = od.hit({x, y}, touch);
  if (endpoint) return {endpoint};
  let nearest = touch ? 18 : scale >= 0.25 ? 13 : 8;
  let node;
  for (const marker of markers) {
    const distance = Math.hypot(x - marker.x, y - marker.y);
    if (distance < nearest) {
      nearest = distance;
      node = marker.node;
    }
  }
  if (node) return {node};
  // Orient the hit box with the car, so a nearby car in an adjacent lane
  // doesn't steal taps near the front or rear bumper at high magnification.
  nearest = touch ? 14 : 6;
  let car;
  for (const candidate of targets) {
    const [px, py, , , , , angle, w, length] = candidate;
    const dx = x - px, dy = y - py;
    if (Math.abs(dx) + Math.abs(dy) > length + w + 2 * nearest) continue;
    const cos = Math.cos(angle), sin = Math.sin(angle);
    const across = Math.abs(dx * cos + dy * sin) - w / 2;
    const along = Math.abs(dy * cos - dx * sin) - length / 2;
    const distance = Math.max(across, along, 0);
    if (distance < nearest) {
      nearest = distance;
      car = candidate;
    }
  }
  return {car};
}

function inspect(point) {
  const {node, car, endpoint} = hitTest(point, false);
  od.inspect(endpoint);
  const label = el("vehicle");
  cars.classList.toggle("target", Boolean(node || car || endpoint));
  label.hidden = followed !== null || (!node && !car);
  if (!label.hidden) {
    label.textContent = node ? (en
      ? (node.priority ? "Zoom to priority junction " : "Zoom to signalized junction ") + node.id
      : node.id + (node.priority ? "번 우선통행 교차로 확대" : "번 신호 교차로 확대"))
      : (car[5] ? "CV " : t("일반 ", "Non-CV ")) + car[2] + " · " + (car[3] * 3.6).toFixed(1) + " km/h" +
        (car[4] && data.mode === "arebic" ? t(" · 진입 허가", " · Granted") : "") +
        (car[9] ? lampText(car[9]) : "") + t(" · 눌러서 추적", " · Click to follow");
  }
}

cars.onpointerdown = event => {
  if (event.button !== 0 || !data || !scale) return;
  const point = mapPoint(event);
  cars.setPointerCapture(event.pointerId);
  pointers.set(event.pointerId, point);
  drag = pointers.size === 1 ? {...point, ...hitTest(point, event.pointerType !== "mouse")} : null;
  el("vehicle").hidden = true;
};
cars.onpointermove = event => {
  const point = mapPoint(event);
  const previous = pointers.get(event.pointerId);
  if (!previous) {
    if (!pointers.size && event.pointerType === "mouse") inspect(point);
    return;
  }
  pointers.set(event.pointerId, point);
  if (pointers.size === 2) {
    const other = [...pointers.values()].find(p => p !== point);
    const before = Math.hypot(previous.x - other.x, previous.y - other.y);
    const after = Math.hypot(point.x - other.x, point.y - other.y);
    if (before > 1 && after > 1) zoomAt(after / before, other.x, other.y);
  } else if (pointers.size === 1) {
    if (drag && Math.hypot(point.x - drag.x, point.y - drag.y) < 4) return;
    const from = drag || previous;
    drag = null;
    pan(point.x - from.x, point.y - from.y);
  }
};
cars.onpointerup = event => {
  if (!pointers.delete(event.pointerId) || !drag) return;
  const {node, car, endpoint} = drag;
  drag = null;
  if (endpoint) od.pin(endpoint);
  else if (node) goToJunction(node);
  else if (car && car[2] !== followed) follow(car[2]);
  else if (car && route?.view === "free") el("fitRoute").click();
};
cars.onpointercancel = cars.onlostpointercapture = event => {
  if (pointers.delete(event.pointerId)) drag = null;
};
cars.onpointerleave = () => {
  od.inspect(null);
  el("vehicle").hidden = true;
  cars.classList.remove("target");
};
// Archived collision excerpts have their own geometry, raw SUMO timestamps
// and timer. Never interpolate through a contact or alter the main replay.
const priorReplay = (() => {
  const box = el("priorClip"), canvas = el("priorCanvas");
  const slider = el("priorSlider"), button = el("priorToggle");
  const colors = ["#ffbf65", "#6ce6ff"];
  let clip, lanes, timer;

  function draw() {
    if (!clip || !box.open || box.hidden || !canvas.clientWidth) return;
    const i = Number(slider.value);
    const [time, vehicles] = clip.frames[i];
    const pair = [clip.first, clip.second].map(id => vehicles.find(v => v[0] === id));
    const w = canvas.clientWidth, h = canvas.clientHeight;
    const dpi = Math.min(3, window.devicePixelRatio || 1);
    if (canvas.width !== Math.round(w * dpi)) canvas.width = Math.round(w * dpi);
    if (canvas.height !== Math.round(h * dpi)) canvas.height = Math.round(h * dpi);
    const c = canvas.getContext("2d");
    // Include both cars and the impact site, closing in as they approach.
    const points = [[clip.x, clip.y], ...pair.filter(Boolean).map(v => [v[1], v[2]])];
    const {left, right, top, bottom} = lineBounds(points);
    const cx = (left + right) / 2, cy = (bottom + top) / 2;
    const m = Math.min(h / 60, (w - 40) / (right - left + 12), (h - 40) / (top - bottom + 12));
    const px = x => w / 2 + (x - cx) * m, py = y => h / 2 + (cy - y) * m;
    c.setTransform(dpi, 0, 0, dpi, 0, 0);
    c.clearRect(0, 0, w, h);
    c.save();
    c.translate(px(0), py(0));
    c.scale(m, m);
    c.lineJoin = c.lineCap = "round";
    for (const [stroke, width] of [["#96b0ba", 3.5 + 1.2 / m], ["#354e5c", 3.4]]) {
      c.strokeStyle = stroke;
      c.lineWidth = width;
      c.stroke(lanes);
    }
    c.restore();
    c.strokeStyle = "#ff6d6d";
    c.lineWidth = 2;
    c.beginPath();
    c.arc(px(clip.x), py(clip.y), Math.max(11, 3.8 * m), 0, Math.PI * 2);
    c.stroke();
    function paint(car, color) {
      c.save();
      c.translate(px(car[1]), py(car[2]));
      c.rotate(car[3] * Math.PI / 180);
      drawCar(c, 4.76 * m, 1.5 * m, false, false, false, color);
      c.restore();
    }
    for (const car of vehicles) {
      if (!pair.includes(car)) paint(car, "#aec1ca");
    }
    pair.forEach((v, n) => {
      const speed = v ? (3.6 * v[4]).toFixed(1) + " km/h" : t("기록 없음", "No sample");
      el(n ? "priorB" : "priorA").textContent = (n ? clip.second : clip.first) + " · " + speed;
      if (!v) return;
      paint(v, colors[n]);
      const angle = v[3] * Math.PI / 180;
      const x = px(v[1]) - 2.38 * m * Math.sin(angle), y = py(v[2]) + 2.38 * m * Math.cos(angle);
      const labelX = Math.max(11, Math.min(w - 11, x + (n ? 24 : -24)));
      const labelY = Math.max(11, Math.min(h - 11, y + (n ? 24 : -24)));
      c.strokeStyle = c.fillStyle = colors[n];
      c.lineWidth = 1.3;
      c.beginPath();
      c.moveTo(x, y);
      c.lineTo(labelX, labelY);
      c.stroke();
      c.beginPath();
      c.arc(labelX, labelY, 9, 0, Math.PI * 2);
      c.fill();
      c.textAlign = "center";
      c.fillStyle = "#0d232e";
      c.font = "bold 12px system-ui";
      c.fillText(n ? "B" : "A", labelX, labelY + 4);
    });
    const caption = time + sec + " · " + (time === clip.time ? t("충돌 시각", "Collision")
      : (en ? (clip.time - time) + " s before collision" : "충돌 " + (clip.time - time) + "초 전"));
    el("priorTime").textContent = caption;
    slider.setAttribute("aria-valuetext", caption);
  }

  function pause() {
    clearInterval(timer);
    timer = null;
    button.textContent = slider.value === slider.max ? t("다시 재생", "Replay") : t("재생", "Play");
    button.setAttribute("aria-label", en ? button.textContent + " original clip" : "수정 전 기록 " + button.textContent);
  }

  function select(id) {
    const next = id && window.AREBIC_PRIOR?.[id];
    if (clip === next) return;
    pause();
    box.open = false;
    clip = next;
    box.hidden = !clip;
    if (!clip) return;
    lanes = pathFor(clip.lanes.map(lineBounds));
    slider.max = clip.frames.length - 1;
    slider.value = 0;
    el("priorSource").textContent = t("수정 전 AReBIC 별도 기록 · ", "Archived AReBIC clip before correction · ") +
      junctionName(id) + " · " + seedLabel(clip.seed) + t(" · 충돌 ", " · Collision at ") + clip.time + sec;
  }

  slider.oninput = () => { pause(); draw(); };
  button.onclick = () => {
    if (timer) return pause();
    if (slider.value === slider.max) slider.value = 0;
    button.textContent = t("일시 정지", "Pause");
    button.setAttribute("aria-label", t("수정 전 기록 일시 정지", "Pause original clip"));
    draw();
    timer = setInterval(() => {
      slider.value = Number(slider.value) + 1;
      draw();
      if (slider.value === slider.max) pause();
    }, 500);
  };
  box.ontoggle = () => { pause(); draw(); };
  new ResizeObserver(draw).observe(canvas);
  document.addEventListener("visibilitychange", () => { if (document.hidden) pause(); });
  return {select};
})();

document.addEventListener("keydown", event => {
  if (data && [",", "."].includes(event.key) && !event.altKey && !event.metaKey && !event.ctrlKey &&
      !event.target.closest("#priorClip, select, input:not([type=range]), textarea, [contenteditable]")) {
    event.preventDefault();
    const index = frame + (event.key === "." ? 1 : -1);
    if (data.frames[index]) {
      selectFrame(index);
      setPlaying(false);
    }
  }
  if (event.key === "Escape" && followed !== null) {
    clearTracking();
    drawCars();
  }
});
document.onvisibilitychange = () => { if (document.hidden && playing) setPlaying(false); };
new ResizeObserver(drawRoads).observe(roads);
load(lastDemo, true);

// Share only bundled scenario identifiers. Local imports stay in this tab.
window.AREBIC_LANG.setContext(params => {
  if (demos !== bundled || !data || !data.frames[frame]) return;
  params.set("demo", lastDemo);
  params.set("t", String(data.frames[frame][0]));
  params.set("od", el("odMode").value);
  for (const key of ["vehicle", "junction", "zoom"]) params.delete(key);
  if (selectedJunction) params.set("junction", selectedJunction.id);
  if (followed !== null) params.set("vehicle", followed);
  if (networkOf(data) === "single" && zoom > 1) params.set("zoom", String(zoom));
});
