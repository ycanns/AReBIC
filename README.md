# CV_Sim · AReBIC 교차로 시뮬레이션

[**주행 기록 비교하기**](https://ycanns.github.io/CV_Sim/) · [모형과 MATLAB 이식 내역](MODEL.md) · [개발 지침](AGENTS.md)

AReBIC 단일 교차로 실험을 **Python과 Eclipse SUMO**로 실행한다. 차량이 교차로에 접근하면 위치와 목적지에 따라 상충 지점의 점유 시간을 예측하고 커넥티드 차량(CV)의 속도와 차로별 진입 순서를 조정한다. 4개 접근로, 12개 진입 차로, 36개 이동 경로를 다룬다. MATLAB, VISSIM, 원본 연구 폴더 없이 실행할 수 있다.

**먼저 웹에서 보기** — 위 링크에서 CV 보급률 100%, 50%, 0%와 고정 신호 예제를 선택하면 같은 시각의 교통 상황을 비교할 수 있다. 웹은 실제 SUMO 주행 기록을 재생한다. 새로운 수요와 시드로 실험하려면 아래 명령으로 로컬에서 실행한다.

## 설치와 첫 실행

macOS 또는 Linux에서 Python 3.9 이상을 사용한다. macOS Apple Silicon의 Python 3.9.6, SUMO 1.29.0에서 검증했다.

```sh
git clone https://github.com/ycanns/CV_Sim.git
cd CV_Sim
python3 -m venv .venv
. .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m arebic --duration 120 --seed 1 --replay --output runs/demo
```

이미 저장소와 가상환경이 있다면 프로젝트 폴더에서 `.venv/bin/python -m arebic --replay --output runs/demo`만 실행해도 된다. 설치 패키지에 SUMO와 netconvert가 포함된다. 플랫폼에 맞는 패키지가 없으면 [SUMO 설치 안내](https://sumo.dlr.de/docs/Installing/index.html)에 따라 1.29.0을 설치하고, `sumo`와 `netconvert`가 PATH에 있는 상태에서 동일 버전의 `traci`와 `sumolib`를 설치한다. TraCI는 로컬 소켓을 사용한다.

**결과 보기** — [웹 뷰어](https://ycanns.github.io/CV_Sim/) 또는 로컬의 `docs/index.html`에서 **기록 열기**를 눌러 `runs/demo/replay.json`을 선택한다. 선택한 파일은 브라우저 안에서 읽는다. 실시간 관찰은 그래픽 환경에서 아래 명령을 쓴다.

```sh
python -m arebic --gui --duration 300 --penetration 0.5 --scale 0.4 --output runs/gui
```

`scenario.sumocfg`만 SUMO로 열면 내장 고정 신호가 동작한다. AReBIC은 Python이 매 스텝 제어하므로 `python -m arebic`으로 시작한다.

## 실험 설정

| 옵션 | 기본값 | 의미 |
|---|---:|---|
| `--mode` | `arebic` | 차량별 속도와 진입 제어. `fixed`는 78초 고정 신호 |
| `--duration` | 120 | 실행할 정수 초. 3,610초가 원 실험 길이 |
| `--step` | 0.5 | 관측 간격, 0.1, 0.2, 0.5, 1.0초 중 선택 |
| `--seed` | 1 | 수요 생성과 SUMO의 난수 시드 |
| `--scale` | 1 | 원본 OD 대수의 배율. 예를 들어 0.4는 40% |
| `--penetration` | 1 | 차량이 속도 명령을 받을 확률, 0부터 1까지 |
| `--output` | `runs/<mode>` | 결과 폴더. 기존 생성 파일을 갱신하므로 실험별로 구분 |
| `--gui`, `--replay` | 꺼짐 | SUMO GUI를 열거나 웹 재생용 기록 저장 |

`--penetration 0`에서도 모든 차량의 위치와 목적지를 관측하고 가상 신호로 진입을 제어한다. 일반 차량에는 속도 명령을 보내지 않는다. 별도의 비교군인 `--mode fixed`는 진입 예약과 속도 명령을 모두 사용하지 않는다.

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
| `summary.json` | 실행 조건, SUMO 버전, 차량 수, 명령 수, 충돌, 강제 이동, 통행 지표의 합과 평균 |
| `events.csv` | 차량별 checkpoint, grant, advice 사건과 예상 진입 시각. cap_m_s는 실제로 전송한 목표 속도 |
| `tripinfo.xml`, `collisions.xml` | SUMO 차량별 완료 기록과 충돌 사건 |
| `network.net.xml`, `demand.rou.xml`, `scenario.sumocfg` | 생성된 도로망, 차량 수요와 실행 설정 |
| `replay.json` | `--replay`에서만 생성. 긴 실험에서는 파일이 커지므로 짧은 실험에 권장 |

## 검증과 확장

```sh
python -m unittest discover -v
python -m arebic.examples
```

첫 명령은 원본 격자, 차로 연결, 재현성, 예약 시간, 실제 TraCI 연동을 검사한다. 두 번째 명령은 웹의 120초 예제 네 개를 다시 만든다. GitHub Pages의 게시 원본은 `main` 브랜치의 `/docs`다.

원본의 복수 교차로와 버스 우선제어는 별도 확장 대상이다. [MODEL.md](MODEL.md)에 원본 파일별 대응, 시간과 단위 보정, 차로 선택 확률, 신호 주기 가정을 정리했다. 연동 방식은 [SUMO 공식 문서](https://sumo.dlr.de/docs/index.html)와 [Python TraCI 안내](https://sumo.dlr.de/docs/TraCI/Interfacing_TraCI_from_Python.html)를 참고한다.
