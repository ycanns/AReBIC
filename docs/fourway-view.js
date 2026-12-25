"use strict";

// Use the matched rows exported by arebic.fourway, including for file:// viewing.
(() => {
  const el = id => document.getElementById(id);
  const labels = {arebic: "기존형", improved: "협력형", orchestrate: "요청 순서형", hybrid: "결합형"};
  const policies = Object.keys(labels);
  const study = window.AREBIC_FOURWAY;
  const reference = el("reference");
  const query = new URLSearchParams(window.location.search);
  const choice = (key, options, fallback) => options.includes(query.get(key)) ? query.get(key) : fallback;
  const filters = {
    network: choice("network", ["va", "district"], "va"),
    seed: choice("seed", ["1", "2", "3"], "all")
  };
  reference.value = choice("reference", policies.slice(0, 3), "improved");

  function element(tag, text, className) {
    const node = document.createElement(tag);
    if (text !== undefined) node.textContent = text;
    if (className) node.className = className;
    return node;
  }

  function number(value, digits = 0) {
    return Number.isFinite(value)
      ? value.toLocaleString("ko-KR", {minimumFractionDigits: digits, maximumFractionDigits: digits})
      : "–";
  }

  function chart(rows, key, title, unit, digits, higherBetter) {
    const panel = element("div");
    const heading = element("h3", title);
    heading.append(element("small", unit));
    panel.append(heading);
    const max = Math.max(...rows.map(row => row[key]));
    for (const row of rows) {
      const line = element("div", undefined, row.policy);
      const bar = element("i");
      bar.style.width = (max > 0 ? row[key] * 100 / max : 0) + "%";
      const track = element("span", undefined, "track");
      track.append(bar);
      line.append(element("span", labels[row.policy]), track, element("b", number(row[key], digits)));
      panel.append(line);
    }
    const base = rows.find(r => r.policy === reference.value)[key];
    const diff = rows.find(r => r.policy === "hybrid")[key] - base;
    const change = base > 0 ? (diff > 0 ? "+" : "") + number(diff * 100 / base, 2) + "%" : "산출 불가";
    const status = !base || !diff ? "" : (diff > 0) === higherBetter ? "better" : "worse";
    const delta = element("p", labels[reference.value] + " 대비 결합형 ");
    delta.append(element("b", change, status));
    panel.append(delta);
    return panel;
  }

  // Each table keeps the same column order, including when the reference changes.
  function table(id, title, rows, groups) {
    const grid = element("table");
    grid.setAttribute("aria-label", title);
    const header = element("tr");
    for (const name of ["지표", ...Object.values(labels)]) {
      const th = element("th", name);
      th.scope = "col";
      header.append(th);
    }
    const head = element("thead");
    head.append(header);
    grid.append(head);
    for (const [label, fields] of groups) {
      const body = element("tbody");
      const tr = element("tr");
      const group = element("th", label, "group");
      group.scope = "rowgroup";
      group.colSpan = policies.length + 1;
      tr.append(group);
      body.append(tr);
      for (const [key, text, digits] of fields) {
        const line = element("tr");
        const name = element("th", text);
        name.scope = "row";
        line.append(name);
        for (const row of rows) line.append(element("td", number(row[key], digits)));
        body.append(line);
      }
      grid.append(body);
    }
    const wrap = el(id);
    wrap.className = "scroll";
    wrap.tabIndex = 0;
    wrap.setAttribute("role", "region");
    wrap.setAttribute("aria-label", title);
    wrap.replaceChildren(grid);
  }

  function render() {
    const {network, seed} = filters;
    const pooled = seed === "all";
    const source = pooled ? study?.pooled : study?.runs;
    const rows = policies.map(policy => source?.find(r => r.network === network &&
      r.policy === policy && (pooled || r.seed === Number(seed))));
    const missing = rows.some(r => !r);
    el("error").hidden = !missing;
    el("report").hidden = missing;
    if (missing) return;
    const region = network === "va" ? "VA 전체망" : "VA 부분망";
    const period = pooled ? "시드 1–3 합산" : "시드 " + seed;
    el("scope").textContent = region + " · " + period + " · 방식별 출발 요청 " + number(rows[0].requested) + "대";
    el("charts").replaceChildren(
      chart(rows, "delay_per_request_s", "요청당 지체", "초", 2, false),
      chart(rows, "arrived", "도착 차량", "대", 0, true),
      chart(rows, "ssam_per_1000_vehicle_km", "SSAM 상충", "건 / 1,000 차량·km", 2, false)
    );
    table("efficiency", "교통 효율", rows, [
      ["종료 시점의 차량 수 (대)", [
        ["requested", "출발 요청"], ["not_departed", "미출발"], ["in_network", "운행 중"], ["arrived", "도착"]
      ]],
      ["통행 시간과 주행 거리", [
        ["delay_per_request_s", "요청당 지체 (초)", 2], ["vehicle_km", "총주행 거리 (차량·km)", 2],
        ["mean_duration_s", "도착 차량 평균 통행 (초)", 2], ["mean_waiting_s", "도착 차량 평균 대기 (초)", 2]
      ]]
    ]);
    table("safety", "SSAM 상충과 SUMO 안전 지표", rows, [
      ["SSAM · 주행 거리당 상충 (건 / 1,000 차량·km)", [
        ["ssam_per_1000_vehicle_km", "전체", 2], ["rear_end_per_1000_vehicle_km", "추돌형", 2],
        ["crossing_per_1000_vehicle_km", "교차형", 2], ["lane_change_per_1000_vehicle_km", "차로변경형", 2]
      ]],
      ["SSAM · 상충 건수", [
        ["ssam_conflicts", "전체"], ["rear_end", "추돌형"], ["crossing", "교차형"], ["lane_change", "차로변경형"]
      ]],
      ["SSAM · 교차로 반경 30 m 이내 상충", [
        ["j67_entries", "67번 실제 진입 (회)"], ["j67_rear_end_30m", "67번 추돌형 (건)"],
        ["j67_rear_end_30m_per_1000_entries", "67번 추돌형 (건 / 진입 1,000회)", 2],
        ["j299_crossing", "299번 교차형 (건)"], ["j302_crossing", "302번 교차형 (건)"]
      ]],
      ["SUMO · 모의 충돌과 경고", [
        ["collisions", "충돌 (건)"], ["teleports", "강제 이동 (건)"],
        ["emergency_braking_warnings", "긴급제동 경고 (건)"],
        ["emergency_braking_warnings_per_1000_vehicle_km", "긴급제동 경고 (건 / 1,000 차량·km)", 2]
      ]]
    ]);
    table("upstream", "상류 예약과 진입 허가", rows, [
      ["전체 신호 교차로", [
        ["first_checkpoints", "첫 계획 (건)"], ["non_cv_checkpoints", "일반 차량 첫 계획 (건)"],
        ["far_first_checkpoints", "60.96 m 밖 첫 계획 (건)"],
        ["speed_commands", "CV 속도 명령 (건)"], ["far_advice", "그중 60.96 m 밖 (건)"],
        ["max_advice_m", "가장 먼 속도 명령 (m)", 2], ["grants", "진입 허가 (건)"],
        ["max_grant_m", "가장 먼 진입 허가 (m)", 2]
      ]],
      ["67번 교차로 · v75 양쪽 진입 차로", [
        ["j67_v75_first", "첫 계획 (건)"], ["j67_v75_far", "그중 60.96 m 밖 (건)"],
        ["j67_v75_max_m", "가장 먼 첫 계획 (m)", 2]
      ]]
    ]);
    const combined = rows.find(r => r.policy === "hybrid");
    el("planning").textContent = "결합형은 차량별 계획을 총 " + number(combined.plans) +
      "회 계산했습니다. 후속 차량은 " + number(combined.followers) + "회, 상류 연장 구간의 차량은 " +
      number(combined.extended) + "회 반영했습니다. 다른 차로에 더 이른 요청이 있는데도 우선한 경우는 " +
      number(combined.ahead_of_older) + "회입니다.";
    el("replay").href = "index.html?demo=" + network + "_improved";
    for (const key of Object.keys(filters)) {
      for (const button of el(key).querySelectorAll("button")) {
        button.setAttribute("aria-pressed", filters[key] === button.dataset.value);
      }
    }
  }

  function update() {
    render();
    if (["http:", "https:"].includes(window.location.protocol)) {
      const params = new URLSearchParams({...filters, reference: reference.value});
      window.history.replaceState(null, "", "?" + params);
    }
  }
  for (const key of Object.keys(filters)) {
    for (const button of el(key).querySelectorAll("button")) {
      button.onclick = () => { filters[key] = button.dataset.value; update(); };
    }
  }
  reference.onchange = update;
  render();
})();
