# SUMO + AReBIC

[**주행 기록 비교하기**](https://ycanns.github.io/AReBIC/?demo=va_arebic) · [**VA 부분망 비교**](https://ycanns.github.io/AReBIC/?demo=district_arebic) · [모형과 MATLAB 이식 내역](MODEL.md) · [개발 지침](AGENTS.md)

AReBIC 단일 교차로와 VA 도로망의 교통·안전 실험을 **Python과 Eclipse SUMO**로 실행한다. 차량이 교차로에 접근하면 위치와 목적지에 따라 상충 지점의 점유 시간을 예측하고 커넥티드 차량(CV)의 속도와 차로별 진입 순서를 조정한다. 단일 교차로는 36개 이동을 다루며, VA 전체망은 51개 신호 교차로에서 756개 이동을 제어한다. MATLAB, VISSIM, 원본 연구 폴더 없이 실행할 수 있다.

**[웹 뷰어 열기](https://ycanns.github.io/AReBIC/)** — 단일 교차로, VA 전체망, VA 부분망을 전환하고 단일 교차로에서 CV 보급률 100%, 50%, 0%와 두 고정 신호안을 비교할 수 있다. VA 전체망과 부분망에서는 같은 교통수요로 고정 신호·최적화 신호·기존 및 개선 AReBIC의 지체와 안전지표를 비교한다. **상충 위치 보기**로 관심 사건의 시각과 위치를 찾는다. 웹은 실제 SUMO 주행 기록을 재생한다. 새로운 수요와 시드로 실험하려면 아래 명령으로 로컬에서 실행한다.

**67번 교차로 확대** · [개선형으로 보기](https://ycanns.github.io/AReBIC/?demo=va_improved&junction=67) · [VA 전체망에서 보기](https://ycanns.github.io/AReBIC/?demo=va_arebic&junction=67) · [VA 부분망에서 보기](https://ycanns.github.io/AReBIC/?demo=district_arebic&junction=67)

재생을 누르고 차량을 클릭하면 해당 차량의 ID와 속도를 보면서 이동을 따라간다. **교차로 확대** 목록이나 지도에서 파란 원을 누르면 신호 교차로의 진입 전 정지율이 나온다. 보라색 마름모는 수정한 우선통행 교차로다. [32번](https://ycanns.github.io/AReBIC/?demo=va_arebic&junction=32) · [82번](https://ycanns.github.io/AReBIC/?demo=va_arebic&junction=82) · [335번](https://ycanns.github.io/AReBIC/?demo=va_arebic&junction=335)에서 **수정 전 충돌 장면 보기**를 펼치면 이전 8초간의 차량 움직임을 따로 재생할 수 있다. **차량 많은 곳**은 현재 시각에 반경 75 m 안의 차량이 가장 많은 신호 교차로를 찾는다. 휠·핀치·+/−로 배율을 바꾸고 지도를 드래그할 수 있다. 주행 기록은 1분 단위로 불러오며 최신 브라우저에서 재생한다.

## 기존 AReBIC과 개선 AReBIC 비교

[**67번에서 기존·개선형 전환**](https://ycanns.github.io/AReBIC/?demo=va_improved&junction=67) · [부분망 67번](https://ycanns.github.io/AReBIC/?demo=district_improved&junction=67) · 시드별 지표 · 교차로별 정지 · 개선형 충돌 기록

기존 AReBIC은 [3d177ad](https://github.com/ycanns/AReBIC/tree/3d177ad)에서 짧은 진출 도로의 교착 문제를 보정한 버전이다. 그때 보존한 전체망과 부분망의 시드별 실제 기록을 기준으로 사용했다. 개선형은 세 기능을 함께 적용했다.

- **시공간 예약**은 같은 방향의 차량을 최대 16초간 우선 처리한다. 실제 차로별 선두를 후속 차량보다 먼저 예약하고, 상충 셀의 점유 시각과 실제 차량 후미를 모두 확인한다.
- **접근 속도 제어**는 예약 시각과 앞차 간격으로 CV의 목표 속도를 계산하고 한 번에 바꾸는 폭을 제한한다.
- **인접 교차로 협력**은 연결 도로의 길이와 하류 대기열에 따라 진입 순서를 조정한다. 67번과 102번을 포함해 두 망의 모든 신호에 같은 규칙을 적용했다.

각 망에서 시드 1~3, 원본 수요 100%, CV 배정 확률 50%, 빈 도로에서 3,600초, 0.5초 간격으로 실행했다. 시드별로 두 방식의 도로망·수요·실행 설정 XML이 바이트 단위로 일치한다. CPU와 libsumo 1.29.0을 사용했다. SSAM 3 분석 기준은 TTC 1.5초, PET 5초다. 표는 세 시드의 합계이며 비율은 합계로 계산했다. 뷰어는 시드 1의 차량을 재생한다. **시드 1~3 · 합산**을 선택하면 비교표가 아래 수치로 바뀐다.

### 67번 교차로

| 지표 | 전체망 기존 | 전체망 개선 | 부분망 기존 | 부분망 개선 |
|---|---:|---:|---:|---:|
| 진입 | 3,042 | 5,464 | 3,056 | 5,784 |
| 정지 후 진입 | 2,771 | 2,236 | 2,958 | 2,806 |
| 무정지 진입 | 271 | 3,228 | 98 | 2,978 |
| 진입 전 정지율 | 91.09% | 40.92% | 96.79% | 48.51% |
| 종료 시 접근 구역에 남은 차량 | 59 | 26 | 54 | 27 |
| 반경 100 m 추돌형 상충 | 4,060 | 265 | 4,226 | 407 |
| 진입 1,000회당 추돌형 상충 | 1,334.65 | 48.50 | 1,382.85 | 70.37 |
| 반경 50 m 추돌형 상충 | 3,376 | 202 | 3,561 | 284 |
| 반경 30 m 추돌형 상충 | 29 | 71 | 22 | 65 |
| 반경 100 m 급감속 동반 추돌형 | 21 | 16 | 18 | 18 |
| 반경 100 m TTC 0.5초 미만 추돌형 | 0 | 2 | 0 | 0 |

전체망의 각 시드에서 정지율은 93.1→41.9%, 89.8→39.6%, 90.2→41.2%로 낮아졌다. 정지율은 진입 차로 끝 30.48 m 안에서 진입 직전까지 한 번이라도 0.1 m/s 이하로 관측된 비율이다. 진입하지 못한 차량은 별도 표시했다. 추돌형 상충은 SSAM 최소 PET 좌표를 기준으로 집계한다. 반경 100 m에는 인접 도로도 들어가며 같은 차량 쌍에서 여러 사건이 발생할 수 있다.

**중심부에는 다른 양상이 남았다.** 전체망에서 저속 추종 상충(MaxS 4 m/s 미만)은 3,554건에서 47건으로 줄었으나 반경 30 m의 추돌형은 늘었다. 개선형의 TTC 0.4초 두 사건은 시드 2의 1,146.5초(v75)와 시드 3의 3,526.5초(v45)에 발생했다. 두 사례 모두 인접 차로의 한 차량이 4.5 m/s²로 감속한 뒤 차로를 바꿨다. 해당 시점 전후 2초의 속도·차로·좌표는 SUMO 원시 시각을 사용한다. 급감속 기준은 MaxD가 −4 m/s² 미만인 경우다.

### 도로망 전체의 효율과 안전

| 지표 | 전체망 기존 | 전체망 개선 | 부분망 기존 | 부분망 개선 |
|---|---:|---:|---:|---:|
| 출발 요청 | 51,213 | 51,213 | 19,482 | 19,482 |
| 미출발 | 5,580 | 3,511 | 6,590 | 3,981 |
| 종료 시 운행 중 | 24,410 | 18,037 | 5,011 | 4,007 |
| 도착 | 21,223 | 29,665 | 7,881 | 11,494 |
| 요청당 지체(초) | 746.29 | 392.61 | 979.59 | 625.22 |
| 신호 진입 전 정지율 | 52.07% | 38.18% | 46.63% | 36.09% |
| SSAM 상충 합계 | 53,687 | 31,590 | 19,757 | 14,505 |
| 1,000대·km당 전체 상충 | 182.62 | 82.51 | 463.06 | 256.14 |
| 1,000대·km당 추돌형 | 161.89 | 57.95 | 411.92 | 155.49 |
| 1,000대·km당 교차형 | 15.75 | 18.63 | 43.15 | 87.78 |
| 1,000대·km당 차로변경형 | 4.98 | 5.93 | 7.99 | 12.87 |
| SUMO 충돌 / 강제 이동 | 2 / 2 | 0 / 0 | 0 / 0 | 0 / 0 |

전체망에서 도착 대수는 39.8% 증가하고 요청당 지체는 47.4% 감소했다. 이 지체에는 미출발 차량의 출발 대기와 미도착 차량의 시간 손실도 포함한다. 교차형과 차로변경형 상충률은 두 망 모두 높아졌다. 특히 299번 반경 30 m의 교차형 상충은 전체망 3,516→4,508건, 부분망 1,569→4,093건이었다. 원본의 상충 구역이 SUMO에서 299번과 300번으로 분리되어 두 경로의 상호 양보가 누락됐다. 동일 조건을 유지하기 위해 양쪽에서 그 구간을 유지하고 모든 상충을 집계했다. [모형의 가정과 해석 범위](MODEL.md#개선형-arebic의-예약과-협력-제어)를 참고한다.

### 개선형 재현

설치 후 [SSAM 콘솔](#교통안전-분석)과 libsumo 1.29.0을 준비한다. 기존 실험이 없어도 다음 명령으로 두 방식만 새 폴더에 재현할 수 있다.

```sh
python -m pip install libsumo==1.29.0
python -m arebic.ssam
LIBSUMO_AS_TRACI=quiet python -m arebic.upgrade --run-baseline --before runs/original --after runs/coop --workers 3
```

`runs/coop/paired.csv`, `paired.json`, `paired-stops.csv`에 결과가 저장된다. 이미 실행한 폴더에서 통계만 다시 생성하려면 `--run-baseline`을 `--analyze-only`로 바꾼다. 짧은 단일 실행은 `python -m arebic --network va --mode arebic --improved --penetration 0.5 --duration 120 --ssam --replay --output runs/improved-120`으로 확인한다. 개선형은 CPU 전용이다. 기존 AReBIC의 Metal 실행은 유지된다.

## 설치와 첫 실행

macOS 또는 Linux에서 Python 3.9 이상을 사용한다. macOS Apple Silicon의 Python 3.9.6, SUMO 1.29.0에서 검증했다.

```sh
git clone https://github.com/ycanns/AReBIC.git
cd AReBIC
python3 -m venv .venv
. .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m arebic --duration 120 --seed 1 --replay --output runs/demo
```

이미 저장소와 가상환경이 있다면 프로젝트 폴더에서 `.venv/bin/python -m arebic --replay --output runs/demo`만 실행해도 된다. 설치 패키지에 SUMO와 netconvert가 포함된다. 플랫폼에 맞는 패키지가 없으면 [SUMO 설치 안내](https://sumo.dlr.de/docs/Installing/index.html)에 따라 1.29.0을 설치하고, `sumo`와 `netconvert`가 PATH에 있는 상태에서 동일 버전의 `traci`와 `sumolib`를 설치한다. TraCI는 로컬 소켓을 사용한다.

**결과 보기** — [웹 뷰어](https://ycanns.github.io/AReBIC/) 또는 로컬의 `docs/index.html`에서 **기록 열기**를 눌러 `runs/demo/replay.json`을 선택한다. 선택한 파일은 브라우저 안에서 읽는다. 실시간 관찰은 그래픽 환경에서 아래 명령을 쓴다.

```sh
python -m arebic --gui --duration 300 --penetration 0.5 --scale 0.4 --output runs/gui
```

`scenario.sumocfg`만 SUMO로 열면 내장 고정 신호가 동작한다. AReBIC은 Python이 매 스텝 제어하므로 `python -m arebic`으로 시작한다.

## 실험 설정

| 옵션 | 기본값 | 의미 |
|---|---:|---|
| `--mode` | `arebic` | 단일 교차로 기본값. VA는 기본 `fixed`, 예약 제어는 `--mode arebic` |
| `--improved` | 꺼짐 | VA에서 개선 AReBIC 사용. 고정·최적화 신호나 Metal과 동시 사용 불가 |
| `--duration` | 120 | 실행할 정수 초. 3,610초가 원 실험 길이 |
| `--step` | 0.5 | 관측 간격, 0.1, 0.2, 0.5, 1.0초 중 선택 |
| `--seed` | 1 | 수요 생성과 SUMO의 난수 시드 |
| `--scale` | 1 | 원본 OD 대수의 배율. 예를 들어 0.4는 40% |
| `--penetration` | 1 | CV로 배정할 확률, 0부터 1까지 |
| `--output` | `runs/<mode>` | 결과 폴더. VA는 도로망 이름을 사용. 실험별로 구분 |
| `--gui`, `--replay` | 꺼짐 | SUMO GUI를 열거나 웹 재생용 기록 저장 |

`--penetration 0`에서도 모든 차량의 위치와 목적지를 관측하고 가상 신호로 진입을 제어한다. 일반 차량에는 속도 명령을 보내지 않는다. 별도의 비교군인 `--mode fixed`는 진입 예약과 속도 명령을 모두 사용하지 않는다.

## 원본 도로망 선택

| `--network` | 도로망 | SUMO 도로 구간 | 신호 교차로 | 기본 제어 |
|---|---|---:|---:|---|
| `single` | 단일 교차로 | 8 | 1 | AReBIC 또는 4현시 고정 신호 |
| `va` | VA 전체망 약 30 × 16 km | 678 | 51 | 차로별 고정 신호, 최적화 신호 또는 AReBIC |
| `district` | VA 북서부 밀집 구역과 진출입 도로 | 120 | 11 | 차로별 고정 신호, 최적화 신호 또는 AReBIC |

```sh
python -m arebic --network va --duration 120 --scale 1 --penetration 0.5 --safety --replay --output runs/va-demo
python -m arebic --network district --duration 120 --scale 1 --penetration 0.5 --safety --replay --output runs/district-demo
```

VA 두 모드는 원본 `va_area.inp`의 방향별 링크와 차로 연결, `1.fma`의 57개 존 간 첫 한 시간 통행량에서 만들었다. 전체망은 시간당 17,071대, 부분망은 6,494대를 배율 적용 전 기준으로 사용한다. 수요는 첫 한 시간만 발생한다. 신호 주기, 운전 행태, 경로 배정은 SUMO용 가정이다. 단일 교차로의 4현시 신호안과 VA의 차로별 신호안은 별도로 탐색한다. [변환 과정과 한계](MODEL.md#va-도로망-변환)를 참고한다.

## 고정 신호·최적화 신호·기존 AReBIC 비교

[VA 전체망 비교](https://ycanns.github.io/AReBIC/?demo=va_arebic) · [VA 부분망 비교](https://ycanns.github.io/AReBIC/?demo=district_arebic)

기준 교통수요 100%로 **시드당 1시간**을 실행했다. 화면은 시드 1의 0.5초 간격 기록이며 30분 지점에서 열린다. 지도 위치와 시각을 유지한 채 고정 신호, 최적화 신호, 기존 AReBIC, 개선 AReBIC을 전환할 수 있다. **시드 1~3 · 합산**을 누르면 비교표만 세 시드 합산 결과로 바뀐다. 전체망에서 **SUMO 충돌 직전 보기**를 선택하면 해당 실행에서 기록된 충돌 3초 전으로 이동한다.

| 제어 방식 | VA 신호 교차로의 동작 |
|---|---|
| 고정 신호 | 진입 차로마다 녹색 12초, 황색 3초, 전적색 3초를 배정한다. |
| 최적화 신호 | 차로별 녹색을 동일하게 또는 경로 수요에 비례해 배분한다. 평균 녹색 8·12·16초의 여섯 후보 중 충돌과 강제 이동이 없고 총 지체가 가장 작은 안을 고른다. 전부 탈락한 시드만 수요 비례 여덟 안을 추가한다. |
| AReBIC | 각 교차로가 독립적으로 경로별 격자 점유를 예약한다. 진출 차로의 여유를 확인해 차로별 선두에 진입을 허가한다. CV에만 속도 명령을 보낸다. |

세 방식은 네트워크별로 시드, 수요 배율, CV 보급률, 출발 요청 시각과 경로가 같다. 실행마다 수요 XML의 바이트와 SHA-256을 확인한다. 실제 진입 차로와 출발 시각은 혼잡에 따라 달라질 수 있다. 최적화는 같은 표본으로 탐색하고 평가한다. 신호가 없는 교차로는 세 방식 모두 같은 SUMO 우선 통행 규칙을 적용한다.

### 세 시드의 결과

전체망 시드별 결과 · 부분망 시드별 결과 · 전체망 신호 후보 · 부분망 신호 후보 · SUMO 충돌 기록

빈 도로에서 시드 1~3을 각각 3,600초간 실행했다. CV 배정 확률은 50%, 관측 간격은 0.5초다. 시드당 출발 요청은 전체망 17,071대, 부분망 6,494대다. 아래 대수와 건수는 세 번의 합계다.

| 도로망 | 방식 | 요청 | 미출발 | 운행 중 | 도착 | 요청당 지체(초) | SSAM 상충 | 1,000대·km당 상충 | SUMO 충돌 | 강제 이동 |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 전체망 | 고정 신호 | 51,213 | 12,070 | 24,797 | 14,346 | 1,060.15 | 66,812 | 279.22 | 7 | 7 |
| 전체망 | 최적화 신호 | 51,213 | 10,169 | 24,143 | 16,901 | 959.07 | 74,363 | 282.29 | 0 | 0 |
| 전체망 | AReBIC | 51,213 | 5,580 | 24,410 | 21,223 | 746.29 | 53,687 | 182.62 | 2 | 2 |
| 부분망 | 고정 신호 | 19,482 | 9,795 | 5,353 | 4,334 | 1,344.25 | 16,249 | 609.77 | 0 | 0 |
| 부분망 | 최적화 신호 | 19,482 | 7,104 | 4,808 | 7,570 | 1,033.55 | 22,658 | 539.44 | 0 | 0 |
| 부분망 | AReBIC | 19,482 | 6,590 | 5,011 | 7,881 | 979.59 | 19,757 | 463.06 | 0 | 0 |

- **전체망**에서 AReBIC의 요청당 지체는 고정 신호보다 29.6%, 최적화 신호보다 22.2% 짧았다. 주행거리당 SSAM 상충은 각각 34.6%, 35.3% 적었다. 교차형 상충만 보면 AReBIC은 1,000대·km당 15.75건으로 고정 신호 7.22건, 최적화 신호 7.39건보다 많았다. SUMO 충돌이 없었던 방식은 최적화 신호다.
- **부분망**은 도로망이 그대로여서 수요와 도로 파일을 대조한 뒤 고정·최적화 신호의 기존 결과를 사용하고, 공통 제어기가 바뀐 AReBIC을 다시 실행했다. AReBIC은 최적화 신호보다 요청당 지체가 5.2%, 주행거리당 상충이 14.2% 적었다.
- **신호 선정**은 전체망에서 시드 순서대로 수요 비례 12초, 수요 비례 15초, 균등 16초였다. 시드 2만 기본 후보 모두에서 충돌이 발생해 수요 비례 6·7·9·10·11·13·14·15초를 추가로 평가했다. 부분망은 세 시드 모두 수요 비례 16초였다. 같은 수요로 탐색과 평가를 했으므로 독립 검증 결과로 볼 수 없다.
- **이전 신호안을 유지한 대조 실험**에서도 수요를 동일하게 맞췄다. 기존 수요 비례 8초를 수정한 전체망에서 재실행하면 15,287대가 도착하고 요청당 지체는 1,034.67초, 1,000대·km당 상충은 315.88건이었다. 시드 2·3에서 각각 1건씩 충돌해 선정 기준에서 탈락했다. 시드 3에서 탐색과 SSAM용 재실행의 같은 차량 쌍이 2.5초 차이로 충돌했고 도착 대수도 5,108대와 5,095대로 달랐다. SSAM 분석을 켜고 한 번 더 실행했을 때는 5,095대와 상충 내역이 그대로 재현됐다. 표에는 이 대조 실험을 포함하지 않았다.

총 지체는 출발 대기와 SUMO 시간 손실의 합이다. 미출발 차량은 요청부터 종료까지 기다린 시간을 포함한다. 지체와 상충률은 각각 총 요청 수와 미도착 차량을 포함한 총주행 거리를 분모로 계산한다. 1시간 뒤에도 미출발과 운행 중인 차량이 많다. 관측 종료까지의 지표로, 모든 차량의 최종 통행 시간이나 실제 사고 위험을 나타내지는 않는다.

### 충돌 원인과 수정 결과

수정 전 충돌 로그 · [원본 연결과 양보 규칙 대조](MODEL.md) · 수정 전후 유형별 안전 지표와 허가 기록

아래 세 곳은 SUMO의 우선통행 규칙이 적용되는 비신호 교차로다. 모든 방식에 동일한 보정을 적용했다. 충돌 감지와 강제 이동 설정은 유지했다.

| 교차로 | 수정 전 AReBIC 충돌 | 확인한 원인과 수정 |
|---|---:|---|
| [32번](https://ycanns.github.io/AReBIC/?demo=va_arebic&junction=32) | 2 | 평행 분기로 처리된 경로가 변환 과정에서 서로 겹쳤다. 바깥 분기를 오른쪽으로 두 차로 폭인 7 m 옮겼다. |
| [82번](https://ycanns.github.io/AReBIC/?demo=va_arebic&junction=82) | 6 | 분기 직전 내부 차로 변경으로 정지한 차량들이 겹쳤다. 해당 내부 연결에서만 승용차의 오른쪽 차로 변경을 막았다. |
| [335번](https://ycanns.github.io/AReBIC/?demo=va_arebic&junction=335) | 5 | 내부 대기 공간 5.99 m가 차량과 간격에 필요한 7.26 m보다 짧았다. 두 회전 모두 진입 전에 양보하도록 했다. |

수정 후 세 지점은 전체망 9개 실행에서 모두 충돌 0건이다. AReBIC에서는 시드 1의 269번 분기에서 내부 차로 변경 중 같은 차량을 상대로 2,987초와 2,992.5초에 측면 충돌이 발생했다. 고정 신호에서는 132·133번 각 1건, 241번 4건과 접근 도로 `v251_0` 1건이 남았다.

수정 전 AReBIC 대비 도착은 18,983대에서 21,223대로 늘고 지체는 829.64초에서 746.29초로 줄었다. 충돌은 13건에서 2건으로 줄었지만 주행거리당 상충은 165.40건에서 182.62건으로 **10.4% 증가**했다. 추돌형은 140.18건에서 161.89건으로 늘고 교차형은 20.20건에서 15.75건으로 줄었다. 이 비교에는 도로 보정과 제어기 변경의 영향이 모두 들어 있다.

### 기존 AReBIC 차량은 모두 정지하는가

전체망 정지 기록 · 수정 전 AReBIC 정지 기록 · 부분망 정지 기록

모든 차에 일시정지를 요구하지 않는다. 진입 차로 끝 30.48 m 안에 들어온 뒤 진입하기 직전까지 0.5초마다 속도를 관측했다. 한 번이라도 0.1 m/s 이하면 정지로 집계한다. 한 차량의 여러 교차로 진입을 각각 센다. 종료 시점에 아직 진입하지 못한 접근은 정지율에서 제외했다.

| 전체망 · 시드 1~3 | 진입 | 정지 후 진입 | 무정지 진입 | 정지율 | 구역 내 미진입 |
|---|---:|---:|---:|---:|---:|
| 고정 신호 | 76,513 | 59,167 | 17,346 | 77.3% | 2,391 |
| 최적화 신호 | 89,516 | 56,608 | 32,908 | 63.2% | 2,408 |
| AReBIC | 110,980 | 57,783 | 53,197 | 52.1% | 1,599 |

- **진입 허가가 끊긴 지점**이 있었다. [228번](https://ycanns.github.io/AReBIC/?demo=va_arebic&junction=228)과 [229번](https://ycanns.github.io/AReBIC/?demo=va_arebic&junction=229)에서는 꽉 찬 11.4 m 연결 도로로 들어가려는 두 허가가 도로 안 차량의 출구를 서로 막았다. 시드 1에서 마지막 허가 시각은 855.5초와 863초였다. 도로만 고친 대조군에서도 870초와 889초에 끊겼다. 진출 차로의 공간을 확인하고 진입 전 멈춘 차량을 대기 순서에 복귀시키자 세 시드 모두 두 곳에서 종료 직전 4초 이내까지 진입이 이어졌다. 총 진입은 각각 241→2,024건, 457→2,990건이다.
- **정지가 늘어난 지점**도 있다. [67번](https://ycanns.github.io/AReBIC/?demo=va_arebic&junction=67)에서는 3,042건 중 2,771건이 멈췄다. 정지율은 59.6%에서 91.1%로 올랐고, 시드 1에서 30.48 m 검지 후 첫 허가까지 걸린 시간의 중앙값은 11초에서 49초로 늘었다. 상충 차량의 후미가 빠져나갈 때까지 기다리는 제어와 대기열의 영향을 받는다. 전체망 AReBIC 정지율도 종전 47.9%에서 52.1%로 올랐다. 일부 지점의 장기 정체 해소가 다른 지점의 무정지 통행을 보장하지는 않는다.

### 한 시간 실험 재현

[SSAM 콘솔 설치](#교통안전-분석)를 마치고 새 출력 폴더를 사용한다. 공개 실험은 CPU와 [libsumo](https://sumo.dlr.de/docs/Libsumo.html) 1.29.0으로 탐색과 평가를 모두 수행했다. 일반 TraCI 소켓 연결과 결과가 달라질 수 있어 실행 환경을 일치시킨다. 전체 실험에는 수십 GB의 여유 공간을 권장한다. `python -m arebic.ssam`은 압축 FCD 변환을 빠르게 하는 선택적 C++14 빌드로 Expat과 zlib가 필요하다. 빌드하지 않으면 Python 변환기를 사용한다.

```sh
python -m pip install libsumo==1.29.0
python -m arebic.ssam
LIBSUMO_AS_TRACI=quiet python -m arebic --network va --compare --replications 3 --ssam-only --workers 4 --duration 3600 --scale 1 --penetration 0.5 --output runs/hour/va
LIBSUMO_AS_TRACI=quiet python -m arebic --network district --compare --replications 3 --ssam-only --workers 4 --duration 3600 --scale 1 --penetration 0.5 --output runs/hour/district
python -m arebic.hourly --root runs/hour
LIBSUMO_AS_TRACI=quiet python -m arebic.upgrade --before runs/hour --after runs/coop-site --workers 3 --publish
```

네트워크별 `comparison.csv`에는 9개 실행이, `comparison.json`의 `pooled`에는 가중 합산 결과가 들어간다. 시드별 `search/optimization.csv`에는 기본 6개와 추가 탐색이 필요할 때 평가한 8개가 기록된다. 마지막 두 명령은 기존 세 방식과 개선형 시드 1의 궤적과 세 시드의 결과를 검증해 `docs/hour.js`, `docs/improved.js`, `docs/paired.js`, `docs/tracks/`와 CSV를 갱신한다. 이후 `docs/index.html`을 열면 된다.

간단히 시험할 때는 한 네트워크에서 `--replications 3`을 빼고 `--duration 120 --replay`로 바꿔 별도 폴더에 실행한다. **기록 열기**에서 `comparison.replay.json`을 선택하면 세 방식을 함께 비교할 수 있다. 장시간 실험은 단일 JSON이 매우 커지므로 위의 분 단위 재생을 권장한다.

## 멀티코어와 GPU

```sh
python -m arebic --seed 1 --replications 8 --workers 4 --duration 120 --output runs/seeds
python -m arebic --threads 2 --duration 120 --output runs/threads
python -m arebic --gpu --duration 120 --ssam --replay --output runs/metal
```

- 여러 실험에는 `--workers`를 권장한다. 첫 명령은 시드 1~8을 최대 네 프로세스에서 실행하고 각 `seed-숫자/`와 `batch.csv`, `batch.json`을 만든다. 반복 횟수를 생략하면 작업자 수만큼 실행한다. 최적화 중에는 작업자마다 별도 신호안을 평가한다. 매번 새 출력 경로를 쓴다.
- `--threads`는 [SUMO 내부의 실험적 병렬 처리](https://sumo.dlr.de/docs/FAQ.html#can_sumo_be_run_in_parallel_on_multiple_cores_or_computers)다. 기본값은 1이다. 작업자 수와 스레드 수의 곱, 디스크와 메모리 여유를 고려한다. 병렬화로 짧은 단일 실행이 오히려 느려질 수 있다.
- `--gpu`와 `--backend metal`은 동일하다. Apple Silicon Mac과 Xcode Command Line Tools가 필요하다. GPU가 매 스텝 AReBIC의 **차로·격자 예약 시각**을 계산하고 CPU가 SUMO 차량 이동, 진입 허가 검사와 SSAM 분석을 담당한다. VA에서도 `--mode arebic --gpu`를 사용할 수 있다. `--compare --gpu`는 세 방식 중 AReBIC에만 Metal을 사용한다. Metal을 초기화할 수 없으면 오류를 알린다. 위 GPU 예시의 `--ssam`은 아래 설치를 마친 후 사용하거나 생략한다.
- Apple M6에서 3,610초 기준 실행의 CPU와 Metal `events.csv`가 바이트 단위로 일치했다. GPU 호출은 7,183회, 재계산을 포함한 차량 요청은 1,005,349건이었다. `summary.json`에 장치와 실행 건수를 남긴다. 처리 속도는 하드웨어와 수요에 따라 달라진다.

## 교통안전 분석

`--safety`는 [SUMO SSM](https://sumo.dlr.de/docs/Simulation/Output/SSM_Device.html)을 켜고 `ssm.xml`, `ssm.csv`를 만든다. `--ssam`은 SSM을 켜고 [미국 교통부 SSAM 3](https://github.com/usdot-jpo-codehub/SSAM)의 C++ 콘솔로 같은 주행 궤적을 별도 분석한다. macOS에서 C++14 컴파일러와 curl로 다음 명령을 한 번 실행한다.

```sh
python -m arebic.build_ssam
python -m arebic --duration 120 --step 0.1 --ssam --replay --output runs/safety
```

장시간 VA 실험에서는 SUMO SSM을 동시에 켰을 때의 메모리 사용량을 줄이기 위해 `--ssam-only`로 SSAM만 실행했다. TTC 1.5초, PET 5초를 적용했고 SSM 전용 열은 비워 두었다. 충돌과 강제 이동은 SUMO에서 계속 수집한다. 3,600초 이상 VA 실험에서는 `fcd.xml.gz`로 저장하고 분석 성공 후 다시 생성할 수 있는 `vehicles.trj`를 제거한다. `vehicles.ids.json`, 압축 궤적과 SSAM 결과는 남긴다.

빌더는 공식 `SSAMDLL.zip`의 SHA-256을 확인하고 Windows DLL 선언을 제외해 로컬 `build/arebic-ssam`을 만든다. 원본 소스와 실행 파일은 배포에 포함하지 않는다. 내려받은 파일이 있으면 `--archive /path/to/SSAMDLL.zip`을 사용한다. 호환 콘솔의 절대 경로를 `SSAM_BIN`으로 지정해도 된다. SSAM 자체의 이용·배포 조건은 [원 저장소](https://github.com/usdot-jpo-codehub/SSAM)를 확인한다.

| 결과 | 해석 |
|---|---|
| `ssm.csv` | 차량 쌍별로 겹치는 관측을 병합한 상충, 최소 TTC·PET와 최대 요구 감속도 DRAC |
| `fcd.xml`, `vehicles.trj`, `vehicles.ids.json` | SUMO 주행 궤적, SSAM 3.0 이진 궤적, 원래 차량·도로 ID 대응표 |
| `ssam.csv`, `ssam.log` | 공식 콘솔의 상충 목록과 실행 로그. 상충이 없으면 콘솔은 CSV를 생성하지 않는다 |
| `summary.json`, `replay.json` | 두 도구의 개별 건수와 최솟값. `--replay`를 쓰면 SSAM 사건별 위치, 시간과 차량 쌍도 기록한다 |

TTC는 현재 진행을 가정한 충돌까지의 시간, PET는 한 차량이 상충 구역에서 빠져나온 뒤 다른 차량이 진입할 때까지의 시간이다. **상충 건수는 사고 건수와 구별한다.** 두 도구는 판정 방법이 달라 직접 더하지 않는다. 관측 간격과 교통량을 고정해 비교하고, 표본이 없는 지표는 `null`로 읽는다. `ssm_geometry_warning`이 참이면 SUMO가 일부 교차 지점의 SSM을 계산하지 못했다. `sumo.log`와 VA의 `netconvert.log`를 함께 확인한다.

## 단일 교차로의 McT7F9 신호안과 SUMO 최적화

```sh
python -m arebic --optimize --cycles 68,78,88 --workers 4 --ssam --replay --output runs/search
python -m arebic --greens 25,35,55,35 --duration 600 --optimize --cycles 120,150,170 --workers 4 --ssam --output runs/comparison
```

첫 명령은 기본 78초 신호안을 기준으로 비교한다. 두 번째는 McT7F9의 170초 계획에서 가져온 녹색 시간으로 웹의 별도 600초 실험을 재현한다. SSAM을 설치하기 전에도 `--ssam`을 생략하면 모든 후보의 SUMO SSM 분석이 실행된다.

원본이 있는 경우 다음과 같이 TRANSYT-7F 9.x의 4현시 정주기 자료를 읽는다. 로컬 파일 경로는 보유한 자료에 맞춘다.

```sh
python -m arebic --transyt "/path/to/T7F_real.zip" --node 1 --phase-order 1,2,3,4 --duration 600 --optimize --cycles 120,150,170 --workers 4 --ssam --output runs/mct
```

- `.TIN`은 주기 범위와 최소 현시 시간을 가져온다. `.TOF`는 결과표의 주기와 현시별 배분을 읽는다. ZIP은 단일 TOF를 우선하고 없으면 단일 TIN을 사용한다. 최소 시간 제약을 가져오려면 TIN을 직접 지정한다.
- `--phase-order`는 남북 좌회전, 남북 직진, 동서 좌회전, 동서 직진 순서에 대응시킬 **원본 현시 번호**다. 기본값은 1,2,3,4이며 방향 대응은 사용자가 확인해야 한다. 각 현시 배분에서 황색 3초와 전적색 2초를 빼고 녹색을 최소 5초 확보한다. Windows용 TRANSYT 실행 파일, 도로망, 오프셋, 내부 최적화 알고리즘은 이식 범위에서 제외했다.
- 비교 대상은 초기안, 주기별 비례 배분안과 가장 좋은 주기에서 녹색 시간을 최대 3초씩 옮긴 후보들이다. 모든 후보에 똑같은 차량 수요를 사용한다. 충돌·강제 이동이 있는 안을 제외하고, 각 차량의 출발 요청부터 도착 또는 종료까지의 **총 소요시간**을 최소화한다. 미출발과 미도착도 포함한다. 이 탐색은 전역 최적성을 보장하지 않는다.
- `optimization.csv`와 `optimization.json`에 모든 후보와 순위가 들어간다. `--ssam`을 쓰면 모든 후보에 SSAM을 실행하고, 시간과 상충 건수 중 하나를 개선하려면 다른 하나가 악화되는 후보를 `pareto_candidates`에 기록한다. `--replay` 또는 `--ssam`을 지정하면 선정안을 재실행해 `winner/replay.json`으로 저장한다.

시드 1, 600초, 0.5초 간격, 출발 요청 730대의 실제 실행 결과다. 15개 후보 중 3개를 발췌했다.

| 후보 | 주기 | 현시별 녹색 시간(초) | 총 소요시간(차량·초) | 도착 | SSAM 상충 |
|---|---:|---|---:|---:|---:|
| 1 · 가져온 초기안 | 170초 | 25 / 35 / 55 / 35 | 114,310.344 | 383대 | 336건 |
| 5 | 120초 | 14 / 23 / 40 / 23 | 101,868.344 | 421대 | 346건 |
| 7 · 최소 시간 | 120초 | 20 / 20 / 37 / 23 | 97,916.344 | 433대 | 384건 |

시간이 가장 짧은 안에서 SSAM 상충 건수가 늘었다. 이는 차량 주행 거리나 교통량으로 보정하지 않은 건수다. 실제 안전성이나 다른 시드에서의 우열을 단정할 수 없다.

## 같은 수요로 두 방식 비교

```sh
python -m arebic --duration 3610 --seed 1 --output runs/full
python -m arebic --duration 3610 --seed 1 --mode fixed --output runs/full-fixed
cmp runs/full/demand.rou.xml runs/full-fixed/demand.rou.xml
```

아래는 위 명령으로 얻은 **단일 시드 검증 결과**다. 수요 XML은 바이트 단위로 일치했다. 두 실험 모두 충돌과 강제 이동이 0건이었다.

| 방식 | 요청 | 미출발 | 종료 시 운행 중 | 도착 | 도착 차량 평균 통행 시간 | 평균 대기 시간 |
|---|---:|---:|---:|---:|---:|---:|
| AReBIC · CV 100% | 4,466 | 1,793 | 480 | 2,193 | 593.7초 | 317.1초 |
| 고정 신호 | 4,466 | 615 | 363 | 3,488 | 271.7초 | 139.5초 |

이 조건에서 이식한 AReBIC의 처리량이 낮았다. 현재 구현은 선행 차량 후미가 교차로를 벗어날 때까지 상충 이동을 차단한다. 원본과의 수치 동등성이나 실제 도로의 안전성은 검증되지 않았다. 통행 시간과 대기 시간은 **도착한 차량만** 집계하며 출발 전 지연은 별도다. 정책 평가는 여러 시드와 수요 수준에서 미완료 차량도 함께 비교해야 한다.

## 출력 파일

| 파일 | 내용 |
|---|---|
| `summary.json` | 실행 조건, SUMO 버전, 차량 수, 명령 수, 충돌, 강제 이동, 통행 지표의 합과 평균. VA는 수요 지문과 종료 시점까지의 지체·주행량 포함 |
| `events.csv` | 차량별 checkpoint, grant, advice 사건과 예상 진입 시각. cap_m_s는 실제로 전송한 목표 속도 |
| `all_tripinfo.xml` | VA에서 출발한 모든 차량의 종료 시점 기록. 미도착은 arrival이 음수 |
| `tripinfo.xml`, `collisions.xml` | SUMO 차량별 완료 기록과 충돌 사건 |
| `network.net.xml`, `demand.rou.xml`, `scenario.sumocfg` | 생성된 도로망, 차량 수요와 실행 설정 |
| `replay.json` | `--replay`에서만 생성. 긴 실험에서는 파일이 커지므로 짧은 실험에 권장 |

## 검증과 확장

```sh
python -m arebic.build_ssam
python -m unittest discover -v
node tests/check_stream.js
python -m arebic.examples
```

테스트는 원본 격자, 차로 연결, 수요 보존, 예약 시간, 실제 TraCI와 SSAM 연동을 검사한다. Metal 장치나 SSAM을 사용할 수 없으면 해당 통합 테스트는 건너뛴다. Node.js로 480개 분 단위 주행 기록의 해시와 디코딩 결과를 확인한다. 마지막 명령은 SSAM을 사용해 단일 교차로 예제 5개와 600초 신호 비교표를 다시 만든다. VA 예제 8개는 [한 시간 실험 재현](#한-시간-실험-재현) 절차를 따른다. GitHub Pages의 게시 원본은 `main` 브랜치의 `/docs`다.

버스 우선제어는 추가 구현이 필요하다. [MODEL.md](MODEL.md)에 원본 파일별 대응, 시간과 단위 보정, 차로 선택 확률, 신호 주기 가정을 정리했다. 연동 방식은 [SUMO 공식 문서](https://sumo.dlr.de/docs/index.html)와 [Python TraCI 안내](https://sumo.dlr.de/docs/TraCI/Interfacing_TraCI_from_Python.html)를 참고한다.
