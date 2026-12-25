# AReBIC 작업 지침

이 저장소는 단일 교차로 AReBIC과 VA 도로망의 교통·안전 실험을 Python과 Eclipse SUMO로 재현한다. 코드 변경의 기준은 [모형 설명](MODEL.md), [실행 안내](README.md), 원본 값에 고정된 회귀 테스트다. 사용자와 연구 문서에는 한국어를 쓰고, Python 식별자와 데이터 열 이름은 영어로 유지한다.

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
| VA 신호 탐색과 비교 | `arebic/va_plans.py`, `arebic/comparison.py` | 후보 6개, 시드별 수요 XML 바이트 일치, 선정안 재실행 결과 일치, 지체와 주행 거리에는 미도착 차량 포함 |
| 신호 입력과 탐색 | `arebic/transyt.py`, `arebic/optimize.py` | 현시 순서, 최소 녹색, 동일 수요 XML, 미도착·미출발 포함, 재실행 시 점수와 안전 지표 일치 |
| 병렬 실험과 예약 | `arebic/batch.py`, `arebic/metal.py`, `arebic/metal_bridge.m`, `arebic/reservations.metal` | 독립 프로세스와 출력 경로, CPU 대비 이벤트 순서와 목표 속도 대조 |
| 안전 분석 | `arebic/safety.py`, `arebic/ssam.py`, `arebic/assessment.py`, `arebic/build_ssam.py` | SUMO SSM과 SSAM 분리, 실제 콘솔로 이진 궤적·건수·빈 결과 검증 |
| 명령행과 웹 예제 | `arebic/__main__.py`, `arebic/examples.py`, `docs/` | README 명령과 화면의 예제가 일치 |

- 단위는 m, s, m/s로 통일한다. ft와 km/h는 입력 경계 또는 표시 단계에서만 변환한다. 시각은 TraCI의 시뮬레이션 시각을 쓴다.
- 단일 교차로의 검지기 번호는 S, E, N, W 순서로 각 접근로의 중앙선 쪽부터 1–12다. VA에서는 신호 교차로별로 번호를 매긴다. SUMO의 0번 차로는 바깥쪽이다. 신호 인덱스와 교차로 request 인덱스를 같다고 가정하지 않는다.
- CAV/CV 보급률을 바꿔도 같은 시드에서 출발 시각, OD, 차로, 희망 속도는 유지한다. 난수 스트림을 추가할 때 기존 추출 순서를 바꾸지 않는다.
- 기본 속도 안전 검사와 교차로 충돌 검사를 유지한다. 허가 없는 진입은 명시적으로 실패시킨다. 빈 표본의 평균은 JSON `null`로 기록한다.
- MATLAB의 기하 수치나 수요를 수정할 때는 출처와 단위, 차이를 MODEL.md와 테스트에 함께 남긴다. 복수 교차로, 버스 우선 또는 새로운 정책은 별도 시나리오나 모드로 추가한다.

## 추가 확인

- VA에서는 신호 교차로마다 실제 내부 차로에서 격자와 상충 관계를 구한다. 예약과 대기열은 교차로별로 관리하며 우선 통행 노드는 모든 방식에서 유지한다. 변환을 바꿀 때는 `MODEL.md`에 분할·접합 기준을 기록하고 `netconvert.log`, `sumo.log`, `network.json`과 실제 통행 경로를 확인한다.
- VA 제어를 변경하면 README의 두 도로망에서 `--compare --ssam --replay`를 실행하고 세 방식의 수요 지문, 차량 수 보존, 진입 허가, 충돌·강제 이동을 확인한다. 시드 통합 결과는 총 지체를 총 요청 수로, 상충 건수를 총주행 거리로 나눈다.
- `--workers`와 `--threads`를 구분한다. Metal이 없으면 GPU 검증을 건너뛴 사실을 보고한다. 요청된 GPU 작업을 자동으로 CPU로 바꾸지 않는다.
- McT7F9 예제 원문과 실행 파일, SSAM 압축 파일과 빌드 결과는 공개 트리에서 제외한다. SSAM의 빌드 입력 체크섬을 변경할 때 공식 저장소의 변경 내역과 파일 형식 호환성을 먼저 확인한다.
- SSAM의 0건은 콘솔의 분석 완료와 0건 메시지를 모두 확인한다. SUMO가 일부 상충 지점을 계산하지 못했을 때 경고를 보존한다. 실험 비교 시 시드, 관측 시간, 스텝과 교통량을 표시하고 상충과 실제 충돌을 따로 다룬다.

## 결과와 배포

- `runs/`는 로컬 실험 폴더다. 서로 다른 실험은 별도 출력 경로를 쓴다. 원본 연구 폴더, .mat, .inp, DLL, 논문, 개인 경로, 가상환경, 원본 로그를 커밋하지 않는다.
- 웹 예제는 루트에서 `python -m arebic.examples`로 재생성한다. 이 명령은 SSAM과 SUMO를 실행해 `docs/demo.js`와 `docs/comparison.js`를 갱신한다. 화면 코드나 스타일만 변경한 경우 `python -m arebic.examples --assets-only`로 HTML에 연결한 파일의 버전을 갱신한다. 재생성 후 `python -m unittest tests.test_examples -v`로 확인한다. 예제 수치를 손으로 편집하지 않는다.
- 공개 CSV는 README의 `--compare --replications 3` 명령 두 개를 새 출력 폴더에서 실행해 갱신한다. 각 `comparison.csv`를 LF 줄바꿈으로 저장해 `docs/va-trials.csv`와 `docs/district-trials.csv`를 교체하고 README의 표를 `comparison.json`의 `pooled`와 대조한다.
- GitHub Pages는 `main`의 `/docs`에서 배포된다. 공개 링크는 `https://ycanns.github.io/AReBIC/`을 사용하고 내부 파일은 상대 경로와 오프라인 열기를 유지한다. `node --check docs/viewer.js` 후 브라우저에서 세 도로망과 11개 예제 전환, 재생·탐색, 확대, 상충 이동, McT7F9 비교표, 두 VA 비교 링크와 CSV, 로컬 JSON 열기를 확인한다. 사용자가 선택한 파일은 브라우저 밖으로 보내지 않는다.
- 변경 파일과 `git diff --cached --check`를 검토한다. 실제 실행 결과와 추정치를 구분하고, VISSIM 수치 재현이나 실도로 안전을 근거 없이 주장하지 않는다.
