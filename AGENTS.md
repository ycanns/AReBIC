# CV_Sim 작업 지침

이 저장소는 단일 교차로 AReBIC 실험을 Python과 Eclipse SUMO로 재현한다. 코드 변경의 기준은 [모형 설명](MODEL.md), [실행 안내](README.md), 원본 값에 고정된 회귀 테스트다. 사용자와 연구 문서에는 한국어를 쓰고, Python 식별자와 데이터 열 이름은 영어로 유지한다.

## 환경과 검증

저장소 루트에서 Python 3.9 이상을 사용한다. 처음 실행할 때 다음 순서로 설치한다.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
sumo --version
netconvert --version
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
| 명령행과 웹 예제 | `arebic/__main__.py`, `arebic/examples.py`, `docs/` | README 명령과 화면의 예제가 일치 |

- 단위는 m, s, m/s로 통일한다. ft와 km/h는 입력 경계 또는 표시 단계에서만 변환한다. 시각은 TraCI의 시뮬레이션 시각을 쓴다.
- 검지기 번호는 S, E, N, W 순서로 각 접근로의 중앙선 쪽부터 1–12다. SUMO의 0번 차로는 바깥쪽이다. 신호 인덱스와 교차로 request 인덱스를 같다고 가정하지 않는다.
- CAV/CV 보급률을 바꿔도 같은 시드에서 출발 시각, OD, 차로, 희망 속도는 유지한다. 난수 스트림을 추가할 때 기존 추출 순서를 바꾸지 않는다.
- 기본 속도 안전 검사와 교차로 충돌 검사를 유지한다. 허가 없는 진입은 명시적으로 실패시킨다. 빈 표본의 평균은 JSON `null`로 기록한다.
- MATLAB의 기하 수치나 수요를 수정할 때는 출처와 단위, 차이를 MODEL.md와 테스트에 함께 남긴다. 복수 교차로, 버스 우선 또는 새로운 정책은 별도 시나리오나 모드로 추가한다.

## 결과와 배포

- `runs/`는 로컬 실험 폴더다. 서로 다른 실험은 별도 출력 경로를 쓴다. 원본 연구 폴더, .mat, .inp, DLL, 논문, 개인 경로, 가상환경, 원본 로그를 커밋하지 않는다.
- 웹 예제는 루트에서 `python -m arebic.examples`로 재생성한다. 이 명령은 `runs/demo`, `runs/half`, `runs/unequipped`, `runs/fixed`와 `docs/demo.js`를 갱신한다. 예제 수치를 손으로 편집하지 않는다.
- GitHub Pages는 `main`의 `/docs`에서 배포된다. 상대 경로와 오프라인 열기를 유지한다. `node --check docs/viewer.js` 후 브라우저에서 네 예제 전환, 재생·탐색, 확대, 로컬 JSON 열기를 확인한다. 사용자가 선택한 파일은 브라우저 밖으로 보내지 않는다.
- 변경 파일과 `git diff --cached --check`를 검토한다. 실제 실행 결과와 추정치를 구분하고, VISSIM 수치 재현이나 실도로 안전을 근거 없이 주장하지 않는다.
