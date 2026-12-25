# AReBIC 작업 지침

이 저장소는 단일 교차로 AReBIC과 VA 도로망의 교통·안전 실험을 Python과 Eclipse SUMO로 재현한다. 코드 변경의 기준은 [모형 설명](MODEL.md), [실행 안내](README.md), 원본 값에 고정된 회귀 테스트다. 사용자와 연구 문서에는 한국어를 쓰고, Python 식별자와 데이터 열 이름은 영어로 유지한다.

## AReBIC 핵심 원칙과 변경 기준

기준은 [AReBIC 논문](https://doi.org/10.1016/j.ijdrr.2017.09.001)의 그림 1·2와 시뮬레이션 설정, 원본 `V2I.m`, `RSEs_100.m`, `ComSys.m`이다. [대조 결과와 구현 가정](MODEL.md#통신-시작과-차량별-예약)을 먼저 읽는다. **각 교차로는 상류 통신 구간부터 모든 접근 차량의 요청을 관리하고, 차량별로 예상 궤적과 통과 시각을 갱신한다.** 새 최적화도 이 절차를 보존해야 한다.

1. **상류 관측**. 차량 앞 범퍼에서 정지선까지 차로를 따라 잰 거리가 300 ft(91.44 m) 이내가 되는 첫 스텝부터 관측한다. 약 100 m의 예시를 교차로 중심 반경 100 m 또는 100 ft로 바꾸지 않는다. 200·100·0 ft는 재검지와 실제 진입 기록이다. 거리 기준은 `controller.CHECKPOINTS`를 공유한다. 표본 간격 때문에 첫 관측값은 경계보다 안쪽일 수 있다.
2. **차량별 순서**. 매 스텝 선두·후속 모두의 식별자, 최초 요청 시각, 차로·위치, 진로, 현재·희망 속력, 관측 가감속, 차량 길이를 읽는다. 차로 내 물리적 순서를 지키며 요청 시각과 명시한 이동 우선순위로 차로 간 순서를 정한다. 동률 기준을 고정한다. 차로 변경 때는 진로를 재확인한다. 진로가 불확실하거나 진출 공간이 부족하면 해당 차량과 후속의 진입을 보류하고 최초 요청 시각을 유지한다. 관측과 계획, 보류와 실허가를 따로 기록한다.
3. **시공간 검증**. 진행 경로의 상충 지점별 전면 도착과 후미 이탈을 예측해 겹치는 점유를 조정한다. 비상충 차량은 병행할 수 있다. 승인된 차량의 실제 후미 통과, 출구 여유, 차로 선두와 접근 거리 조건을 재확인한다. 상류에서 계획한 순번만으로 녹색을 주지 않는다. 진입 직전까지 접근을 다시 계획하고 불필요해진 속도 명령을 해제한다. 혼합 교통에서는 일반 차량도 관측하지만 CV에만 목표 속도를 보낸다.
4. **정책별 차이**. `--orchestrate`는 세 망의 CPU 요청 순서 검증 모드다. 관측 가감속과 일대일 상류 연장을 쓰며 기본 이동 우선순위는 동등하다. 지정 대피 경로 우대는 구현하지 않았다. 기존형과 `--improved`는 기존 실험 재현용으로 유지한다. 두 방식은 관측 가감속을 도착 예측에 쓰지 않으며, 개선형은 군집과 인접 교차로 상황을 우선순위에 반영한다. VA의 `--hybrid`는 최초 요청과 관측 가감속, 상류 연장, 차로별 물리 순서를 유지하면서 시공간 예약, 군집 시간창과 인접 교차로 제어를 함께 쓴다. 우선순위 기준과 보정량은 `events.csv`에, 후속 및 연장부 계획 횟수와 더 이른 후보보다 우선한 횟수는 `planning_samples`에 남긴다. 관측 스텝별 횟수와 고유 차량 수를 구분한다. 한 방식의 결과를 다른 방식에 붙이지 않는다.
5. **검증**. `tests.test_hybrid`, `tests.test_single_turns`, `tests.test_fourway`, `tests.test_orchestration`, `tests.test_upstream`, `tests.test_coverage`, `tests.test_indicators`와 `node tests/check_indicators.js`를 실행한다. 가감속 부호가 바뀌면 ETA가 변하고, 60.96 m 밖에서도 후속 차량의 계획이 생기며, 확장 차로에서는 허가가 발생하지 않아야 한다. 67번 v78 → :100 → v75의 거리 연속성과 다른 신호·분기·합류·양보 지점에서의 연장 중단을 확인한다. `arebic.request_audit`로 동일한 도로망·수요·설정의 1시간 실험에서 첫 계획 거리, 원거리 속도 명령과 최대 허가 거리를 따로 확인한다.
6. **화면**. `coverage.py`와 제어기가 동일한 진입 차로, 길이, 연장 정보를 사용해야 한다. AReBIC의 파란 바닥은 통신 가능 구간, 하늘색 선은 시작점이다. 30 m 안전성 분석 원과 구분하고 고정·최적화 신호에는 표시하지 않는다. SUMO 방향지시등 비트를 우선하고 차로 기록으로 보완한 표시는 추정으로 밝힌다. 좌우는 운전자 기준이며 주황색 앞뒤 램프의 점멸은 재생 시각에 동기화한다. 회전별 추적, 일시정지, 역방향 탐색, 분 경계, 추정 출처와 순번표를 확인한다.
7. **병행 회전**. 단일 교차로와 VA 결합형에서 출발·도착 차로, 예약 격자, 분할 내부 차로의 전후면 이동 범위를 확인한다. `arebic.turns.separated`에서 차량 폭 1.50 m와 0.50 m의 여유가 확보되어야 상충 비트를 해제한다. 차종이나 형상이 바뀌면 재검증한다. 동일 차로 합류와 물리적 교차는 잠근다. 단일망 시드 1의 v28·v37 동시 허가, VA 결합형의 67번 3↔6을 확인한다. 기존 VA 세 대조군은 원 판정을 유지한다.
8. **재생 화면**. 차량별 예약표는 고정 머리글과 여섯 행이 들어갈 높이를 유지한다. 7대부터 세로로 스크롤하고, 차량 수가 줄었다가 늘어도 같은 교차로에서 스크롤 위치를 복원한다. 그래프와 오른쪽 카드 높이를 표 행 수에 연동하지 않는다. 저장소 루트에서 `python -m http.server 8000 --bind 127.0.0.1`로 열어 `tests/check_viewer.html`의 결과를 확인한다.

## 환경과 검증

저장소 루트에서 Python 3.9 이상을 사용한다. 처음 실행할 때 다음 순서로 설치한다.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
sumo --version
netconvert --version
# SSAM 통합 검증과 웹 예제 생성에 필요
python -m arebic.build_ssam
# VA 한 시간 공개 실험용 libsumo와 선택적 FCD 변환 가속기
python -m pip install libsumo==1.29.0
python -m arebic.ssam
```

- 전체 검증은 `python -m unittest discover -v`로 실행한다. 통합 테스트에는 로컬 TCP 소켓과 SUMO가 필요하다. TraCI 연결 실패와 모형 검증 실패를 구분한다.
- 네트워크를 열 수 없는 환경에서는 `python -m unittest tests.test_paths tests.test_controller tests.test_scenario -v`로 부분 검증하고, 실행하지 못한 통합 테스트를 명시한다.
- 단일 실행은 `python -m arebic --duration 120 --seed 1 --replay --output runs/check`로 확인한다. 같은 시드로 `--mode fixed --output runs/check-fixed`도 실행해 수요 XML과 결과를 대조한다.
- 제어기, 수요 또는 기하를 바꿨다면 3,610초 기준 실행도 비교한다. 도착 차량만으로 계산한 평균값 외에 미출발, 운행 중, 도착, 충돌, 강제 이동을 보고한다. 수치가 바뀐 이유와 시드, 실행 시간, SUMO 버전을 기록한다.
- `requested = not_departed + in_network + arrived`와 `departed = in_network + arrived`를 확인한다. 충돌 또는 강제 이동이 생기면 해당 시드와 이벤트를 보존하고 원인을 조사한다. 경고를 숨기거나 집계에서 지우지 않는다.

## 수정 위치와 불변 조건

| 변경 내용 | 수정 위치 | 검증 기준 |
| --- | --- | --- |
| 도로, OD, 차종, 고정 신호 | `arebic/scenario.py` | 12개 진입 차로, 36개 고유 링크, 1시간 수요 4,410대 |
| 내부 연결과 상충 관계 | `arebic/network.py` | 분할된 내부 차로의 전체 길이, 양방향 상충과 합류 |
| 원본 격자 | `arebic/paths.py` | 14×14, 36개 경로, 548개 순서쌍, 중복·동일 거리 보존 |
| 시간 계획과 진입 허가 | `arebic/controller.py` | TraCI 없이 단위 테스트 가능, FIFO 동률, 후미 통과 전 잠금 |
| 관측과 명령, 결과 파일 | `arebic/simulation.py` | 실제 SUMO 통합 테스트, 일반 차량에는 속도 명령 금지 |
| VA 원본 변환과 경로 | `arebic/import_va.py`, `arebic/va.json`, `arebic/regional.py` | 원본과 변환본 구분, 57개 존, 전체망 17,071대와 부분망 6,494대, 도달 불가능한 OD 0건 |
| VA 교차로별 예약 | `arebic/va_geometry.py`, `arebic/va_control.py` | 전체망 51개 신호·756개 이동, 부분망 11개 신호·133개 이동, 내부 차로 추적과 후미 통과 후 차로 변경 설정 복원 |
| VA 신호 탐색과 비교 | `arebic/va_plans.py`, `arebic/comparison.py` | 기본 6개가 모두 탈락한 시드만 수요 비례 8개 추가, 시드별 수요 XML 바이트 일치, 선정안 재실행 결과 일치, 지체와 주행 거리에는 미도착 차량 포함 |
| 신호 입력과 탐색 | `arebic/transyt.py`, `arebic/optimize.py` | 현시 순서, 최소 녹색, 동일 수요 XML, 미도착·미출발 포함, 재실행 시 점수와 안전 지표 일치 |
| 병렬 실험과 예약 | `arebic/batch.py`, `arebic/metal.py`, `arebic/metal_bridge.m`, `arebic/reservations.metal` | 독립 프로세스와 출력 경로, CPU 대비 이벤트 순서와 목표 속도 대조 |
| 안전 분석 | `arebic/safety.py`, `arebic/ssam.py`, `arebic/assessment.py`, `arebic/build_ssam.py` | SUMO SSM과 SSAM 분리, 실제 콘솔로 이진 궤적·건수·빈 결과 검증 |
| 명령행과 웹 예제 | `arebic/__main__.py`, `arebic/examples.py`, `docs/` | README 명령과 화면의 예제가 일치 |

- 단위는 m, s, m/s로 통일한다. ft와 km/h는 입력 경계 또는 표시 단계에서만 변환한다. 시각은 TraCI의 시뮬레이션 시각을 쓴다.
- 단일 교차로의 검지기 번호는 S, E, N, W 순서로 각 접근로의 중앙선 쪽부터 1–12다. VA에서는 신호 교차로별로 번호를 매긴다. SUMO의 0번 차로는 바깥쪽이다. 신호 인덱스와 교차로 request 인덱스를 같다고 가정하지 않는다.
- CAV/CV 보급률을 바꿔도 같은 시드에서 출발 시각, OD, 차로, 희망 속도는 유지한다. 난수 스트림을 추가할 때 기존 추출 순서를 바꾸지 않는다.
- 기본 속도 안전 검사와 교차로 충돌 검사를 유지한다. 허가 없는 진입은 명시적으로 실패시킨다. 빈 표본의 평균은 JSON `null`로 기록한다.
- MATLAB의 기하 수치나 수요를 수정할 때는 출처와 단위, 차이를 MODEL.md와 테스트에 함께 남긴다. 복수 교차로, 버스 우선 또는 새로운 정책은 별도 시나리오나 모드로 추가한다.

## VA 교차로와 정지 진단

- 32·82·335번의 원본 회전과 차로 연결을 유지한다. `tests.test_va_junctions`에서 32번의 외측 분기, 82번의 내부 차로 변경 제한, 335번의 진입 전 양보를 확인한다. 충돌 감지 설정을 바꿔 충돌을 줄이지 않는다.
- 228·229번처럼 짧은 도로를 공유하는 교차로에서는 진출 차로의 여유, 진입 전 정지한 선두의 대기 순번, 움직이는 차량과 후미의 상충 잠금을 점검한다. `tests.test_receiving`을 실행한다.
- 정지는 실제 FCD 속도로 집계한다. `tests.test_stops`와 `arebic.stops`를 사용해 교차로별 정지 후 진입과 무정지 진입의 합을 검증한다. 허가 시각과 실제 진입 시각을 구분하고 미진입은 별도로 보고한다.
- `docs/prior.js`는 수정 전 `cda536a`의 별도 충돌 기록이다. 새 실험의 궤적이나 충돌 집계에 섞지 않는다. 수정 전후 대조 자료와 재생 자료의 출처는 MODEL.md를 참고한다.

## VA 네 방식의 한 시간 비교

- 기존형, 협력형(`--improved`, `queue`), 요청 순서형(`--orchestrate`), 결합형(`--hybrid`)을 구분한다. 두 망에서 시드 1~3, 3,600초, 0.5초 스텝, 수요 100%, CV 50%로 맞춘다. `python -m arebic.fourway --simulate`는 네 출력 경로를 미리 검사한다. 이미 실행한 자료는 같은 명령에서 `--simulate`를 빼고 분석한다. 네 경로와 실행 환경은 README를 따른다.
- 로컬 `fourway.csv`의 실행 결과 24행과 웹 뷰어 `fourway.js`의 8개 합산값을 대조한다. 시드별 입력 XML 세 종류, 차량 보존, 상류 계획, 속도 명령, 신호별 허가 및 SSAM 7,200개 스텝과 분석 종료를 검증한다. 67번 반경 30 m 추돌형은 실제 진입 1,000회당 지표도 함께 본다. 교통 효율과 SSAM 상충이 다르게 변하면 둘 다 보고한다. 웹의 120초 진단 예제는 한 시간 분석에 합치지 않는다.

## 기존·개선 AReBIC 비교

- `--mode arebic`은 기존 제어다. 개선형은 VA와 부분망에서 `--improved`로 명시한다. `arebic/cooperative.py`에서 실제 후미 잠금, 모든 선두 우선 예약, 출구 차단 중인 저속 차량의 관측과 CV 전용 속도 명령을 유지한다. 개선형은 CPU 전용이다. 기존 Metal 경로는 건드리지 않는다.
- `python -m unittest tests.test_cooperative tests.test_paired tests.test_upgrade -v`와 README의 1시간 대조 실험을 사용한다. 대조군과 개선형의 도로망·수요·SUMO 설정 XML과 분석 조건을 대조하고 두 망에서 시드 1~3 모두 보고한다. 정지율은 진입 건수 기준이고 추돌형 상충의 범위는 최소 PET 좌표 반경 30·50·100 m다.
- `arebic.upgrade --run-baseline --publish`로 기존형과 이번 개선형을 302번 보정망에서 실행하고 `arebic.exits --run-previous`로 직전 개선형까지 추가한다. 세 제어기·두 망·시드 1~3의 18회 실험이며 동일 시드의 도로망·수요·SUMO 설정 XML을 바이트로 대조한다. 재현 절차는 README의 ‘개선형 재현’을 따른다. 로컬 분석표 `paired.csv`와 `exits.csv`의 공통 행, 도착·미출발·운행 중 합계, SSAM 임계값, 주행 거리당 상충, 시드 1의 두 차로 시계열과 합산 수치를 대조한다.
- 302번의 보정 근거는 [VA302.md](VA302.md)를 확인한다. 원본의 15212와 15215 사이에는 명시된 상충 구역이 없다. 다섯 차로 연결, 양보 관계, 내부 차로변경 제한, 양방향 상충 범위와 12개 동시 접근 조건은 `tests.test_302`로 검증한다. `6ce28c4` 당시 이전 개선형 6회의 재분석표와 67번·299번의 이전 실험 기록은 로컬에만 보관한다. 302번 보정 후 자료와 섞지 않는다.
- 67번 v76과 102번의 제어는 `arebic.exit_meter`에서 수정한다. 두 진출 차로를 구분하고 관측 차량·허가 차량을 이중 차감하지 않는다. 신규 허가를 보류해도 이동 차량의 허가, 후미 잠금과 대기 순번을 유지한다. 하류 처리 우선순위는 안전 검사를 대체하지 않는다. `tests.test_exit_meter`, `tests.test_exit_audit`, `tests.test_exits`로 대기열, 강제 이동 제외, 정지 시간 및 공개 결과를 검증한다.
- 299·300번의 원본 상충 설정은 `arebic.import_va`, `va.json`과 `arebic.regional`을 함께 확인한다. 원본 경로 가중치는 유지한다. 299번을 공통 앵커로 쓰고 511→341이 직진 두 차로에 진입 전에 양보하는지, 7.26 m 연장한 내부 차로에서 차로변경을 제한하는지 `tests.test_va_junctions`로 확인한다. 원본의 우선권 해석, 속도 구역과 SUMO 안전거리 근사는 MODEL.md에 명시한다.
- 67번 제한 구간은 `arebic/lane_guard.py`에서 제어한다. `--guard67 off`, `lanes`, `warning`, `queue`를 구분하고, 두 차종이 차로 유지와 희망 차두시간 안내에 반응한다는 가정을 표시한다. 직전 개선형은 `warning`, 이번 개선형은 기본값 `queue`다. 개별 차종 복제 후에도 원래 CV 배정과 모드를 복구하고 일반 차량에는 목표 속도를 전송하지 않는다. `tests.test_lane_guard`, `tests.test_lane_audit`, `tests.test_variants`를 실행한다. 차로 잠금과 실제 허가를 구분한다.
- 67번 반경 30 m가 1차 상충 범위다. 50·100 m 누적 건수와 진입 1,000회당 건수, 최소 TTC 시각 전후 3초의 차로변경을 함께 본다. 반경은 SSAM 최소 PET 원시 좌표로 구한다. 진입 전 정지 관측 범위 30.48 m는 차로 끝 기준이다. 299번과 302번 교차형 상충을 각각 반경 30 m로 집계한다. v76 추돌형은 최소 TTC 시점의 실제 차로로 별도 집계한다.
- 구 도로망의 고정·최적화·기존형 360분은 `docs/hour.js`, 복원망의 두 제어기 240분은 `docs/improved.js`에서 각각 독립된 지도와 시드 합계를 사용한다. 같은 `docs/tracks`에 두 색인이 가리키는 모든 파일을 유지한다. 복원 전과 후의 기록을 같은 조건의 직접 비교로 표시하지 않는다.

## 추가 확인

- VA에서는 신호 교차로마다 실제 내부 차로에서 격자와 상충 관계를 구한다. 예약과 대기열은 교차로별로 관리하며 우선 통행 노드는 모든 방식에서 유지한다. 변환을 바꿀 때는 `MODEL.md`에 분할·접합 기준을 기록하고 `netconvert.log`, `sumo.log`, `network.json`과 실제 통행 경로를 확인한다.
- VA 제어를 변경하면 양쪽 도로망에서 짧은 `--compare --ssam --replay`와 README의 한 시간 대조 실험을 실행하고 각 방식의 수요 지문, 차량 수 보존, 진입 허가, 충돌·강제 이동을 확인한다. 시드 통합 결과는 총 지체를 총 요청 수로, 상충 건수를 총주행 거리로 나눈다.
- `--workers`와 `--threads`를 구분한다. Metal이 없으면 GPU 검증을 건너뛴 사실을 보고한다. 요청된 GPU 작업을 자동으로 CPU로 바꾸지 않는다.
- McT7F9 예제 원문과 실행 파일, SSAM 압축 파일과 빌드 결과는 공개 트리에서 제외한다. SSAM의 빌드 입력 체크섬을 변경할 때 공식 저장소의 변경 내역과 파일 형식 호환성을 먼저 확인한다.
- SSAM의 0건은 콘솔의 분석 완료와 0건 메시지를 모두 확인한다. SUMO가 일부 상충 지점을 계산하지 못했을 때 경고를 보존한다. 실험 비교 시 시드, 관측 시간, 스텝과 교통량을 표시하고 상충과 실제 충돌을 따로 다룬다.

## 결과와 배포

- `runs/`는 로컬 실험 폴더다. 서로 다른 실험은 별도 출력 경로를 쓴다. 원본 연구 폴더, .mat, .inp, DLL, 논문, 개인 경로, 가상환경, 원본 로그를 커밋하지 않는다.
- 공개 저장소와 GitHub Pages에는 웹 뷰어의 재생·비교에 필요한 자산만 실험 결과로 포함한다. 별도 분석표와 원본 자료를 공개하거나 다운로드 버튼·링크를 추가하지 않는다. 과거 버전의 자료 링크도 같은 원칙을 따른다. 저장소의 `docs/`를 대상으로 생성한 별도 CSV와 `67-variants.js`는 `runs/public-tables/`에만 보관한다. 별도 로컬 경로로 지정한 실험 출력은 해당 경로에 둔다.
- 기존 단일 교차로 5개 예제, 요청 순서 3개, 결합형 2개 예제와 McT7F9 표는 `python -m arebic.examples`로 갱신한다. 화면 코드나 스타일만 변경한 경우 `python -m arebic.examples --assets-only`로 주행 뷰어 23개와 4종 비교 화면 4개 자산의 버전을 갱신한다. 예제 수치를 손으로 편집하지 않는다.
- 고정·최적화 신호를 포함한 3종 비교 자료를 별도로 갱신할 때는 README의 libsumo 1.29.0 명령을 새 출력 폴더에서 실행한 뒤 `python -m arebic.hourly --root runs/hour`로 만든다. 수요 100%, CV 50%, 3,600초, 0.5초 간격, 시드 1~3, 두 도로망과 세 방식의 18개 결과를 확인한다. 각 시드마다 기본 후보 6개를 같은 실행 환경에서 검증한다. 충돌·강제 이동 때문에 전부 탈락한 경우만 추가 8개를 모두 기록한다. SSAM 단독 분석에서 비워 둔 SSM 필드를 0으로 채우지 않는다.
- `docs/hour.js`와 `docs/tracks/`에는 시드 1의 모든 차량 표본을 유지한다. v76의 7,200개 시점별 차로별 저속열·정지 대수, 302번 확대, 신호 교차로 수, 선택한 차량의 속도·허가, 분 경계 탐색, 시각과 확대 위치를 유지한 정책 전환, 충돌 직전 이동과 시드 합산 전환을 확인한다. 뷰어의 실행별 수치와 합계를 README 및 해당 로컬 실험 결과와 대조한다. `python -m unittest tests.test_examples tests.test_hourly -v`, `node --check docs/stream.js`, `node tests/check_stream.js`로 색인과 600개 분 단위 주행 기록을 확인한다. Node 22 이상을 권장한다.
- VA 주행 기록을 갱신하면 같은 실행의 FCD로 `arebic.indicators`와 `arebic.traffic`을 실행한다. 이어서 같은 실행 루트를 지정해 `arebic.vehicle_events`와 `arebic.endpoints`를 실행하고 자산 버전을 갱신한다. 아카이브와 보정망은 각자의 60개 조각 해시 묶음으로 식별한다. 재생 자료의 원본 차로 이력과 점등 기록을 구분한다.
- [차량 그래프](MODEL.md#차량-주행-기록의-시간축)는 최초 관측, 재허가를 포함한 허가, 실제 진입을 분리한다. 관측 가감속도와 속도 차분을 구분한다. `python -m unittest tests.test_replay_events tests.test_vehicle_events -v`, `node tests/check_vehicle_data.js`, `node tests/check_profile.js`를 실행한다. 브라우저의 `tests/check_profile.html`에서 확대·축소와 드래그 후 선택 유지, 차량 따라가기, 시간축 탐색, 교차로별 실제 표식, 미진입과 일반 차량을 확인한다.
- [교통량과 밀도 기준](MODEL.md#재생-시점의-교통량과-밀도)을 따른다. `python -m unittest tests.test_traffic -v`, `node tests/check_traffic.js`, `node tests/check_trajectory.js`로 진입 수, 시간 경계, 궤적의 누락과 강제 이동을 확인한다. `tests/check_viewer.html`에서 교차로 선택과 해제, 되감기, 과거·이후 궤적의 두 색과 고정 카드 높이를 확인한다.
- [OD 수요](MODEL.md#출발지와-도착지의-누적-수요)는 출발지와 도착지 양쪽에 같은 요청 시각을 쓴다. 미출발 차량도 배정에 포함한다. 매 시점 실제 출발 합계는 네트워크 진입 수와, 도착 합계는 재생 기록의 도착 누계와 일치해야 한다. 한 시간 기록은 `python -m arebic.endpoints --archive runs/hour --baseline runs/va-base --improved runs/va-meter`로 `docs/od-data.js`를 다시 만든다. 실행 경로는 해당 주행 기록에 맞춘다.
- `docs/od.js`와 `docs/od-map.js`를 수정하면 `python -m unittest tests.test_endpoints -v`와 `node tests/check_od.js`를 실행한다. 로컬 서버에서 `tests/check_od.html`을 열어 OD 수요 표시 전환, 전체 보기, 지점별 표, 확대·되감기, 점선 전체 수요·실선 누적 배정·내부 실제 대수를 확인한다.
- GitHub Pages는 `main`의 `/docs`에서 배포된다. 공개 링크는 `https://ycanns.github.io/AReBIC/`을 사용하고 내부 파일은 상대 경로와 오프라인 열기를 유지한다. `node --check docs/viewer.js` 후 브라우저에서 세 도로망과 20개 예제 전환, 재생·탐색, 확대, 상충 이동, McT7F9 비교표, 두 VA 비교 링크와 로컬 JSON 열기를 확인한다. 별도 결과표가 배포 대상에 포함되지 않고 화면에 다운로드 기능이 없는지 점검한다. 사용자가 선택한 파일은 브라우저 밖으로 보내지 않는다.
- 변경 파일과 `git diff --cached --check`를 검토한다. 실제 실행 결과와 추정치를 구분하고, VISSIM 수치 재현이나 실도로 안전을 근거 없이 주장하지 않는다.


## 공개 안내와 언어

- 공개 뷰어와 비교 페이지, 한국어 README와 [English README](README.en.md)의 설명은 개조식으로 작성한다. 표·수치·코드·기술적 한계는 두 언어에서 일치시킨다.
- 한국어가 기본이며 영어는 `?lang=en`으로 연다. `docs/lang.js`와 각 페이지의 번역, 접근성 레이블, 재생 시각·선택 차량·비교 조건을 함께 확인한다. 로컬 파일의 이름이나 내용은 언어 전환 링크에 넣지 않는다.
