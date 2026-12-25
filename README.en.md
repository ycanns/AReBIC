# SUMO + AReBIC

[한국어](README.md) · **English**

[**Compare four VA policies**](https://ycanns.github.io/AReBIC/fourway.html?lang=en) · [**VA subnetwork results**](https://ycanns.github.io/AReBIC/fourway.html?network=district&lang=en) · [Simultaneous left and right turns](https://ycanns.github.io/AReBIC/?demo=single_requests&t=80&zoom=3&lang=en)

[**Compare replays**](https://ycanns.github.io/AReBIC/?demo=va_arebic&lang=en) · [**Compare the VA subnetwork**](https://ycanns.github.io/AReBIC/?demo=district_arebic&lang=en) · [Model and MATLAB port](MODEL.md) · [Development guide](AGENTS.md)

- Run traffic and safety experiments at one junction or across VA in **Python and Eclipse SUMO**. No MATLAB, VISSIM or original research folder is required.
- AReBIC uses each approaching vehicle’s position and destination to predict when it will occupy conflict points. It adjusts connected vehicle (CV) speeds and entry order by lane.
- Coverage includes 36 movements at one junction and 756 movements across 51 signalized junctions in the full VA network.
- **[Open the viewer](https://ycanns.github.io/AReBIC/?lang=en)** to replay recorded SUMO runs. Use the local commands below for new demand levels or seeds.
- At the single junction, compare CV penetration of 100%, 50% and 0% with two fixed-time signal plans.
- On the full VA network and VA subnetwork, compare Baseline and Cooperative under identical demand after the junction 302 correction. The earlier network has a separate comparison of fixed signals, optimized signals and Baseline.
- Use **Show conflict location** to jump to an event in time and space.

**Junction replays** · [Exit queue at 67](https://ycanns.github.io/AReBIC/?demo=va_improved&junction=67&lang=en) · [Lane connections at 302](https://ycanns.github.io/AReBIC/?demo=va_improved&junction=302&lang=en) · [Collision analysis at 302](VA302.md)

- Play a recording and click a vehicle to follow its ID and speed. Use a modern browser to load the replay one minute at a time.
- Choose a signalized junction from the zoom list or click a blue circle to see its pre-entry stop rate. Purple diamonds mark corrected priority junctions.
- At [32](https://ycanns.github.io/AReBIC/?demo=va_arebic&junction=32&lang=en), [82](https://ycanns.github.io/AReBIC/?demo=va_arebic&junction=82&lang=en) and [335](https://ycanns.github.io/AReBIC/?demo=va_arebic&junction=335&lang=en), open the earlier collision clip to replay the preceding 8 seconds separately.
- Find the busiest signalized junction by counting vehicles within 75 m at the current time. Zoom with the wheel, pinch or +/− buttons and drag to pan.

**[Track vehicle v35 at junction 320](https://ycanns.github.io/AReBIC/?demo=district_requests&junction=320&t=80&vehicle=v35&lang=en)** · [Follow a vehicle in a one-hour recording](https://ycanns.github.io/AReBIC/?demo=district_archive&t=180&vehicle=v1&lang=en)

- Select a vehicle on the map or in the reservation table. A **solid mint line** shows its past path and a **dashed pink line** its later path, both from the recorded run.
- Switch between the full route and vehicle tracking. The boundary between the paths moves with playback time.
- Zooming or dragging preserves the trajectory and plots. Follow the vehicle to recenter it, then use × or Esc to clear the selection.
- The vehicle history plots speed (km/h) above acceleration (m/s²) on a shared time axis.
- [Vehicle v35 in the VA subnetwork](https://ycanns.github.io/AReBIC/?demo=district_requests&junction=320&t=80&vehicle=v35&lang=en) contacted junction 320 at 74 s, received permission at 79 s and entered at 81.5 s. Click a time or plot to pause there.
- Zoom in to include 5 seconds on either side, then return to the full timeline.
- Choose a junction from the list for [v1’s trip through several junctions](https://ycanns.github.io/AReBIC/?demo=district_archive&t=319&vehicle=v1&lang=en).
- For archived one-hour runs, the viewer derives acceleration from speed changes and uses the controller’s first detection as the contact time. It labels conventional vehicles by first detection. Fixed and optimized signals issue no individual grants.
- Network volume counts departures and entries at the selected junction, both over the last 60 seconds and cumulatively. The first 60 seconds use elapsed time only. The single junction is selected automatically.
- At 80 s in the VA subnetwork example, 115 vehicles entered the network and 12 entered junction 320 in the last 60 seconds.
- Network density divides all active vehicles by lane length excluding internal connectors. At that time, 139 vehicles over 87.825 km give 1.58 vehicles per lane-km.
- Zooming preserves the network-wide calculation. A dash (–) marks values unavailable in older local files.

## Origin and destination demand

[Full VA network at 30 minutes](https://ycanns.github.io/AReBIC/?demo=va_improved&t=1800&od=both&lang=en) · [VA subnetwork at 1 hour](https://ycanns.github.io/AReBIC/?demo=district_improved&t=3600&od=both&lang=en)

- Use **OD demand** to show origins (O), destinations (D) or both.
- Fit the whole network or click a name in the table to zoom to a location. Circles and tables stay synchronized during playback and rewinding.

| Circle | Origin (O) | Destination (D) |
|---|---|---|
| Dashed outline | Total assigned demand | Total assigned demand |
| Solid outline | Requests due by the current time | Trips to this destination whose requested departure time has passed or is now due |
| Filled area | Actual departures | Actual arrivals |

- Each circle shows **actual count / cumulative assigned demand**. Vehicles still waiting to depart and vehicles in transit both count as outstanding arrivals.
- Under these [counting rules](MODEL.md#출발지와-도착지의-누적-수요), Cooperative on the full VA network at 1,800 s with seed 1 recorded 8,583 requests, 8,249 departures and 3,712 arrivals.
- At 3,600 s the VA subnetwork recorded 6,494 requests, 5,182 departures and 3,770 arrivals.

## Traffic performance and SSAM conflicts for four VA policies

[Hybrid on the full VA network](https://ycanns.github.io/AReBIC/?demo=va_hybrid&junction=busy&lang=en) · [Hybrid on the VA subnetwork](https://ycanns.github.io/AReBIC/?demo=district_hybrid&junction=busy&lang=en) · [Reservations and turning conflicts](MODEL.md#차량별-상류-예약과-협력-제어의-결합)

- **Hybrid** records the first request, intended movement, position, speed and acceleration of leaders and followers starting up to 91.44 m upstream of the stop line.
- It recalculates passage times every 0.5 s using neighboring queues and available space at the exit of junction 67. Only the leader on the final approach lane can enter.
- Compare four policies on the same network corrected at 302, with 100% original demand, 50% CV assignment probability, seeds 1, 2 and 3, and 3,600 s at 0.5 s intervals.
- All runs used CPU, libsumo 1.29.0 and one SUMO thread. SSAM 3 thresholds were 1.5 s TTC and 5 s PET.
- The study paired 12 archived Baseline and Cooperative runs with 12 Request order and Hybrid runs. Demand, network and configuration XML matched byte for byte for each network and seed.
- The table pools vehicle and conflict counts across three seeds. Delay per request includes pending departures and unfinished trips through the end of the run.
- Conflict rates are counts per 1,000 vehicle-km traveled.

| Network | Policy | Pending | Active | Arrivals | Delay (s/request) | SSAM conflicts | Conflict rate |
|---|---|---:|---:|---:|---:|---:|---:|
| Full VA network | Baseline | 5,679 | 24,406 | 21,128 | 757.18 | 53,918 | 185.16 |
| Full VA network | Cooperative | 3,544 | 18,757 | 28,912 | 427.97 | 31,316 | 82.39 |
| Full VA network | Request order | 4,782 | 24,533 | 21,898 | 722.42 | 41,552 | 138.49 |
| Full VA network | Hybrid | 3,171 | 19,057 | 28,985 | 420.71 | 32,275 | 84.62 |
| VA subnetwork | Baseline | 6,645 | 5,120 | 7,717 | 989.39 | 19,574 | 465.88 |
| VA subnetwork | Cooperative | 3,901 | 4,390 | 11,191 | 658.33 | 13,267 | 236.15 |
| VA subnetwork | Request order | 6,026 | 4,511 | 8,945 | 880.23 | 15,008 | 318.50 |
| VA subnetwork | Hybrid | 3,651 | 4,360 | 11,471 | 633.11 | 14,478 | 251.18 |

- **Hybrid had the lowest delay per request. Cooperative had the lowest conflict rate per distance traveled.**
- Relative to Cooperative, Hybrid added 73 arrivals on the full VA network and 280 on the VA subnetwork. Delay fell by 1.70% and 3.83%, while conflict rates rose by 2.72% and 6.37%, mainly from rear-end conflicts.
- The pooled ranking varied by seed. On the full VA network with seed 3, Hybrid delay was 434.91 s versus 416.40 s for Cooperative.
- All 24 runs had 0 SUMO collisions and teleports. From Cooperative to Hybrid, rear-end conflicts within 30 m of 67 changed from 0 to 1 on the full VA network and stayed at 1 on the VA subnetwork. Crossing conflicts at 302 went from 0 to 2 and 0 to 3, respectively.
- Local results report conflict types and emergency braking warnings by seed. SSAM conflicts from simulated trajectories cannot establish changes in real-world crash rates.
- **Concurrent turn grants** are part of Hybrid. At the [single junction, v28 and v37](https://ycanns.github.io/AReBIC/?demo=single_requests&t=80&zoom=3&lang=en) used separate exit lanes, cells and vehicle paths. The old conflict table still held the right turn for 6 s behind the left turn.
- After correction, both received grants at 78.5 s and entered at 79.5 s. Same-lane merges and overlapping paths remain locked.
- VA control groups retain the earlier rule, so the comparison cannot isolate the effect of concurrent turns.

### Run and reproduce Hybrid

- The online Hybrid demo is a **separate 120 s recording** with seed 1 and 50% CVs. Choose a signalized junction to see six reservations and scroll within the table for more.
- Use the [four-policy comparison](https://ycanns.github.io/AReBIC/fourway.html?lang=en) for individual seeds or pooled results from the full experiment.

```sh
python -m arebic --network va --hybrid --duration 120 --penetration 0.5 --replay --output runs/hybrid-demo
```

- [Install the SSAM console](#traffic-safety-analysis) and use fresh paths for the 24 runs on both networks. To verify existing runs, omit `--simulate` and specify all four output roots.
- Each root contains `network/seed-number/policy/`. Set `--workers` to the number of concurrent independent runs. Allow several GB for trajectories and TRJ conversion.

```sh
python -m pip install libsumo==1.29.0
python -m arebic.ssam
LIBSUMO_AS_TRACI=quiet python -m arebic.fourway --simulate --workers 3 \
  --baseline runs/study/base --improved runs/study/coop \
  --requests runs/study/request --hybrid runs/study/hybrid --output runs/study/report
```

- Local `runs/study/report/fourway.csv` contains one row per run. The comparison page reads 24 run rows and 8 pooled rows from `fourway.js`.
- To refresh the page, omit `--simulate` and set `--output docs`. Standalone tables targeting this repository’s `docs/` stay local in `runs/public-tables/`.

## Upstream reservations for individual vehicles

[Single junction](https://ycanns.github.io/AReBIC/?demo=single_requests&lang=en) · [Full VA network](https://ycanns.github.io/AReBIC/?demo=va_requests&junction=busy&lang=en) · [VA subnetwork](https://ycanns.github.io/AReBIC/?demo=district_requests&junction=busy&lang=en) · [Paper and code comparison](MODEL.md#통신-시작과-차량별-예약)

- **AReBIC · Request order** shows individual plans from the start of communication between the on-board unit (OBU) and roadside equipment (RSE). The range follows the 300 ft specification in the [paper](https://doi.org/10.1016/j.ijdrr.2017.09.001).
- All three examples use 100% CVs, seed 1 and 120 s. The archived one-hour comparison appears separately below.
- Turn on **OBU–RSE** to shade eligible approach lanes blue and mark first contact with a light blue line.
- Fit the communication zone to see up to 91.44 m from the stop line. Lane length and connectivity determine actual coverage.
- Each step updates request time, movement, distance, speed, acceleration and planned entry time in the reservation table. Select an ID to follow that vehicle.
- Followers also receive plans in advance. Only the leader can receive an entry grant.
- Track a left or right turn and play the recording to see amber indicators flash.
- Where SUMO recorded no active indicator, the viewer infers signals from actual movement and lane changes. All blinkers in the archived one-hour VA records are estimates.
- Baseline and Cooperative planned upstream only on the final approach lane and omitted measured acceleration from arrival estimates.
- **Request order** uses measured acceleration and extends along one-to-one lane connections. Coverage on v75 at 67 grew from 28.13 m to 91.44 m. Splits and signals still limit some lanes. Designated evacuation routes receive no preference.
- In one-hour runs on both VA networks, Request order had less delay than Baseline and more than Cooperative. The original Cooperative implementation and results remain available.

```sh
python -m arebic --network single --orchestrate --replay --output runs/request-single
python -m arebic --network va --orchestrate --replay --output runs/request-va
python -m arebic --network district --orchestrate --replay --output runs/request-district
```

## Baseline and Cooperative AReBIC

[v76 on the full VA network](https://ycanns.github.io/AReBIC/?demo=va_improved&junction=67&lang=en) · [v76 on the VA subnetwork](https://ycanns.github.io/AReBIC/?demo=district_improved&junction=67&lang=en) · [302 on the full VA network](https://ycanns.github.io/AReBIC/?demo=va_improved&junction=302&lang=en) · [302 on the VA subnetwork](https://ycanns.github.io/AReBIC/?demo=district_improved&junction=302&lang=en)

- **All 18 runs after the correction at 302 had 0 SUMO collisions and teleports.**
- Current Cooperative recorded 0 rear-end conflicts within 30 m of 67 on the full VA network and 1 on the VA subnetwork. Time with at least two consecutive slow vehicles on v76 fell to 0 s on both.
- Delay per request rose 3.9% on the full VA network and 1.5% on the VA subnetwork relative to the previous Cooperative version.
- **Three controllers × two networks × three seeds = 18 runs** on the network corrected at 302, with 100% demand and a 50% CV assignment probability.
- CPU runs with libsumo 1.29.0 started on empty roads and lasted 3,600 s at 0.5 s steps. SSAM 3 thresholds were 1.5 s TTC and 5 s PET.
- Network, demand and SUMO configuration XML matched byte for byte across controllers for each network and seed. Requests and routes also matched the earlier study (`6ce28c4`).

| Version | Control policy |
|---|---|
| Baseline | Junction-level reservations and rear-clearance protection from Baseline AReBIC (`3d177ad`) |
| Previous Cooperative | Space-time reservations, CV approach speed, signal coordination, lane and headway guidance at 67 |
| Current Cooperative | Previous version plus exit space checks per lane on v76 and priority adjustments downstream at 102 |

- Baseline and current Cooperative differ in several features. **Compare the previous and current Cooperative versions to isolate the added v76 control.**
- Both versions assume conventional vehicles also follow lane and headway guidance at 67. Only CVs receive speed targets.
- Tables pool seeds 1, 2 and 3. Means and rates divide the summed numerators by the summed denominators. Maximum counts use the highest of the three runs.
- Select pooled seeds 1–3 in the viewer for these results. The map and vehicle replay use seed 1 only.

### Efficiency and safety

| Metric | Full VA network, Baseline | Previous | Current | VA subnetwork, Baseline | Previous | Current |
|---|---:|---:|---:|---:|---:|---:|
| Departure requests | 51,213 | 51,213 | 51,213 | 19,482 | 19,482 | 19,482 |
| Pending | 5,679 | 3,346 | 3,544 | 6,645 | 3,799 | 3,901 |
| Active at end | 24,406 | 18,487 | 18,757 | 5,120 | 4,398 | 4,390 |
| Arrivals | 21,128 | 29,380 | 28,912 | 7,717 | 11,285 | 11,191 |
| Delay per request (s) | 757.18 | 411.99 | 427.97 | 989.39 | 648.60 | 658.33 |
| Stop rate before signalized entries (%) | 52.39 | 38.26 | 38.31 | 46.97 | 35.44 | 35.37 |
| Distance (vehicle-km) | 291,193.5 | 382,579.4 | 380,115.4 | 42,014.7 | 56,662.0 | 56,181.5 |
| Total SSAM conflicts | 53,918 | 30,866 | 31,316 | 19,574 | 13,776 | 13,267 |
| All per 1,000 vehicle-km | 185.16 | 80.68 | 82.39 | 465.88 | 243.13 | 236.15 |
| Rear-end per 1,000 vehicle-km | 176.01 | 67.68 | 69.96 | 451.87 | 214.18 | 208.18 |
| Crossing per 1,000 vehicle-km | 3.76 | 6.78 | 6.57 | 5.52 | 14.45 | 14.22 |
| Lane-change per 1,000 vehicle-km | 5.39 | 6.22 | 5.85 | 8.50 | 14.49 | 13.74 |
| SUMO collisions | 0 | 0 | 0 | 0 | 0 | 0 |
| Teleports | 0 | 0 | 0 | 0 | 0 | 0 |

- Delay per request includes departure queues, vehicles still awaiting departure and time lost in transit. Arrivals count only trips completed within one hour.
- Conflict rates per 1,000 vehicle-km include distance traveled by unfinished trips. SSAM conflicts are trajectory-based surrogate measures. SUMO records collisions separately.
- **Current Cooperative versus Baseline** increased arrivals by 36.8% on the full VA network and 45.0% on the VA subnetwork. Delay per request fell by 43.5% and 33.5%, respectively.
- Total conflicts per distance fell by 55.5% and 49.3%, mainly from fewer rear-end conflicts. Crossing and lane-change conflict rates rose on both networks.
- **Current versus previous Cooperative** reduced arrivals by 1.6% on the full VA network and 0.8% on the VA subnetwork. Conflicts per distance rose 2.1% on the full VA network and fell 2.9% on the VA subnetwork.
- The previous version performed better on full-network throughput and delay.

### Queues on exit v76 at junction 67

- Link v76 has two lanes and is 28.89 m long. The previous version considered approach queues at 102 but omitted the combined effect of vehicles already cleared toward v76 and slow vehicles still moving.
- Current Cooperative estimates free space by lane from 67 through 101 to 102. It holds new grants on lanes with room for fewer than three vehicles.
- Grants resume when space reaches four vehicles or slow vehicles clear. Downstream control also raises that lane’s priority. See the [spacing and grant rules](MODEL.md#v76-진출-여유와-102번-신호-협력).

| Metric | Full VA network, Baseline | Previous | Current | VA subnetwork, Baseline | Previous | Current |
|---|---:|---:|---:|---:|---:|---:|
| v76 passages | 3,003 | 5,129 | 4,831 | 2,832 | 5,540 | 5,528 |
| Mean passage time (s) | 2.460 | 2.481 | 2.374 | 2.428 | 2.496 | 2.380 |
| Slow queue of 2 or more vehicles (s) | 0.0 | 34.0 | 0.0 | 0.0 | 19.5 | 0.0 |
| Peak slow queue per lane (vehicles) | 0 | 3 | 1 | 0 | 4 | 1 |
| Slow time (vehicle-s) | 0.0 | 132.0 | 5.5 | 0.0 | 64.0 | 27.5 |
| Stopped time (vehicle-s) | 0.0 | 23.5 | 0.0 | 0.0 | 6.5 | 5.5 |
| Insufficient exit space (s) | 0.0 | 0.5 | 0.0 | 0.0 | 0.0 | 0.0 |
| Spillback into junction (s) | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| Rear-end conflicts involving v76 | 1 | 11 | 4 | 0 | 6 | 5 |
| Of these, at 67 within 30 m | 1 | 6 | 0 | 0 | 4 | 1 |
| Entries at 67 | 3,081 | 5,211 | 4,917 | 2,917 | 5,633 | 5,618 |
| Pre-entry stop rate at 67 (%) | 92.15 | 36.52 | 31.40 | 94.82 | 37.78 | 37.77 |
| Approaches still awaiting entry at 67 | 54 | 25 | 25 | 54 | 29 | 26 |
| Entries at 102 | 3,106 | 5,219 | 4,919 | 2,941 | 5,643 | 5,619 |
| Pre-entry stop rate at 102 (%) | 7.89 | 6.48 | 6.81 | 6.77 | 6.24 | 6.53 |
| Rear-end conflicts at 67 within 30 m | 24 | 6 | 0 | 21 | 5 | 1 |
| Per 1,000 entries, rear-end conflicts within 30 m | 7.79 | 1.15 | 0.00 | 7.20 | 0.89 | 0.18 |
| Rear-end conflicts at 67 within 100 m | 4,033 | 103 | 61 | 4,028 | 85 | 95 |

- Slow-queue time requires at least two consecutive vehicles in one lane at up to 1.4 m/s, with net gaps at most 7.26 m. Slow vehicle-seconds include isolated vehicles.
- A rear-end conflict involves v76 if at least one vehicle occupied it at minimum TTC. The 30 m radius uses coordinates at minimum PET.
- At 67, the stop rate divides entries preceded by a speed of 0.1 m/s or less within 30.48 m of the lane end by all actual entries.
- **From previous to current Cooperative**, slow queues on v76 fell from 34 s on the full VA network and 19.5 s on the VA subnetwork to 0 s on both. Individual vehicles still slowed.
- Rear-end conflicts per 1,000 v76 entries fell from 2.14 to 0.83 on the full VA network and 1.08 to 0.90 on the VA subnetwork.
- Baseline carried less traffic on v76 and had no slow queues. Current Cooperative had more v76 rear-end conflicts than Baseline on both networks.
- Relative to the previous version, v76 throughput fell 5.8% on the full VA network and 0.2% on the VA subnetwork. Pre-entry stop rates at 67 fell by 5.12 percentage points on the full network and changed little on the subnetwork.
- At 102, stop rates rose 0.33 and 0.29 percentage points, respectively. At 67 on the subnetwork, rear-end conflicts fell from 5 to 1 within 30 m but rose from 85 to 95 within 100 m.
- All three controllers recorded 0 s of stopped queues spilling into the junction. Shorter queues therefore give no evidence of resolving spillback.

### Collision analysis and corrections at junction 302

- In the previous full VA Cooperative run with seed 3, a stopped vehicle changed internal lanes and sideswiped another vehicle at **1,555 s**. At **2,244 s**, two slow vehicles overlapped while staying in their lanes. Both events involved 344→347 and 349→348.
- The original INP assigned no explicit priority between those paths. The correction kept all five lane connections and SUMO’s rule that 344→347 yields to both through lanes.
- The correction restricted internal lane changes for through traffic, removed the internal waiting point from approach 344 and defined the overlap zone explicitly. See the [source comparison and 12 simultaneous approach tests](VA302.md).

| Metric | Full VA network, Baseline | Previous | Current | VA subnetwork, Baseline | Previous | Current |
|---|---:|---:|---:|---:|---:|---:|
| 349→348 passages | 2,450 | 3,032 | 2,789 | 2,339 | 2,723 | 2,698 |
| 344→347 passages | 377 | 403 | 353 | 425 | 462 | 401 |
| 349→348 internal stop time (vehicle-s) | 873.0 | 457.0 | 732.5 | 379.5 | 410.5 | 423.5 |
| 344→347 internal stop time (vehicle-s) | 560.5 | 293.0 | 730.0 | 242.0 | 736.5 | 708.5 |
| Crossing conflicts within 30 m | 2 | 0 | 0 | 1 | 1 | 0 |
| Collisions within 30 m | 0 | 0 | 0 | 0 | 0 | 0 |

- Passages require continuous observation from the internal lane to the exit road. Exclude vehicles teleported after collisions.
- Sum all vehicle-seconds stopped in the internal lanes. Count crossing conflicts and SUMO collisions within 30 m of the center of 302.
- **To measure network changes**, compare the previous Cooperative version before and after correcting 302. The earlier results use reanalyzed local trajectories and SSAM outputs from `6ce28c4`.
- Full VA network through movements rose from 2,888 to 3,032 and yielding movements from 377 to 403. Internal stop time fell from 2,099.5 to 750.0 vehicle-seconds. Neither collision recurred.
- VA subnetwork through movements rose from 2,478 to 2,723, yielding movements fell from 539 to 462, and internal stop time fell from 1,180 to 1,147 vehicle-seconds.
- Adding v76 control on the corrected network increased combined internal stop time at 302 from 750.0 to 1,462.5 vehicle-seconds on the full VA network. Junction 302 has no direct signal control. Arrival order and queues can change under equal demand.
- From previous to current Cooperative, crossing conflicts within 30 m of 299/300 changed from 2 to 1 on the full VA network and 0 to 2 on the VA subnetwork. All 18 runs recorded 0 SUMO collisions.
- These results cover three seeds. Driver compliance, communication delays, other demand levels and real-world crash reductions remain untested.

### Reproduce Cooperative runs

- After installation and [SSAM console setup](#traffic-safety-analysis), use fresh directories. The first study command runs Baseline and current Cooperative 12 times across the two networks. The next adds six runs of the previous version on the same corrected network.
- Tables stay in `runs/va-meter/` and `runs/va-report/`. Only when refreshing the online viewer and recordings, add `--publish` to the first study command and use `--output docs` in the next.

```sh
python -m pip install libsumo==1.29.0
python -m arebic.ssam
LIBSUMO_AS_TRACI=quiet python -m arebic.upgrade --run-baseline --before runs/va-base --after runs/va-meter --workers 3
LIBSUMO_AS_TRACI=quiet python -m arebic.exits --baseline runs/va-base --previous runs/va-prev --improved runs/va-meter --run-previous --workers 3 --output runs/va-report
```

- For saved results, replace `--run-baseline` with `--analyze-only` and omit `--run-previous`.
- For a single run, append `--improved --guard67 warning` to `--network va --mode arebic` for previous Cooperative or append `--improved` alone for current Cooperative (`queue`). Select the VA subnetwork with `--network district`.
- See the [model description](MODEL.md) and [verification guide](AGENTS.md).

## Installation and first run

- Use Python 3.9 or newer on macOS or Linux. The tested setup used macOS on Apple Silicon, Python 3.9.6 and SUMO 1.29.0.

```sh
git clone https://github.com/ycanns/AReBIC.git
cd AReBIC
python3 -m venv .venv
. .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m arebic --duration 120 --seed 1 --replay --output runs/demo
```

- If the repository and virtual environment already exist, run `.venv/bin/python -m arebic --replay --output runs/demo` at the project root.
- The packages include SUMO and netconvert. If no compatible package exists, follow the [SUMO installation guide](https://sumo.dlr.de/docs/Installing/index.html) for 1.29.0, add `sumo` and `netconvert` to PATH, then install matching versions of `traci` and `sumolib`. TraCI uses a local socket.
- Open `runs/demo/replay.json` in the [web viewer](https://ycanns.github.io/AReBIC/?lang=en) or local `docs/index.html` using the replay file control. The file stays in your browser.
- To watch live, run the next command in a graphical environment.

```sh
python -m arebic --gui --duration 300 --penetration 0.5 --scale 0.4 --output runs/gui
```

- Opening `scenario.sumocfg` alone runs SUMO’s built-in fixed signals. Start AReBIC with `python -m arebic` for Python control at every step.

## Experiment settings

| Option | Default | Meaning |
|---|---:|---|
| `--mode` | `arebic` | Single-junction default. VA defaults to `fixed`. Use `--mode arebic` for reservations |
| `--orchestrate` | Off | Request order uses observed acceleration on CPU across all networks. Baseline and Cooperative remain separate |
| `--hybrid` | Off | VA Hybrid combines upstream vehicle requests, space-time reservations, coordination with neighboring junctions and simultaneous grants for separated turns. CPU only |
| `--improved` | Off | VA Cooperative. Incompatible with fixed signals, optimized signals and Metal |
| `--duration` | 120 | Integer seconds. The original experiment ran for 3,610 s |
| `--step` | 0.5 | Sampling interval of 0.1, 0.2, 0.5 or 1.0 s |
| `--seed` | 1 | Random seed for demand generation and SUMO |
| `--scale` | 1 | OD demand multiplier. For example, 0.4 gives 40% |
| `--penetration` | 1 | CV assignment probability from 0 to 1 |
| `--output` | `runs/<mode>` | Output directory. VA uses the network name. Use a separate path for each experiment |
| `--gui`, `--replay` | Off | Open the SUMO GUI or save a web replay |

- Even with `--penetration 0`, AReBIC observes every vehicle’s position and destination and controls entry with virtual signals. Conventional vehicles receive no speed commands.
- The separate `--mode fixed` control disables both entry reservations and speed commands.

## Select a network

| `--network` | Network | SUMO road segments | Signalized junctions | Control options |
|---|---|---:|---:|---|
| `single` | Single junction | 8 | 1 | AReBIC or 4-phase fixed signals |
| `va` | Full VA network, about 30 × 16 km | 678 | 51 | Lane-based fixed signals, optimized signals or AReBIC |
| `district` | VA subnetwork covering the dense northwest area and its access roads | 120 | 11 | Lane-based fixed signals, optimized signals or AReBIC |

```sh
python -m arebic --network va --duration 120 --scale 1 --penetration 0.5 --safety --replay --output runs/va-demo
python -m arebic --network district --duration 120 --scale 1 --penetration 0.5 --safety --replay --output runs/district-demo
```

- Both VA networks use directional links and lane connections from `va_area.inp` and first-hour trips among 57 zones from `1.fma`.
- Before scaling, the full VA network has 17,071 requests per hour and the VA subnetwork has 6,494. Demand occurs only in the first hour.
- Cycle lengths, driver behavior and routing are SUMO assumptions. The single-junction four-phase search is separate from VA’s lane-based search. See [conversion and limitations](MODEL.md#va-도로망-변환).

## Fixed signals, optimized signals and Baseline AReBIC

- These runs use `b75ff4d` **before restoration at 299 and 300**. A direct comparison with the restored network above would combine network and controller changes.

[Compare the full VA network](https://ycanns.github.io/AReBIC/?demo=va_archive&lang=en) · [Compare the VA subnetwork](https://ycanns.github.io/AReBIC/?demo=district_archive&lang=en)

- Runs used 100% demand for **one hour per seed**. The viewer opens at 30 minutes with seed 1 and 0.5 s sampling.
- Switch among fixed signals, optimized signals and the archived Baseline while keeping map position and time. Pooling seeds 1–3 changes only the comparison table.
- On the full VA network, the collision control jumps to 3 seconds before a recorded SUMO collision.

| Control policy | Operation at VA signalized junctions |
|---|---|
| Fixed signals | Each approach lane receives 12 s green, 3 s yellow and 3 s all-red. |
| Optimized signals | Test six uniform or demand-proportional plans with mean greens of 8, 12 or 16 s. Choose the minimum total delay among plans with no collisions or teleports. Add eight demand-proportional options only for seeds where all six fail. |
| AReBIC | Each junction independently reserves cells by route, checks exit capacity and grants entry to lane leaders. Only CVs receive speed commands. |

- All three policies share the seed, demand multiplier, CV penetration, requested departure times and routes for each network. Check demand XML bytes and SHA-256 each run.
- Congestion can change actual entry lanes and departure times. Search and evaluation use the same sample. All unsignalized junctions use the same SUMO priority rules.

### Results for three seeds

- Seeds 1–3 each started on empty roads and ran for 3,600 s with 50% CV assignment probability and a 0.5 s sampling interval.
- Per seed, the full VA network had 17,071 requests and the VA subnetwork 6,494. The counts below sum all three runs.

| Network | Policy | Requests | Pending | Active | Arrivals | Delay per request (s) | SSAM conflicts | Conflicts per 1,000 vehicle-km | SUMO collisions | Teleports |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Full VA network | Fixed signals | 51,213 | 12,070 | 24,797 | 14,346 | 1,060.15 | 66,812 | 279.22 | 7 | 7 |
| Full VA network | Optimized signals | 51,213 | 10,169 | 24,143 | 16,901 | 959.07 | 74,363 | 282.29 | 0 | 0 |
| Full VA network | AReBIC | 51,213 | 5,580 | 24,410 | 21,223 | 746.29 | 53,687 | 182.62 | 2 | 2 |
| VA subnetwork | Fixed signals | 19,482 | 9,795 | 5,353 | 4,334 | 1,344.25 | 16,249 | 609.77 | 0 | 0 |
| VA subnetwork | Optimized signals | 19,482 | 7,104 | 4,808 | 7,570 | 1,033.55 | 22,658 | 539.44 | 0 | 0 |
| VA subnetwork | AReBIC | 19,482 | 6,590 | 5,011 | 7,881 | 979.59 | 19,757 | 463.06 | 0 | 0 |

- **Full VA network** Baseline reduced delay per request by 29.6% versus fixed and 22.2% versus optimized signals. SSAM conflicts per distance fell by 34.6% and 35.3%, respectively.
- Baseline recorded 15.75 crossing conflicts per 1,000 vehicle-km versus 7.22 with fixed and 7.39 with optimized signals. Only optimized signals had no SUMO collisions.
- **VA subnetwork** geometry stayed unchanged. After checking demand and road files, the study reused fixed and optimized results and reran Baseline with the updated shared controller.
- Baseline reduced delay per request by 5.2% and conflicts per distance by 14.2% relative to optimized signals.
- **Selected full VA network plans** by seed were demand-proportional 12 s, demand-proportional 15 s and uniform 16 s. Only seed 2 had collisions in every initial candidate, triggering extra demand-proportional tests at 6, 7, 9, 10, 11, 13, 14 and 15 s.
- All three VA subnetwork seeds selected demand-proportional 16 s. Reusing demand for search and evaluation limits independent validation.
- **Earlier signal plan check** reran the demand-proportional 8 s plan under matching demand on the corrected full VA network. There were 15,287 arrivals, 1,034.67 s delay per request and 315.88 conflicts per 1,000 vehicle-km.
- One collision each in seeds 2 and 3 disqualified the plan. In seed 3, the same pair collided 2.5 s apart in the search and SSAM rerun, with 5,108 and 5,095 arrivals.
- Another SSAM run reproduced 5,095 arrivals and the conflict records. This check is excluded from the table.
- Total delay adds departure waiting to SUMO time loss. Pending requests accrue delay from the requested departure until the run ends.
- Divide delay by all requests and conflicts by total distance, including unfinished trips.
- Many vehicles were still waiting or traveling after 1 hour. These observations cannot establish final travel times for all vehicles or real-world crash risk.

### Collisions and network corrections

- See the [comparison with original connections and yield rules](MODEL.md#va-도로망-변환) for the rationale. Pre-correction values come from SUMO collision logs and per-seed results at `cda536a`.
- The three unsignalized junctions use SUMO priority rules. All policies received the same corrections while retaining collision detection and teleport settings.

| Junction | AReBIC collisions before correction | Cause and correction |
|---|---:|---|
| [32](https://ycanns.github.io/AReBIC/?demo=va_archive&junction=32&lang=en) | 2 | Converted paths marked as parallel branches overlapped. The outer branch moved two lane widths (7 m) to the right. |
| [82](https://ycanns.github.io/AReBIC/?demo=va_archive&junction=82&lang=en) | 6 | An internal lane change just before the split caused stopped vehicles to overlap. Rightward lane changes by passenger cars were blocked on that internal connector only. |
| [335](https://ycanns.github.io/AReBIC/?demo=va_archive&junction=335&lang=en) | 5 | Internal waiting space of 5.99 m fell short of the 7.26 m needed for a vehicle and gap. Both turns must now yield before entry. |

- After correction, all 9 full VA network runs recorded 0 collisions at these three locations.
- With Baseline and seed 1, internal lane changes at split 269 caused sideswipes with the same vehicle at 2,987 s and 2,992.5 s.
- Fixed signals still had one collision each at 132 and 133, four at 241 and one on approach `v251_0`.
- After correction, Baseline arrivals rose from 18,983 to 21,223, delay per request fell from 829.64 to 746.29 s and collisions fell from 13 to 2.
- Conflicts per distance **rose 10.4%**, from 165.40 to 182.62. Rear-end conflicts rose from 140.18 to 161.89 and crossing conflicts fell from 20.20 to 15.75. These effects combine network and controller changes.

### Does Baseline AReBIC require every vehicle to stop?

- AReBIC does not require every vehicle to stop. Sample every 0.5 s within the last 30.48 m of the approach lane until entry. Count a stop if any sample is at or below 0.1 m/s.
- Count each junction entry separately, including repeat entries by one vehicle. Exclude approaches still awaiting entry at the end.

| Full VA network · seeds 1–3 | Entries | Entries after stopping | Nonstop entries | Stop rate | Still in zone without entry |
|---|---:|---:|---:|---:|---:|
| Fixed signals | 76,513 | 59,167 | 17,346 | 77.3% | 2,391 |
| Optimized signals | 89,516 | 56,608 | 32,908 | 63.2% | 2,408 |
| AReBIC | 110,980 | 57,783 | 53,197 | 52.1% | 1,599 |

- At [228](https://ycanns.github.io/AReBIC/?demo=va_archive&junction=228&lang=en) and [229](https://ycanns.github.io/AReBIC/?demo=va_archive&junction=229&lang=en), two grants into a full 11.4 m link each blocked the exit of vehicles already inside.
- In seed 1, grants stopped at 855.5 s and 863 s. With road corrections alone, they stopped at 870 s and 889 s.
- Checking exit space and restoring the queue position of vehicles stopped before entry allowed entries at both sites within the final 4 s of all three seeds. Total entries rose from 241 to 2,024 and from 457 to 2,990.
- At [67](https://ycanns.github.io/AReBIC/?demo=va_archive&junction=67&lang=en), 2,771 of 3,042 entries involved stops. The rate rose from 59.6% to 91.1%. For seed 1, median time from detection at 30.48 m to first grant rose from 11 to 49 s.
- Queues and waiting for the rear of conflicting vehicles to clear contributed. The full VA network Baseline stop rate rose from 47.9% to 52.1%. Clearing persistent queues locally does not guarantee uninterrupted passage elsewhere.

### Reproduce the one-hour study

- Use revision `b75ff4d` to reproduce the archive. Current code runs a new three-policy study on the restored network. The online archive retains the earlier network.
- [Install the SSAM console](#traffic-safety-analysis) and reserve fresh output directories with tens of GB free.
- Match the published search and evaluation environment with CPU and [libsumo](https://sumo.dlr.de/docs/Libsumo.html) 1.29.0. Standard TraCI socket runs can differ.
- The optional `python -m arebic.ssam` build uses C++14, Expat and zlib to speed up compressed FCD conversion. Without it, conversion runs in Python.

```sh
python -m pip install libsumo==1.29.0
python -m arebic.ssam
LIBSUMO_AS_TRACI=quiet python -m arebic --network va --compare --replications 3 --ssam-only --workers 4 --duration 3600 --scale 1 --penetration 0.5 --output runs/hour/va
LIBSUMO_AS_TRACI=quiet python -m arebic --network district --compare --replications 3 --ssam-only --workers 4 --duration 3600 --scale 1 --penetration 0.5 --output runs/hour/district

```

- Each network’s `comparison.csv` lists 9 runs. The `pooled` field in `comparison.json` holds weighted totals. Each seed’s `search/optimization.csv` lists 6 initial candidates and 8 additional candidates when needed.
- Only for a separate three-policy release, run `python -m arebic.hourly --root runs/hour` to update `docs/hour.js` and trajectories. Match the viewer description to the published network version.
- For a quick test, use one network, omit `--replications 3`, set `--duration 120 --replay` and choose a separate output folder.
- Open `comparison.replay.json` to compare all three policies. Use minute-based replay for long runs to avoid large single JSON files.

### Update the one-hour viewer

- New `--replay` files include traffic volumes, lane lengths and origin and destination counts. When replacing a one-hour replay, update volumes, vehicle events and OD demand for that run in order.
- Set `--archive` to the three-policy study root and `--baseline` and `--improved` to the corresponding restored-network runs. Omit an unchanged study only when all 60 minute-file hashes match.

```sh
python -m arebic.traffic --archive runs/hour --baseline runs/va-base --improved runs/va-meter --workers 3
python -m arebic.vehicle_events --archive runs/hour --baseline runs/va-base --improved runs/va-meter --workers 3
python -m arebic.endpoints --archive runs/hour --baseline runs/va-base --improved runs/va-meter
python -m arebic.examples --assets-only
```

- Volume uses `fcd.xml.gz` and the network. Vehicle events come from the AReBIC controller’s `events.csv` or FCD lane transitions for fixed and optimized signals.
- OD counts use local demand and network XML, `all_tripinfo.xml` and `tripinfo.xml`. Verify departures and arrivals against every replay frame.

## Multicore and GPU runs

```sh
python -m arebic --seed 1 --replications 8 --workers 4 --duration 120 --output runs/seeds
python -m arebic --threads 2 --duration 120 --output runs/threads
python -m arebic --gpu --duration 120 --ssam --replay --output runs/metal
```

- Use `--workers` for independent runs. The first command runs seeds 1–8 in up to four processes and creates a `seed-number/` directory for each, plus `batch.csv` and `batch.json`.
- Without a replication count, the number of runs equals the worker count. During optimization each worker tests a separate plan. Always choose a fresh output path.
- `--threads` enables [experimental parallelism inside SUMO](https://sumo.dlr.de/docs/FAQ.html#can_sumo_be_run_in_parallel_on_multiple_cores_or_computers) and defaults to 1. Budget for workers multiplied by threads, storage and memory. Parallelism may slow down a short single run.
- `--gpu` and `--backend metal` are equivalent. They require an Apple Silicon Mac and Xcode Command Line Tools. Metal initialization failures raise an error.
- Each step, the GPU computes **AReBIC lane and cell reservation times**. The CPU handles SUMO movement, entry grant checks and SSAM analysis.
- VA supports `--mode arebic --gpu`. With `--compare --gpu`, only AReBIC uses Metal. Install SSAM as described below or omit `--ssam` in the GPU example.
- On Apple M6, CPU and Metal produced byte-identical `events.csv` files in a 3,610 s run. There were 7,183 GPU calls and 1,005,349 vehicle requests including recalculations.
- `summary.json` records device and execution counts. Performance depends on hardware and demand.

## Traffic safety analysis

- `--safety` enables [SUMO SSM](https://sumo.dlr.de/docs/Simulation/Output/SSM_Device.html) and writes `ssm.xml` and `ssm.csv`.
- `--ssam` enables SSM and analyzes the same trajectories separately with the [U.S. DOT SSAM 3](https://github.com/usdot-jpo-codehub/SSAM) C++ console. On macOS, install a C++14 compiler and curl, then run these commands once.

```sh
python -m arebic.build_ssam
python -m arebic --duration 120 --step 0.1 --ssam --replay --output runs/safety
```

- Long VA runs use `--ssam-only` to save memory, with 1.5 s TTC and 5 s PET thresholds. SSM-only fields remain blank. SUMO continues recording collisions and teleports.
- VA runs lasting at least 3,600 s save `fcd.xml.gz`. After successful analysis, the program removes the reproducible `vehicles.trj` and keeps `vehicles.ids.json`, compressed trajectories and SSAM results.
- The builder verifies the official `SSAMDLL.zip` SHA-256, excludes Windows DLL declarations and builds `build/arebic-ssam` locally. The distribution excludes original SSAM sources and binaries.
- Use `--archive /path/to/SSAMDLL.zip` for a local archive or set `SSAM_BIN` to an absolute path to a compatible console. See the [source repository](https://github.com/usdot-jpo-codehub/SSAM) for terms of use and distribution.

| Output | Interpretation |
|---|---|
| `ssm.csv` | Conflicts after merging overlapping observations by vehicle pair, minimum TTC and PET, and maximum required deceleration (DRAC) |
| `fcd.xml`, `vehicles.trj`, `vehicles.ids.json` | SUMO trajectories, binary SSAM 3.0 trajectories and mapping of original vehicle and road IDs |
| `ssam.csv`, `ssam.log` | Official console conflict list and run log. The console omits the CSV if it finds no conflicts |
| `summary.json`, `replay.json` | Separate counts and minima for each tool. With `--replay`, each SSAM event also records location, time and vehicle pair |

- Time to collision (TTC) assumes continued current motion. Post-encroachment time (PET) measures the interval from one vehicle leaving a conflict area to another entering it.
- **Keep conflict and crash counts separate.** SSM and SSAM use different rules, so do not add their counts. Match sampling intervals and volumes for comparisons. Missing samples yield `null`.
- If `ssm_geometry_warning` is true, SUMO could not compute SSM at some crossing points. Review `sumo.log` and, for VA, `netconvert.log`.

## McT7F9 timings and SUMO optimization at a single junction

```sh
python -m arebic --optimize --cycles 68,78,88 --workers 4 --ssam --replay --output runs/search
python -m arebic --greens 25,35,55,35 --duration 600 --optimize --cycles 120,150,170 --workers 4 --ssam --output runs/comparison
```

- The first command uses the default 78 s reference plan. The second reproduces the separate 600 s online experiment using greens from the 170 s McT7F9 plan.
- Before installing SSAM, omit `--ssam` to run SUMO SSM for every candidate.
- To import a four-phase fixed-time TRANSYT-7F 9.x plan, substitute the path to your local source file.

```sh
python -m arebic --transyt "/path/to/T7F_real.zip" --node 1 --phase-order 1,2,3,4 --duration 600 --optimize --cycles 120,150,170 --workers 4 --ssam --output runs/mct
```

- `.TIN` provides cycle bounds and minimum phase durations. `.TOF` supplies cycle length and phase splits from the results table.
- A ZIP uses a single TOF first, falling back to a single TIN. Specify TIN directly to import minimum durations.
- Set `--phase-order` to the **original phase numbers** for north–south left, north–south through, east–west left and east–west through. Check the directional mapping of the default 1,2,3,4.
- Each split reserves 3 s yellow and 2 s all-red, with at least 5 s of green. The port excludes the Windows TRANSYT executable, network, offsets and internal optimization algorithm.
- Compare the initial plan, proportional splits by cycle and candidates shifting up to 3 s of green at the best cycle, all under identical demand.
- Exclude plans with collisions or teleports and minimize **total elapsed time** from request to arrival or simulation end, including pending and unfinished trips. The search has no guarantee of global optimality.
- `optimization.csv` and `optimization.json` record all candidates and ranks. With `--ssam`, every candidate is analyzed and `pareto_candidates` lists plans where improving time or conflict count would worsen the other measure.
- `--replay` or `--ssam` reruns the winner and saves `winner/replay.json`.
- The run used seed 1, 600 s, 0.5 s steps and 730 requests. The table shows 3 of 15 candidates.

| Candidate | Cycle | Green per phase (s) | Total elapsed time (vehicle-s) | Arrivals | SSAM conflicts |
|---|---:|---|---:|---:|---:|
| 1 · Imported plan | 170 s | 25 / 35 / 55 / 35 | 114,310.344 | 383 | 336 |
| 5 | 120 s | 14 / 23 / 40 / 23 | 101,868.344 | 421 | 346 |
| 7 · Shortest time | 120 s | 20 / 20 / 37 / 23 | 97,916.344 | 433 | 384 |

- The shortest-time plan had more SSAM conflicts. These raw counts lack distance or volume adjustment and cannot establish real-world safety or rankings under other seeds.

## Three policies with identical demand at a single junction

```sh
export LIBSUMO_AS_TRACI=quiet
python -m arebic --duration 3610 --seed 1 --output runs/full
python -m arebic --duration 3610 --seed 1 --orchestrate --output runs/full-requests
python -m arebic --duration 3610 --seed 1 --mode fixed --output runs/full-fixed
cmp runs/full/demand.rou.xml runs/full-fixed/demand.rou.xml
cmp runs/full/demand.rou.xml runs/full-requests/demand.rou.xml
```

- **Single-seed validation** after the concurrent-turn correction used libsumo 1.29.0 for 3,610 s.
- All three policies had byte-identical demand XML and 0 collisions or teleports. This long single-junction test omitted SSAM.

| Policy | Requests | Pending | Active at end | Arrivals | Mean travel time of completed trips | Mean waiting time |
|---|---:|---:|---:|---:|---:|---:|
| AReBIC · CV 100% | 4,466 | 1,391 | 481 | 2,594 | 509.6 s | 263.6 s |
| Request order · CV 100% | 4,466 | 2,403 | 488 | 1,575 | 815.4 s | 470.1 s |
| Fixed signals | 4,466 | 615 | 363 | 3,488 | 271.7 s | 139.5 s |

- The ported AReBIC had lower throughput under these conditions. It blocks conflicting movements until the preceding vehicle’s rear clears the junction. Numerical equivalence to the source and real-world safety remain unverified.
- Travel and waiting times cover **completed trips only**. Pre-departure delay is separate. Policy comparisons should include unfinished trips across several seeds and demand levels.

## Output files

- The files below are local run outputs. The public viewer loads data needed for replay and comparison in the browser. Standalone results and original logs stay local.

| File | Contents |
|---|---|
| `summary.json` | Run settings, SUMO version, vehicle and command counts, collisions, teleports, totals and means. VA adds the demand fingerprint, delay and distance through the end of the run |
| `events.csv` | Per-vehicle checkpoint, grant and advice events and predicted entry times. `cap_m_s` records the target speed actually sent |
| `all_tripinfo.xml` | Final records for every departed vehicle in VA. Negative `arrival` indicates an unfinished trip |
| `tripinfo.xml`, `collisions.xml` | SUMO trip completions and collision events |
| `network.net.xml`, `demand.rou.xml`, `scenario.sumocfg` | Generated network, vehicle demand and run configuration |
| `replay.json` | Only with `--replay`. Recommended for short runs because long runs create large files |

## Verification and extensions

```sh
python -m arebic.build_ssam
python -m unittest discover -v
node tests/check_stream.js
node tests/check_indicators.js
node tests/check_od.js
python -m arebic.examples
```

- Tests cover the original grid, lane connections, demand conservation, reservation timing and live TraCI and SSAM integration. Unavailable Metal or SSAM integration tests are skipped.
- Node.js checks hashes and decoding of 600 minute-long replay files.
- The last command uses SSAM to rebuild 5 single-junction demos, 3 Request order runs, 2 Hybrid runs and the 600 s signal comparison.
- For the 4 restored VA examples, [reproduce Cooperative runs](#reproduce-cooperative-runs). For the 6 archived examples, [reproduce the one-hour study](#reproduce-the-one-hour-study). GitHub Pages publishes `/docs` from `main`.
- Bus priority requires further implementation. [MODEL.md](MODEL.md) documents source file mappings, time and unit corrections, lane choice probabilities and cycle assumptions.
- For integration, see [SUMO documentation](https://sumo.dlr.de/docs/index.html) and the [Python TraCI guide](https://sumo.dlr.de/docs/TraCI/Interfacing_TraCI_from_Python.html).

### Recheck request order and communication coverage

- Run the commands below after the one-hour Baseline and Cooperative studies on the network corrected at 302. Compare input XML, checkpoints, grants and speed commands across all three policies.
- This long Request order check omits SSAM analysis.

```sh
LIBSUMO_AS_TRACI=quiet python -m arebic --network va --orchestrate --duration 3600 --penetration 0.5 --replications 3 --workers 3 --output runs/requests/va
LIBSUMO_AS_TRACI=quiet python -m arebic --network district --orchestrate --duration 3600 --penetration 0.5 --replications 3 --workers 3 --output runs/requests/district
python -m arebic.request_audit --baseline runs/va-base --improved runs/va-meter --requests runs/requests --output runs/requests.csv
```

- Indicator estimates for one-hour public replays require the corresponding FCD and network.
- To update a single study, specify only that path. Other replays retain existing indicators when their hashes match.

```sh
python -m arebic.indicators --archive runs/hour --baseline runs/va-base --improved runs/va-meter --workers 3
python -m arebic.examples --assets-only
node tests/check_indicators.js
```
