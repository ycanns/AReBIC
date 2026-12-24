"use strict";

// Classic scripts keep this viewer usable directly from file://.
const el = id => document.getElementById(id);
const timeline = el("timeline");
const roads = el("roads");
const cars = el("cars");
const extents = [335, 130, 75, 40]; // Distance from centre to nearest edge in metres
const laneWidth = 3.66;
const stopLine = 3 * laneWidth + 6.5; // Matches the geometry in arebic/scenario.py
let data, speeds, nextCars, width, height, scale;
let frame = 0, zoom = 1, playing = false, clock = 0, previousTick, animation;
let targets = [];

function valid(record) {
  const list = Array.isArray;
  const finite = Number.isFinite;
  const point = p => list(p) && p.length === 2 && p.every(finite);
  const count = n => Number.isInteger(n) && n >= 0;
  const flag = f => typeof f === "boolean" || f === 1 || f === 0;
  const car = v => list(v) && (typeof v[0] === "string" || count(v[0])) &&
    v.slice(1, 5).every(finite) && flag(v[5]) && flag(v[6]);
  const s = record?.summary;
  return s && finite(record.step) && record.step > 0 && Number.isInteger(record.seed) &&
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

function drawRoads() {
  if (!data) return;
  width = roads.clientWidth;
  height = roads.clientHeight;
  if (!width || !height) return;
  scale = Math.min(width, height) / (2 * extents[zoom]);
  const dpi = window.devicePixelRatio || 1;
  for (const canvas of [roads, cars]) {
    canvas.width = Math.round(width * dpi);
    canvas.height = Math.round(height * dpi);
    canvas.getContext("2d").setTransform(dpi, 0, 0, dpi, width * dpi / 2, height * dpi / 2);
  }
  const c = roads.getContext("2d");
  const line = (x, y, x2, y2, color, weight = 1) => {
    c.beginPath();
    c.moveTo(x, y);
    c.lineTo(x2, y2);
    c.strokeStyle = color;
    c.lineWidth = weight;
    c.stroke();
  };
  const radius = Math.max(width, height) / 2;
  for (let n = 0; n < radius; n += 25 * scale) {
    for (const p of [n, -n]) {
      line(p, -radius, p, radius, "#15303c");
      line(-radius, p, radius, p, "#15303c");
    }
  }
  // SUMO uses y-up coordinates and provides the actual internal turning paths.
  const paths = new Path2D();
  const ends = [0, 0, 0, 0];
  for (const lane of data.lanes) {
    lane.forEach(([x, y], i) => {
      const px = (x - data.center[0]) * scale, py = (data.center[1] - y) * scale;
      [-py, px, py, -px].forEach((p, arm) => { ends[arm] = Math.max(ends[arm], p); });
      if (i === 0) paths.moveTo(px, py);
      else paths.lineTo(px, py);
    });
  }
  c.lineJoin = c.lineCap = "round";
  for (const [color, margin] of [["#1c3946", 6], ["#778993", 1.7], ["#354b58", 0.35]]) {
    c.lineWidth = laneWidth * scale + margin;
    c.strokeStyle = color;
    c.stroke(paths);
  }
  c.lineCap = "butt";
  const lane = laneWidth * scale, edge = -stopLine * scale;
  const steps = [100, 200, 300].map(ft => [ft, edge - ft * 0.3048 * scale]);
  for (let arm = 0; arm < 4; arm++) {
    c.save();
    c.rotate(arm * Math.PI / 2);
    const far = -Math.min(radius, ends[arm]);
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
  if (zoom > 0) {
    const labelX = width < 400 ? 3 * lane + 8 : -3.5 * lane - 6;
    for (const [ft, y] of steps) c.fillText(ft + " ft", labelX, y + 4);
  }
  const metres = zoom === 0 ? 100 : zoom >= 2 ? 10 : 25;
  const x = 20 - width / 2, y = height / 2 - 20;
  c.fillStyle = "#c7d6dd";
  c.textAlign = "left";
  c.fillText(metres + " m", x, y - 8);
  line(x, y, x + metres * scale, y, c.fillStyle, 2);
  for (const dx of [0, metres * scale]) line(x + dx, y, x + dx, y - 5, c.fillStyle);
  el("in").disabled = zoom === extents.length - 1;
  el("out").disabled = zoom === 0;
  drawCars();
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
    const px = (x - data.center[0] + (next[1] - x) * fraction) * scale;
    const py = (data.center[1] - y - (next[2] - y) * fraction) * scale;
    if (Math.abs(px) > width / 2 + length || Math.abs(py) > height / 2 + length) continue;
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
    targets.push([px - Math.sin(angle) * length / 2, py + Math.cos(angle) * length / 2, id, speed]);
  }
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

function load(record, filename, startFrame) {
  if (!valid(record)) {
    el("error").hidden = false;
    el("error").textContent = "기록을 읽을 수 없습니다. --replay로 생성한 replay.json을 열어 주세요.";
    return;
  }
  data = record;
  const fixed = data.mode === "fixed", s = data.summary;
  const seconds = value => value === null ? "–" : value.toFixed(1) + "초";
  el("error").hidden = true;
  if (filename) el("example").value = "-1";
  el("source").hidden = !filename;
  el("source").textContent = filename || "";
  el("mode").textContent = fixed ? "고정 신호" : "AReBIC";
  const cv = filename ? "CV " + Number((100 * data.penetration).toFixed(2)) + "% · " : "";
  el("settings").textContent = cv + "간격 " + data.step + "초 · 시드 " + data.seed;
  el("grantKey").hidden = fixed;
  el("method").textContent = fixed
    ? "고정 신호는 미리 정한 순서와 시간에 따라 차량을 보냅니다. 개별 진입 허가는 적용하지 않습니다."
    : "AReBIC은 차량별 경로에서 같은 지점을 점유하는 시간을 예측해 진입 순서를 정합니다. 청록색 선은 정지선까지 300, 200, 100 ft가 남은 지점입니다.";
  el("total").textContent = s.arrived + "대";
  el("remaining").textContent = s.in_network != null ? s.in_network + "대" : "–";
  el("pending").textContent = s.not_departed != null ? s.not_departed + "대" : "–";
  el("duration").textContent = seconds(s.mean_duration_s);
  el("waiting").textContent = seconds(s.mean_waiting_s);
  el("collisions").textContent = s.collisions + "건";
  el("teleports").textContent = s.teleports + "건";
  timeline.max = data.frames.length - 1;
  el("controls").disabled = data.frames.length < 2;
  el("end").textContent = data.frames[data.frames.length - 1][0];
  plot();
  // Open the example mid-run to show traffic without autoplay.
  selectFrame(startFrame ?? (filename ? 0 : Math.floor(data.frames.length / 2)));
  clock = data.frames[frame][0];
  drawRoads();
  setPlaying(false);
}

el("toggle").onclick = () => setPlaying(!playing);
el("rewind").onclick = () => { selectFrame(0); setPlaying(false); };
timeline.oninput = () => { selectFrame(Number(timeline.value)); setPlaying(false); };
el("out").onclick = () => { zoom--; drawRoads(); };
el("in").onclick = () => { zoom++; drawRoads(); };
el("example").onchange = () => {
  const example = window.AREBIC_DEMOS[Number(el("example").value)];
  const resume = playing;
  load(example, null, window.AREBIC_DEMOS.includes(data) ? frame : undefined);
  if (resume) setPlaying(true);
};
el("open").onclick = () => el("file").click();
el("file").onchange = async event => {
  const file = event.target.files[0];
  if (!file) return;
  event.target.value = "";
  let record;
  try { record = JSON.parse(await file.text()); }
  catch { record = null; }
  load(record, file.name);
};
cars.onpointerdown = cars.onpointermove = event => {
  const x = event.offsetX - width / 2, y = event.offsetY - height / 2;
  let distance = Math.max(12, 2.6 * scale);
  const label = el("vehicle");
  label.hidden = true;
  for (const [px, py, id, speed] of targets) {
    const d = Math.hypot(x - px, y - py);
    if (d < distance) {
      label.textContent = id + " · " + (speed * 3.6).toFixed(1) + " km/h";
      label.hidden = false;
      distance = d;
    }
  }
};
cars.onpointerleave = event => {
  if (event.pointerType === "mouse") el("vehicle").hidden = true;
};
document.onvisibilitychange = () => { if (document.hidden && playing) setPlaying(false); };
new ResizeObserver(drawRoads).observe(roads);
load(window.AREBIC_DEMOS[0]);
