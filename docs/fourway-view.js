"use strict";

// Use the matched rows exported by arebic.fourway, including for file:// viewing.
(() => {
  const {en, t, bullets, setContext} = window.AREBIC_LANG;
  const el = id => document.getElementById(id);
  const labels = {arebic: t("기존형", "Baseline"), improved: t("협력형", "Cooperative"), orchestrate: t("요청 순서형", "Request order"), hybrid: t("결합형", "Hybrid")};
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
      ? value.toLocaleString(t("ko-KR", "en-US"), {minimumFractionDigits: digits, maximumFractionDigits: digits})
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
    const change = base > 0 ? (diff > 0 ? "+" : "") + number(diff * 100 / base, 2) + "%" : t("산출 불가", "N/A");
    const status = !base || !diff ? "" : (diff > 0) === higherBetter ? "better" : "worse";
    const delta = element("p", t(labels[reference.value] + " 대비 결합형 ", "Hybrid vs. " + labels[reference.value] + " "));
    delta.append(element("b", change, status));
    panel.append(delta);
    return panel;
  }

  // Each table keeps the same column order, including when the reference changes.
  function table(id, title, rows, groups) {
    const grid = element("table");
    grid.setAttribute("aria-label", title);
    const header = element("tr");
    for (const name of [t("지표", "Metric"), ...Object.values(labels)]) {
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
    const region = network === "va" ? t("VA 전체망", "Full VA network") : t("VA 부분망", "VA subnetwork");
    const period = pooled ? t("시드 1–3 합산", "Seeds 1–3 pooled") : t("시드 ", "Seed ") + seed;
    el("scope").textContent = region + " · " + period + t(" · 방식별 출발 요청 " + number(rows[0].requested) + t("대", "vehicles"), " · " + number(rows[0].requested) + " requests per policy");
    el("charts").replaceChildren(
      chart(rows, "delay_per_request_s", t("요청당 지체", "Delay per request"), t("초", "s"), 2, false),
      chart(rows, "arrived", t("도착 차량", "Arrivals"), t("대", "vehicles"), 0, true),
      chart(rows, "ssam_per_1000_vehicle_km", t("SSAM 상충", "SSAM conflicts"), t("건 / 1,000 차량·km", "per 1,000 veh·km"), 2, false)
    );
    table("efficiency", t("교통 효율", "Traffic efficiency"), rows, [
      [t("종료 시점의 차량 수 (대)", "Vehicle counts at the end of the run"), [
        ["requested", t("출발 요청", "Departure requests")], ["not_departed", t("미출발", "Not departed")], ["in_network", t("운행 중", "In network")], ["arrived", t("도착", "Arrived")]
      ]],
      [t("통행 시간과 주행 거리", "Travel time and distance"), [
        ["delay_per_request_s", t("요청당 지체 (초)", "Delay per request (s)"), 2], ["vehicle_km", t("총주행 거리 (차량·km)", "Distance traveled (veh·km)"), 2],
        ["mean_duration_s", t("도착 차량 평균 통행 (초)", "Mean trip time for arrivals (s)"), 2], ["mean_waiting_s", t("도착 차량 평균 대기 (초)", "Mean wait for arrivals (s)"), 2]
      ]]
    ]);
    table("safety", t("SSAM 상충과 SUMO 안전 지표", "SSAM conflicts and SUMO safety measures"), rows, [
      [t("SSAM · 주행 거리당 상충 (건 / 1,000 차량·km)", "SSAM · Conflicts per 1,000 vehicle-km"), [
        ["ssam_per_1000_vehicle_km", t("전체", "Total"), 2], ["rear_end_per_1000_vehicle_km", t("추돌형", "Rear-end"), 2],
        ["crossing_per_1000_vehicle_km", t("교차형", "Crossing"), 2], ["lane_change_per_1000_vehicle_km", t("차로변경형", "Lane change"), 2]
      ]],
      [t("SSAM · 상충 건수", "SSAM · Conflict counts"), [
        ["ssam_conflicts", t("전체", "Total")], ["rear_end", t("추돌형", "Rear-end")], ["crossing", t("교차형", "Crossing")], ["lane_change", t("차로변경형", "Lane change")]
      ]],
      [t("SSAM · 교차로 반경 30 m 이내 상충", "SSAM · Conflicts within 30 m of each junction"), [
        ["j67_entries", t("67번 실제 진입 (회)", "Junction 67 entries")], ["j67_rear_end_30m", t("67번 추돌형 (건)", "Junction 67 rear-end conflicts")],
        ["j67_rear_end_30m_per_1000_entries", t("67번 추돌형 (건 / 진입 1,000회)", "Junction 67 rear-end conflicts per 1,000 entries"), 2],
        ["j299_crossing", t("299번 교차형 (건)", "Junction 299 crossing conflicts")], ["j302_crossing", t("302번 교차형 (건)", "Junction 302 crossing conflicts")]
      ]],
      [t("SUMO · 모의 충돌과 경고", "SUMO · Simulated collisions and warnings"), [
        ["collisions", t("충돌 (건)", "Collisions")], ["teleports", t("강제 이동 (건)", "Teleports")],
        ["emergency_braking_warnings", t("긴급제동 경고 (건)", "Emergency braking warnings")],
        ["emergency_braking_warnings_per_1000_vehicle_km", t("긴급제동 경고 (건 / 1,000 차량·km)", "Emergency braking warnings per 1,000 vehicle-km"), 2]
      ]]
    ]);
    table("upstream", t("상류 예약과 진입 허가", "Upstream reservations and entry grants"), rows, [
      [t("전체 신호 교차로", "All signalized junctions"), [
        ["first_checkpoints", t("첫 계획 (건)", "First plans")], ["non_cv_checkpoints", t("일반 차량 첫 계획 (건)", "First plans for conventional vehicles")],
        ["far_first_checkpoints", t("60.96 m 밖 첫 계획 (건)", "First plans beyond 60.96 m")],
        ["speed_commands", t("CV 속도 명령 (건)", "CV speed commands")], ["far_advice", t("그중 60.96 m 밖 (건)", "Of these, beyond 60.96 m")],
        ["max_advice_m", t("가장 먼 속도 명령 (m)", "Farthest speed command (m)"), 2], ["grants", t("진입 허가 (건)", "Entry grants")],
        ["max_grant_m", t("가장 먼 진입 허가 (m)", "Farthest grant (m)"), 2]
      ]],
      [t("67번 교차로 · v75 양쪽 진입 차로", "Junction 67 · Both incoming lanes of v75"), [
        ["j67_v75_first", t("첫 계획 (건)", "First plans")], ["j67_v75_far", t("그중 60.96 m 밖 (건)", "Of these, beyond 60.96 m")],
        ["j67_v75_max_m", t("가장 먼 첫 계획 (m)", "Farthest first plan (m)"), 2]
      ]]
    ]);
    const combined = rows.find(r => r.policy === "hybrid");
    bullets(el("planning"), [
      t("차량별 계획 " + number(combined.plans) + "회", "Vehicle plans computed · " + number(combined.plans)),
      t("후속 차량 " + number(combined.followers) + "회", "Plans for following vehicles · " + number(combined.followers)),
      t("상류 연장 구간 " + number(combined.extended) + "회", "Plans on upstream extensions · " + number(combined.extended)),
      t("다른 차로의 선행 요청보다 우선 " + number(combined.ahead_of_older) + "회",
        "Plans prioritized ahead of earlier requests in another lane · " + number(combined.ahead_of_older))
    ]);
    el("replay").href = "index.html?demo=" + network + "_improved" + (en ? "&lang=en" : "");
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
      if (en) params.set("lang", "en");
      window.history.replaceState(null, "", "?" + params);
    }
  }
  for (const key of Object.keys(filters)) {
    for (const button of el(key).querySelectorAll("button")) {
      button.onclick = () => { filters[key] = button.dataset.value; update(); };
    }
  }
  setContext(params => {
    for (const [key, value] of Object.entries(filters)) params.set(key, value);
    params.set("reference", reference.value);
  });
  reference.onchange = update;
  render();
})();
