# SUMO + AReBIC

**한국어** · [English](README.en.md)

[**VA 네 방식 비교**](https://ycanns.github.io/AReBIC/fourway.html) · [**부분망 결과**](https://ycanns.github.io/AReBIC/fourway.html?network=district) · [좌·우회전 동시 진입 장면](https://ycanns.github.io/AReBIC/?demo=single_requests&t=80&zoom=3)

[**주행 기록 비교하기**](https://ycanns.github.io/AReBIC/?demo=va_arebic) · [**VA 부분망 비교**](https://ycanns.github.io/AReBIC/?demo=district_arebic) · [모형과 MATLAB 이식 내역](MODEL.md) · [개발 지침](AGENTS.md)

- **Python과 Eclipse SUMO**로 단일 교차로와 VA 도로망의 교통 효율·안전 실험 실행. MATLAB, VISSIM, 원본 연구 폴더 없이 실행 가능
- 접근 차량의 위치와 목적지로 상충 지점 점유 시간 예측. 커넥티드 차량(CV)의 속도와 차로별 진입 순서 조정
- 단일 교차로 36개 이동, VA 전체망 51개 신호 교차로의 756개 이동 제어
- **[웹 뷰어 열기](https://ycanns.github.io/AReBIC/)**로 실제 SUMO 주행 기록 재생. 새 수요·시드 실험은 아래 명령으로 로컬 실행
- 단일 교차로에서 CV 보급률 100%, 50%, 0%와 두 고정 신호안 비교
- VA 전체망·부분망에서 302번 보정 후 기존형과 개선형을 같은 수요로 비교. 이전 도로망의 고정 신호·최적화 신호·기존형은 별도 제공
- **상충 위치 보기**로 사건의 시각과 위치 확인

**교차로별 재생** · [67번 진출부 대기행렬](https://ycanns.github.io/AReBIC/?demo=va_improved&junction=67) · [302번 차로 연결](https://ycanns.github.io/AReBIC/?demo=va_improved&junction=302) · [302번 충돌 원인 분석](VA302.md)

- 재생 중 차량 클릭으로 ID·속도 확인 및 추적. 최신 브라우저에서 1분 단위로 기록 로드
- **교차로 확대** 목록이나 지도에서 파란 원 선택 시 신호 교차로의 진입 전 정지율 표시. 보라색 마름모는 보정한 우선통행 교차로
- [32번](https://ycanns.github.io/AReBIC/?demo=va_arebic&junction=32) · [82번](https://ycanns.github.io/AReBIC/?demo=va_arebic&junction=82) · [335번](https://ycanns.github.io/AReBIC/?demo=va_arebic&junction=335)의 **수정 전 충돌 장면 보기**에서 충돌 전 8초간의 움직임 별도 재생
- **차량 많은 곳**으로 현재 반경 75 m 내 차량 수가 가장 많은 신호 교차로 탐색. 휠·핀치·+/−로 확대·축소, 드래그로 지도 이동

**[320번 교차로와 차량 v35의 궤적 보기](https://ycanns.github.io/AReBIC/?demo=district_requests&junction=320&t=80&vehicle=v35)** · [1시간 기록에서 차량 한 대 따라가기](https://ycanns.github.io/AReBIC/?demo=district_archive&t=180&vehicle=v1)

- 지도나 예약표에서 차량 선택. 해당 실행의 실제 궤적을 **민트색 실선**(지나온 경로)과 **분홍색 점선**(이후 경로)으로 구분
- **경로 전체 보기**와 **차량 따라가기** 전환. 재생 시각에 따라 두 경로의 경계 이동
- 확대·축소·이동 후에도 궤적과 그래프 유지. **차량 따라가기**로 다시 중앙에 배치하고 × 또는 Esc로 선택 해제
- **차량 주행 기록**의 공통 시간축에 속도(km/h, 위)와 가감속도(m/s², 아래) 표시
- [부분망 v35](https://ycanns.github.io/AReBIC/?demo=district_requests&junction=320&t=80&vehicle=v35)의 320번 교차로 통신 시작 74초, 허가 79초, 진입 81.5초. 시각이나 그래프 클릭 시 해당 장면에서 정지
- **구간 확대**로 전후 5초 확인 후 **전체 시간**으로 복귀
- [여러 교차로를 지나는 v1](https://ycanns.github.io/AReBIC/?demo=district_archive&t=319&vehicle=v1)의 목록에서 교차로 선택
- 기존 1시간 기록은 속도 차분으로 가감속도 계산, 제어기 첫 검지로 통신 시작 표시. 일반 차량은 최초 검지로 구분. 고정·최적화 신호에는 개별 허가 없음
- **네트워크 교통량**에서 실제 출발 대수와 선택 교차로 진입 대수를 최근 60초와 누적으로 표시. 첫 60초에는 경과 시간만 집계. 단일 교차로 자동 선택
- 위 부분망의 80초 시점 기준 최근 60초간 네트워크 115대, 320번 교차로 12대 진입
- **네트워크 밀도**는 전체 운행 차량 수를 내부 연결로 제외 차로 연장으로 나눈 값. 같은 시점에 139대 ÷ 87.825 km = 1.58대/차로·km
- 지도 배율과 무관하게 전체망 기준 유지. 이전 로컬 파일의 누락값은 –로 표시

## 출발지와 도착지별 수요 보기

[VA 전체망 30분 시점](https://ycanns.github.io/AReBIC/?demo=va_improved&t=1800&od=both) · [VA 부분망 1시간 시점](https://ycanns.github.io/AReBIC/?demo=district_improved&t=3600&od=both)

- **OD 수요**에서 출발지(O)·도착지(D)를 함께 표시하거나 한쪽만 선택
- **전체 보기**로 지도 맞춤. **지점별 표**에서 이름을 눌러 해당 지점 확대. 재생·되감기 시 원과 표 동시 갱신

| 원 표시 | 출발지(O) | 도착지(D) |
|---|---|---|
| 점선 테두리 | 전체 배정 대수 | 전체 배정 대수 |
| 실선 테두리 | 출발 요청 시각이 된 누적 대수 | 이곳이 목적지인 차량 중 출발 요청 시각이 된 누적 대수 |
| 안쪽 색칠한 면적 | 실제 출발한 대수 | 실제 도착한 대수 |

- 원 안의 숫자는 **실제 대수 / 누적 배정 대수**. 미도착에는 출발 대기와 운행 중 차량 모두 포함
- [집계 기준](MODEL.md#출발지와-도착지의-누적-수요)에 따른 시드 1 개선형 전체망 1,800초 실적은 요청 8,583대, 출발 8,249대, 도착 3,712대
- 부분망 3,600초 실적은 요청 6,494대, 출발 5,182대, 도착 3,770대

## VA 네 방식의 교통 효율과 SSAM 비교

[결합형 전체망 재생](https://ycanns.github.io/AReBIC/?demo=va_hybrid&junction=busy) · [결합형 부분망 재생](https://ycanns.github.io/AReBIC/?demo=district_hybrid&junction=busy) · [예약 방식과 회전 판정](MODEL.md#차량별-상류-예약과-협력-제어의-결합)

- **결합형**은 정지선 상류 최대 91.44 m부터 선두·후속 차량의 최초 요청, 진로, 위치, 속도와 가감속 기록
- 인접 교차로 대기열과 67번 진출 여유를 반영해 0.5초마다 차량별 통과 시각 재계산. 마지막 진입 차로의 선두에만 진입 허가
- 302번 보정망, 원 수요 100%, CV 배정 확률 50%, 시드 1·2·3, 3,600초, 0.5초 간격으로 네 방식 비교
- CPU, libsumo 1.29.0, SUMO 스레드 1개 사용. SSAM 3 기준 TTC 1.5초, PET 5초
- 기존형·협력형 보관 기록 12회와 요청 순서형·결합형 12회 사용. 망·시드별 수요·도로망·설정 XML 바이트 일치 확인
- 세 시드의 차량 수·상충 건수 합산. 요청당 지체에 미출발 대기와 종료 시점까지의 미완료 차량 지체 포함
- 상충률은 총주행 거리 1,000차량·km당 건수

| 망 | 방식 | 미출발 | 운행 중 | 도착 | 지체(초/요청) | SSAM 상충 | 상충률 |
|---|---|---:|---:|---:|---:|---:|---:|
| 전체망 | 기존형 | 5,679 | 24,406 | 21,128 | 757.18 | 53,918 | 185.16 |
| 전체망 | 협력형 | 3,544 | 18,757 | 28,912 | 427.97 | 31,316 | 82.39 |
| 전체망 | 요청 순서형 | 4,782 | 24,533 | 21,898 | 722.42 | 41,552 | 138.49 |
| 전체망 | 결합형 | 3,171 | 19,057 | 28,985 | 420.71 | 32,275 | 84.62 |
| 부분망 | 기존형 | 6,645 | 5,120 | 7,717 | 989.39 | 19,574 | 465.88 |
| 부분망 | 협력형 | 3,901 | 4,390 | 11,191 | 658.33 | 13,267 | 236.15 |
| 부분망 | 요청 순서형 | 6,026 | 4,511 | 8,945 | 880.23 | 15,008 | 318.50 |
| 부분망 | 결합형 | 3,651 | 4,360 | 11,471 | 633.11 | 14,478 | 251.18 |

- **요청당 지체는 결합형이 최소, 주행 거리당 상충은 협력형이 최소**
- 협력형 대비 결합형의 전체망·부분망 도착 각각 73대·280대 증가, 지체 1.70%·3.83% 감소, 상충률 2.72%·6.37% 증가. 증가분 대부분은 추돌형
- 전체망 시드 3은 결합형 434.91초, 협력형 416.40초로 합산 지체 순위와 반대
- 24회 모두 SUMO 충돌·강제 이동 0건. 협력형→결합형의 반경 30 m 이내 67번 추돌형은 전체망 0→1건, 부분망 1→1건. 302번 교차형은 전체망 0→2건, 부분망 0→3건
- 시드별 상충 유형과 긴급제동 경고는 로컬 결과 참조. 모의 궤적 기반 SSAM 상충만으로 실도로 사고율 변화 판단 불가
- **좌·우회전 병행 허가**를 결합형에 적용. [단일 교차로 v28과 v37](https://ycanns.github.io/AReBIC/?demo=single_requests&t=80&zoom=3)은 진출 차로가 다르고 예약 격자와 차체 궤적이 분리됐지만 기존 상충 표 때문에 우회전 차량이 좌회전을 6초간 대기
- 수정 후 두 차량 모두 78.5초 허가, 79.5초 진입. 동일 차로 합류와 실제 경로 중첩은 계속 차단
- VA 대조군은 이전 판정을 유지해 네 방식 비교에서 병행 허가만의 효과 분리 불가

### 결합형 실행과 재현

- 웹 결합형은 시드 1, CV 50%의 **별도 120초 예제**. 지도에서 신호 교차로 선택 시 예약표에 여섯 대 표시, 나머지는 표 안에서 스크롤
- [네 방식 비교 화면](https://ycanns.github.io/AReBIC/fourway.html)에서 전체 실험의 시드별 수치 또는 세 시드 합계 선택

```sh
python -m arebic --network va --hybrid --duration 120 --penetration 0.5 --replay --output runs/hybrid-demo
```

- [SSAM 콘솔 설치](#교통안전-분석) 후 새 경로에 두 망의 24회 실험 실행. 기존 결과만 검증할 때는 `--simulate` 생략 후 네 방식의 출력 루트 지정
- 각 경로 아래 `망/seed-번호/정책/` 생성. `--workers`로 동시 실행할 독립 실험 수 지정. 전체 궤적과 변환 중인 TRJ 파일에 여러 GB 필요

```sh
python -m pip install libsumo==1.29.0
python -m arebic.ssam
LIBSUMO_AS_TRACI=quiet python -m arebic.fourway --simulate --workers 3 \
  --baseline runs/study/base --improved runs/study/coop \
  --requests runs/study/request --hybrid runs/study/hybrid --output runs/study/report
```

- 로컬 `runs/study/report/fourway.csv`에 실행별 한 행 저장. 비교 화면용 `fourway.js`에는 실행 결과 24행과 합산 결과 8행 저장
- 웹 비교 화면 갱신 시 `--simulate` 생략 후 `--output docs` 지정. 저장소 `docs/`를 대상으로 만든 별도 분석표는 로컬 `runs/public-tables/`에 보관

## 상류에서 시작하는 차량별 예약

[단일 교차로](https://ycanns.github.io/AReBIC/?demo=single_requests) · [VA 전체망](https://ycanns.github.io/AReBIC/?demo=va_requests&junction=busy) · [VA 부분망](https://ycanns.github.io/AReBIC/?demo=district_requests&junction=busy) · [논문·코드 대조 결과](MODEL.md#통신-시작과-차량별-예약)

- 웹의 **AReBIC · 요청 순서**는 차량 단말기(OBU)와 노변 장치(RSE)의 통신 구간부터 차량별 계획 표시. [논문](https://doi.org/10.1016/j.ijdrr.2017.09.001)의 300 ft 적용
- 세 예제 모두 CV 100%, 시드 1, 120초. 기존 1시간 비교는 아래에서 별도 제공
- **OBU–RSE** 켜기 시 통신 가능 진입 차로는 파란색 바닥, 통신 시작점은 하늘색 선으로 표시
- **구간 맞춤**으로 정지선부터 최대 91.44 m 표시. 실제 범위는 차로 길이·연결 방식에 따라 달라짐
- **차량별 예약 순서**에 요청 시각·진로·거리·속도·가감속·진입 예정 시각을 매 스텝 표시. 번호 선택으로 차량 추적
- 후속 차량까지 미리 통과 시각 계획. 실제 진입 허가는 선두만 가능
- **좌회전 추적** 또는 **우회전 추적** 후 재생 시 주황색 방향지시등 점멸
- SUMO의 지시등이 꺼진 구간은 실제 진로·차로변경 이력으로 보완. 기존 VA 1시간 기록은 모두 추정
- 기존형·협력형은 마지막 진입 차로에서만 상류 차량별 계획 수립. 관측 가감속은 도착 예측에 미사용
- **요청 순서형**은 관측 가감속과 일대일 상류 차로 연결 반영. 67번 v75 관측 범위 28.13 m→91.44 m 연장. 일부 차로는 분기·신호 등으로 제한. 지정 대피 경로 우대 미적용
- VA 두 망의 1시간 검증에서 지체는 협력형 < 요청 순서형 < 기존형 순. 협력형과 기존 실험 결과 보존

```sh
python -m arebic --network single --orchestrate --replay --output runs/request-single
python -m arebic --network va --orchestrate --replay --output runs/request-va
python -m arebic --network district --orchestrate --replay --output runs/request-district
```

## 기존 AReBIC과 개선 AReBIC 비교

[전체망 v76](https://ycanns.github.io/AReBIC/?demo=va_improved&junction=67) · [부분망 v76](https://ycanns.github.io/AReBIC/?demo=district_improved&junction=67) · [전체망 302번](https://ycanns.github.io/AReBIC/?demo=va_improved&junction=302) · [부분망 302번](https://ycanns.github.io/AReBIC/?demo=district_improved&junction=302)

- **302번 보정 후 18회 모두 SUMO 충돌·강제 이동 0건**
- 이번 개선형의 67번 반경 30 m 추돌형 상충은 전체망 0건, 부분망 1건. v76에서 두 대 이상 연속 서행한 시간은 두 망 모두 0초
- 직전 개선형 대비 요청당 지체는 전체망 3.9%, 부분망 1.5% 증가
- 302번 보정망에서 **세 제어기 × 두 망 × 세 시드 = 18회** 실행. 원 수요 100%, CV 배정 확률 50%
- CPU와 libsumo 1.29.0 사용. 빈 도로에서 3,600초간 0.5초 간격으로 모의. SSAM 3 기준 TTC 1.5초, PET 5초
- 같은 망·시드에서 세 제어기의 도로망·수요·SUMO 설정 XML 바이트 일치. 출발 요청과 경로는 이전 실험(`6ce28c4`)과 동일

| 구분 | 제어 방식 |
|---|---|
| 기존형 | 기존 AReBIC(`3d177ad`)의 교차로별 예약과 후미 보호 |
| 직전 개선형 | 시공간 예약, CV 접근 속도, 신호 협력, 67번 차로 유지와 안전거리 안내 |
| 이번 개선형 | 직전 개선형에 v76 차로별 진출 공간 확인과 하류 102번 우선순위 조정 추가 |

- 기존형과 이번 개선형의 차이는 여러 기능을 포함. **v76 제어의 추가 효과는 직전·이번 개선형 간 비교**
- 두 개선형 모두 일반 차량도 67번 차로 유지·안전거리 안내를 따르는 것으로 가정. 목표 속도는 CV에만 전송
- 시드 1·2·3 합계 기준. 평균·비율은 분자와 분모를 각각 합산 후 계산. 최대 대수는 세 실행 중 최고값
- 뷰어에서 **시드 1~3 · 합산**으로 같은 결과 확인. 지도와 개별 차량은 시드 1만 재생

### 교통 효율성과 안전성

| 지표 | 전체망 기존 | 직전 | 이번 | 부분망 기존 | 직전 | 이번 |
|---|---:|---:|---:|---:|---:|---:|
| 출발 요청(대) | 51,213 | 51,213 | 51,213 | 19,482 | 19,482 | 19,482 |
| 미출발 | 5,679 | 3,346 | 3,544 | 6,645 | 3,799 | 3,901 |
| 종료 시 운행 중 | 24,406 | 18,487 | 18,757 | 5,120 | 4,398 | 4,390 |
| 도착 | 21,128 | 29,380 | 28,912 | 7,717 | 11,285 | 11,191 |
| 요청당 지체(초) | 757.18 | 411.99 | 427.97 | 989.39 | 648.60 | 658.33 |
| 신호 진입 전 정지율(%) | 52.39 | 38.26 | 38.31 | 46.97 | 35.44 | 35.37 |
| 주행 거리(대·km) | 291,193.5 | 382,579.4 | 380,115.4 | 42,014.7 | 56,662.0 | 56,181.5 |
| SSAM 전체 상충(건) | 53,918 | 30,866 | 31,316 | 19,574 | 13,776 | 13,267 |
| 1,000대·km당 전체 | 185.16 | 80.68 | 82.39 | 465.88 | 243.13 | 236.15 |
| 1,000대·km당 추돌형 | 176.01 | 67.68 | 69.96 | 451.87 | 214.18 | 208.18 |
| 1,000대·km당 교차형 | 3.76 | 6.78 | 6.57 | 5.52 | 14.45 | 14.22 |
| 1,000대·km당 차로변경형 | 5.39 | 6.22 | 5.85 | 8.50 | 14.49 | 13.74 |
| SUMO 충돌(건) | 0 | 0 | 0 | 0 | 0 | 0 |
| 강제 이동(건) | 0 | 0 | 0 | 0 | 0 | 0 |

- 요청당 지체에 출발 대기, 미출발 대기, 운행 중 시간 손실 포함. 도착은 한 시간 내 통행을 마친 차량만 집계
- 1,000대·km당 상충률의 분모에 미도착 차량 주행 거리 포함. 궤적 기반 대리 지표인 SSAM 상충과 SUMO 검출 충돌은 별도 집계
- **기존형 대비 이번 개선형**의 전체망·부분망 도착 각각 36.8%·45.0% 증가, 요청당 지체 43.5%·33.5% 감소
- 주행 거리당 전체 상충 55.5%·49.3% 감소. 추돌형 감소가 주원인. 교차형과 차로변경형 상충률은 두 망 모두 증가
- **직전 개선형 대비 이번 개선형**의 도착은 전체망 1.6%, 부분망 0.8% 감소. 거리당 상충은 전체망 2.1% 증가, 부분망 2.9% 감소
- 전체망 처리량과 지체 우선 시 직전 개선형이 유리

### 67번 진출부 v76의 대기행렬

- v76은 28.89 m 길이의 두 차로. 직전 개선형은 102번 접근 대기열을 반영했지만 v76으로 허가한 차량과 움직이는 저속열을 함께 계산하지 않음
- 이번 개선형은 67번에서 101번을 거쳐 102번까지 차로별 여유 계산. 세 차량 공간 미만이면 해당 차로 신규 허가 보류
- 네 차량 공간 이상 확보 또는 저속 차량 소멸 시 보류 해제. 하류에서도 해당 차로의 대기 순위 상향. [거리와 허가 기준](MODEL.md#v76-진출-여유와-102번-신호-협력) 참조

| 지표 | 전체망 기존 | 직전 | 이번 | 부분망 기존 | 직전 | 이번 |
|---|---:|---:|---:|---:|---:|---:|
| v76 통과(회) | 3,003 | 5,129 | 4,831 | 2,832 | 5,540 | 5,528 |
| 평균 통과시간(초) | 2.460 | 2.481 | 2.374 | 2.428 | 2.496 | 2.380 |
| 2대 이상 저속열 시간(초) | 0.0 | 34.0 | 0.0 | 0.0 | 19.5 | 0.0 |
| 한 차로 최대 저속열(대) | 0 | 3 | 1 | 0 | 4 | 1 |
| 저속 시간(대·초) | 0.0 | 132.0 | 5.5 | 0.0 | 64.0 | 27.5 |
| 정지 시간(대·초) | 0.0 | 23.5 | 0.0 | 0.0 | 6.5 | 5.5 |
| 진출 여유 부족 시간(초) | 0.0 | 0.5 | 0.0 | 0.0 | 0.0 | 0.0 |
| 교차로 내부까지 밀린 시간(초) | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| v76 관련 추돌형(건) | 1 | 11 | 4 | 0 | 6 | 5 |
| 그중 67번 반경 30 m 이내 | 1 | 6 | 0 | 0 | 4 | 1 |
| 67번 진입(회) | 3,081 | 5,211 | 4,917 | 2,917 | 5,633 | 5,618 |
| 67번 진입 전 정지율(%) | 92.15 | 36.52 | 31.40 | 94.82 | 37.78 | 37.77 |
| 67번 종료 시 미진입(회) | 54 | 25 | 25 | 54 | 29 | 26 |
| 102번 진입(회) | 3,106 | 5,219 | 4,919 | 2,941 | 5,643 | 5,619 |
| 102번 진입 전 정지율(%) | 7.89 | 6.48 | 6.81 | 6.77 | 6.24 | 6.53 |
| 67번 반경 30 m 추돌형(건) | 24 | 6 | 0 | 21 | 5 | 1 |
| 진입 1,000회당 30 m 추돌형 | 7.79 | 1.15 | 0.00 | 7.20 | 0.89 | 0.18 |
| 67번 반경 100 m 추돌형(건) | 4,033 | 103 | 61 | 4,028 | 85 | 95 |

- 저속열 시간은 한 차로에서 1.4 m/s 이하 차량 두 대 이상이 7.26 m 이하 순간격으로 이어진 시간. 저속 차량·초에는 단독 서행도 포함
- 최소 TTC 시점에 한 대 이상이 v76에 있으면 v76 관련 추돌형으로 분류. 반경 30 m 범위는 최소 PET 좌표로 판정
- 67번 정지율은 진입 차로 끝 30.48 m 이내에서 0.1 m/s 이하로 관측된 뒤 진입한 횟수를 실제 진입 횟수로 나눈 값
- **직전→이번 개선형**에서 v76 저속열 지속 시간은 전체망 34초, 부분망 19.5초에서 모두 0초로 감소. 단독 서행은 여전히 관측
- v76 진입 1,000회당 관련 추돌형은 전체망 2.14→0.83건, 부분망 1.08→0.90건
- 기존형은 v76 통과량이 적고 저속열 없음. 기존형 대비 이번 개선형의 v76 관련 추돌형 건수는 두 망 모두 증가
- 직전 개선형 대비 v76 통과량은 전체망 5.8%, 부분망 0.2% 감소. 67번 진입 전 정지율은 전체망 5.12%p 하락, 부분망은 거의 동일
- 102번 정지율은 전체망·부분망 각각 0.33%p·0.29%p 상승. 부분망 67번 추돌형은 반경 30 m에서 5→1건, 100 m에서 85→95건
- 세 방식 모두 교차로 내부까지 정지 행렬이 밀린 시간 0초. 대기행렬 감소로 내부 역류가 해소됐다고 판단할 근거 없음

### 302번 교차로의 충돌 원인과 보정

- 이전 전체망 개선형 시드 3에서 **1,555초**에 정지 차량의 내부 차로변경 중 측면 충돌. **2,244초**에 각자 차로를 유지하며 서행하던 두 차량 중첩. 모두 344→347과 349→348 사이에서 발생
- 원본 INP에 두 경로 우선권 직접 지정 없음. 다섯 차로 연결과 344→347이 직진 두 차로에 양보하는 SUMO 규칙 유지
- 직진 내부 차로변경 제한, 344 접근부의 내부 대기 지점 제거, 두 경로 중첩 구간 명시. [원본 대조와 동시 접근 검증 12회](VA302.md) 참조

| 지표 | 전체망 기존 | 직전 | 이번 | 부분망 기존 | 직전 | 이번 |
|---|---:|---:|---:|---:|---:|---:|
| 349→348 통과(회) | 2,450 | 3,032 | 2,789 | 2,339 | 2,723 | 2,698 |
| 344→347 통과(회) | 377 | 403 | 353 | 425 | 462 | 401 |
| 349→348 내부 정지(대·초) | 873.0 | 457.0 | 732.5 | 379.5 | 410.5 | 423.5 |
| 344→347 내부 정지(대·초) | 560.5 | 293.0 | 730.0 | 242.0 | 736.5 | 708.5 |
| 반경 30 m 교차형 상충(건) | 2 | 0 | 0 | 1 | 1 | 0 |
| 반경 30 m 충돌(건) | 0 | 0 | 0 | 0 | 0 | 0 |

- 통과는 내부 차로부터 해당 진출 도로까지 연속 관측된 횟수. 충돌로 강제 이동된 차량 제외
- 내부 정지 시간은 해당 차로의 모든 차량·초 합산. 교차형 상충과 SUMO 충돌은 302번 중심 반경 30 m 기준
- **도로망 변경 영향**은 직전 개선형으로 302번 보정 전후 비교. 보정 전은 `6ce28c4` 당시 로컬 궤적과 SSAM 결과 재집계
- 전체망 직진 2,888→3,032회, 양보 방향 377→403회, 내부 정지 합계 2,099.5→750.0대·초. 기존 두 충돌은 재발 없음
- 부분망 직진 2,478→2,723회, 양보 방향 539→462회, 내부 정지 합계 1,180→1,147대·초
- 보정망에서 v76 제어 추가 후 전체망 302번 두 이동의 내부 정지 합계 750.0→1,462.5대·초 증가. 302번에는 직접 제어하는 신호가 없으며 같은 수요에서도 도착 순서와 대기열 변동 가능
- 직전→이번 개선형에서 299·300번 반경 30 m 교차형 상충은 전체망 2→1건, 부분망 0→2건. 18회 모두 SUMO 충돌 0건
- 세 시드에서 관측한 결과로 한정. 실제 운전자 순응률, 통신 지연, 다른 수요 수준, 실도로 사고 감소 효과는 미검증

### 개선형 재현

- 설치와 [SSAM 콘솔 준비](#교통안전-분석) 후 새 실험 폴더 사용. 첫 연구 명령으로 두 망의 기존형·이번 개선형 12회 실행 후 다음 명령으로 같은 보정망의 직전 개선형 6회 추가
- 분석표는 `runs/va-meter/`와 `runs/va-report/`에 저장. 웹 뷰어·주행 기록 갱신 시에만 첫 명령에 `--publish` 추가 후 다음 명령의 출력 경로를 `--output docs`로 변경

```sh
python -m pip install libsumo==1.29.0
python -m arebic.ssam
LIBSUMO_AS_TRACI=quiet python -m arebic.upgrade --run-baseline --before runs/va-base --after runs/va-meter --workers 3
LIBSUMO_AS_TRACI=quiet python -m arebic.exits --baseline runs/va-base --previous runs/va-prev --improved runs/va-meter --run-previous --workers 3 --output runs/va-report
```

- 저장 결과 분석 시 `--run-baseline`을 `--analyze-only`로 교체하고 `--run-previous` 생략
- 단일 실행에서 `--network va --mode arebic`에 `--improved --guard67 warning` 추가 시 직전 개선형, `--improved`만 추가 시 이번 개선형(`queue`) 선택. 부분망은 `--network district`
- [모형 설명](MODEL.md)과 [검증 지침](AGENTS.md) 참조

## 설치와 첫 실행

- macOS 또는 Linux와 Python 3.9 이상 필요. macOS Apple Silicon, Python 3.9.6, SUMO 1.29.0에서 검증

```sh
git clone https://github.com/ycanns/AReBIC.git
cd AReBIC
python3 -m venv .venv
. .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m arebic --duration 120 --seed 1 --replay --output runs/demo
```

- 저장소와 가상환경이 있으면 프로젝트 루트에서 `.venv/bin/python -m arebic --replay --output runs/demo` 실행
- 설치 패키지에 SUMO와 netconvert 포함. 호환 패키지가 없으면 [SUMO 설치 안내](https://sumo.dlr.de/docs/Installing/index.html)대로 1.29.0 설치 후 `sumo`·`netconvert`를 PATH에 추가하고 같은 버전의 `traci`·`sumolib` 설치. TraCI는 로컬 소켓 사용
- **결과 보기**는 [웹 뷰어](https://ycanns.github.io/AReBIC/) 또는 로컬 `docs/index.html`의 **기록 열기**에서 `runs/demo/replay.json` 선택. 파일은 브라우저 안에서 처리
- 실시간 관찰은 그래픽 환경에서 아래 명령 실행

```sh
python -m arebic --gui --duration 300 --penetration 0.5 --scale 0.4 --output runs/gui
```

- `scenario.sumocfg`만 열면 SUMO 내장 고정 신호 동작. 매 스텝 Python 제어를 적용하는 AReBIC은 `python -m arebic`으로 시작

## 실험 설정

| 옵션 | 기본값 | 의미 |
|---|---:|---|
| `--mode` | `arebic` | 단일 교차로 기본값. VA는 기본 `fixed`, 예약 제어는 `--mode arebic` |
| `--orchestrate` | 꺼짐 | 차량별 요청 순서와 관측 가감속 반영. 세 망에서 CPU로 실행하며 기존형과 협력형은 별도 보존 |
| `--hybrid` | 꺼짐 | VA에서 차량별 상류 예약, 시공간 예약과 인접 교차로 협력 및 분리 회전 병행 허가를 결합. CPU 전용 |
| `--improved` | 꺼짐 | VA에서 개선 AReBIC 사용. 고정·최적화 신호나 Metal과 동시 사용 불가 |
| `--duration` | 120 | 실행할 정수 초. 3,610초가 원 실험 길이 |
| `--step` | 0.5 | 관측 간격, 0.1, 0.2, 0.5, 1.0초 중 선택 |
| `--seed` | 1 | 수요 생성과 SUMO의 난수 시드 |
| `--scale` | 1 | 원본 OD 대수의 배율. 예를 들어 0.4는 40% |
| `--penetration` | 1 | CV로 배정할 확률, 0부터 1까지 |
| `--output` | `runs/<mode>` | 결과 폴더. VA는 도로망 이름을 사용. 실험별로 구분 |
| `--gui`, `--replay` | 꺼짐 | SUMO GUI를 열거나 웹 재생용 기록 저장 |

- `--penetration 0`에서도 전 차량 위치·목적지 관측 후 가상 신호로 진입 제어. 일반 차량에 속도 명령 미전송
- 별도 비교군 `--mode fixed`는 진입 예약·속도 명령 모두 미사용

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

- 두 VA 망은 원본 `va_area.inp`의 방향별 링크·차로 연결과 `1.fma`의 57개 존 간 첫 한 시간 통행량으로 구성
- 배율 적용 전 전체망 17,071대/시간, 부분망 6,494대/시간. 수요는 첫 한 시간만 발생
- 신호 주기·운전 행태·경로 배정은 SUMO용 가정. 단일 교차로 4현시와 VA 차로별 신호안은 별도 탐색. [변환 과정과 한계](MODEL.md#va-도로망-변환) 참조

## 고정 신호·최적화 신호·기존 AReBIC 비교

- **299·300번 복원 전** `b75ff4d`의 실험 기록. 위 복원망과 직접 대조하면 도로망·제어기 변경 효과가 함께 반영됨

[VA 전체망 비교](https://ycanns.github.io/AReBIC/?demo=va_archive) · [VA 부분망 비교](https://ycanns.github.io/AReBIC/?demo=district_archive)

- 기준 수요 100%, **시드당 1시간** 실행. 기본 화면은 시드 1, 0.5초 간격의 30분 시점
- 지도 위치와 시각을 유지하며 고정 신호·최적화 신호·당시 기존형 전환. **시드 1~3 · 합산**은 비교표만 변경
- 전체망 **SUMO 충돌 직전 보기**로 해당 실행의 충돌 3초 전 이동

| 제어 방식 | VA 신호 교차로의 동작 |
|---|---|
| 고정 신호 | 진입 차로마다 녹색 12초, 황색 3초, 전적색 3초를 배정한다. |
| 최적화 신호 | 차로별 녹색을 동일하게 또는 경로 수요에 비례해 배분한다. 평균 녹색 8·12·16초의 여섯 후보 중 충돌과 강제 이동이 없고 총 지체가 가장 작은 안을 고른다. 전부 탈락한 시드만 수요 비례 여덟 안을 추가한다. |
| AReBIC | 각 교차로가 독립적으로 경로별 격자 점유를 예약한다. 진출 차로의 여유를 확인해 차로별 선두에 진입을 허가한다. CV에만 속도 명령을 보낸다. |

- 망별 세 방식의 시드·수요 배율·CV 보급률·출발 요청 시각·경로 동일. 실행마다 수요 XML 바이트와 SHA-256 확인
- 혼잡에 따라 실제 진입 차로와 출발 시각 변동 가능. 동일 표본으로 탐색과 평가 수행. 비신호 교차로에 같은 SUMO 우선통행 규칙 적용

### 세 시드의 결과

- 빈 도로에서 시드 1~3 각각 3,600초간 실행. CV 배정 확률 50%, 관측 간격 0.5초
- 시드당 출발 요청 전체망 17,071대·부분망 6,494대. 아래 대수·건수는 세 실행 합계

| 도로망 | 방식 | 요청 | 미출발 | 운행 중 | 도착 | 요청당 지체(초) | SSAM 상충 | 1,000대·km당 상충 | SUMO 충돌 | 강제 이동 |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 전체망 | 고정 신호 | 51,213 | 12,070 | 24,797 | 14,346 | 1,060.15 | 66,812 | 279.22 | 7 | 7 |
| 전체망 | 최적화 신호 | 51,213 | 10,169 | 24,143 | 16,901 | 959.07 | 74,363 | 282.29 | 0 | 0 |
| 전체망 | AReBIC | 51,213 | 5,580 | 24,410 | 21,223 | 746.29 | 53,687 | 182.62 | 2 | 2 |
| 부분망 | 고정 신호 | 19,482 | 9,795 | 5,353 | 4,334 | 1,344.25 | 16,249 | 609.77 | 0 | 0 |
| 부분망 | 최적화 신호 | 19,482 | 7,104 | 4,808 | 7,570 | 1,033.55 | 22,658 | 539.44 | 0 | 0 |
| 부분망 | AReBIC | 19,482 | 6,590 | 5,011 | 7,881 | 979.59 | 19,757 | 463.06 | 0 | 0 |

- **전체망** 기존형의 요청당 지체는 고정·최적화 신호보다 각각 29.6%·22.2% 감소, 거리당 SSAM 상충은 34.6%·35.3% 감소
- 1,000대·km당 교차형은 기존형 15.75건으로 고정 신호 7.22건과 최적화 신호 7.39건보다 많음. SUMO 충돌이 없었던 방식은 최적화 신호
- **부분망**은 도로망 불변. 수요와 도로 파일 대조 후 고정·최적화 신호 결과 재사용, 공통 제어기가 바뀐 기존형 재실행
- 기존형은 최적화 신호 대비 요청당 지체 5.2%, 거리당 상충 14.2% 감소
- **전체망 선정안**은 시드 순으로 수요 비례 12초, 수요 비례 15초, 균등 16초. 시드 2에서만 모든 기본 후보에서 충돌해 수요 비례 6·7·9·10·11·13·14·15초 추가 평가
- 부분망은 세 시드 모두 수요 비례 16초. 탐색과 평가에 같은 수요를 써 독립 검증에 해당하지 않음
- **이전 신호안 대조 실험**은 같은 수요와 수정한 전체망에서 수요 비례 8초 안 재실행. 도착 15,287대, 요청당 지체 1,034.67초, 1,000대·km당 상충 315.88건
- 시드 2·3에서 각각 1건 충돌해 탈락. 시드 3의 탐색과 SSAM용 재실행에서 같은 차량 쌍의 충돌 시각이 2.5초 차이, 도착도 5,108대와 5,095대로 차이
- SSAM 추가 반복에서 5,095대와 상충 내역 재현. 이 대조 실험은 표에서 제외
- 총 지체는 출발 대기와 SUMO 시간 손실의 합. 미출발은 요청부터 종료까지의 대기 포함
- 지체의 분모는 총 요청 수, 상충률의 분모는 미도착 차량까지 포함한 총주행 거리
- 1시간 뒤에도 미출발·운행 차량 다수. 관측 종료 시점까지의 지표로 모든 차량의 최종 통행 시간이나 실제 사고 위험을 판단할 수 없음

### 충돌 원인과 수정 결과

- [원본 연결과 양보 규칙 대조](MODEL.md#va-도로망-변환)에서 보정 근거 확인. 수정 전 기준은 `cda536a`의 SUMO 충돌 로그와 시드별 결과
- 세 곳 모두 SUMO 우선통행 규칙을 따르는 비신호 교차로. 모든 방식에 같은 보정 적용. 충돌 감지·강제 이동 설정 유지

| 교차로 | 수정 전 AReBIC 충돌 | 확인한 원인과 수정 |
|---|---:|---|
| [32번](https://ycanns.github.io/AReBIC/?demo=va_archive&junction=32) | 2 | 평행 분기로 처리된 경로가 변환 과정에서 서로 겹쳤다. 바깥 분기를 오른쪽으로 두 차로 폭인 7 m 옮겼다. |
| [82번](https://ycanns.github.io/AReBIC/?demo=va_archive&junction=82) | 6 | 분기 직전 내부 차로 변경으로 정지한 차량들이 겹쳤다. 해당 내부 연결에서만 승용차의 오른쪽 차로 변경을 막았다. |
| [335번](https://ycanns.github.io/AReBIC/?demo=va_archive&junction=335) | 5 | 내부 대기 공간 5.99 m가 차량과 간격에 필요한 7.26 m보다 짧았다. 두 회전 모두 진입 전에 양보하도록 했다. |

- 보정 후 전체망 9회 실행에서 세 지점의 충돌 모두 0건
- 기존형 시드 1의 269번 분기에서 2,987초와 2,992.5초에 내부 차로변경 중 같은 차량을 상대로 측면 충돌
- 고정 신호에서 132·133번 각 1건, 241번 4건, 접근 도로 `v251_0` 1건 잔존
- 기존형 보정 전후 도착 18,983→21,223대, 요청당 지체 829.64→746.29초, 충돌 13→2건
- 거리당 전체 상충은 165.40→182.62건으로 **10.4% 증가**. 추돌형 140.18→161.89건, 교차형 20.20→15.75건. 도로 보정과 제어기 변경 영향이 모두 포함됨

### 기존 AReBIC 차량은 모두 정지하는가

- 모든 차량에 일시정지 의무 없음. 차로 끝 30.48 m 이내부터 진입 직전까지 0.5초 간격 관측 중 한 번이라도 0.1 m/s 이하면 정지로 집계
- 같은 차량도 교차로 진입마다 각각 집계. 종료 시 미진입 접근은 정지율에서 제외

| 전체망 · 시드 1~3 | 진입 | 정지 후 진입 | 무정지 진입 | 정지율 | 구역 내 미진입 |
|---|---:|---:|---:|---:|---:|
| 고정 신호 | 76,513 | 59,167 | 17,346 | 77.3% | 2,391 |
| 최적화 신호 | 89,516 | 56,608 | 32,908 | 63.2% | 2,408 |
| AReBIC | 110,980 | 57,783 | 53,197 | 52.1% | 1,599 |

- [228번](https://ycanns.github.io/AReBIC/?demo=va_archive&junction=228)과 [229번](https://ycanns.github.io/AReBIC/?demo=va_archive&junction=229)의 가득 찬 11.4 m 연결 도로에 진입하려는 두 허가가 내부 차량의 출구를 서로 차단
- 시드 1 마지막 허가는 각각 855.5초·863초. 도로만 수정한 대조군도 870초·889초에 중단
- 진출 차로 여유 확인과 진입 전 정지 차량의 대기 순번 복귀 후 세 시드 모두 두 지점에서 종료 전 4초 이내까지 진입 지속. 총 진입은 각각 241→2,024건, 457→2,990건
- [67번](https://ycanns.github.io/AReBIC/?demo=va_archive&junction=67)에서 3,042건 중 2,771건 정지. 정지율 59.6%→91.1%, 시드 1의 30.48 m 검지 후 첫 허가까지 중앙값 11초→49초
- 상충 차량 후미 이탈 대기와 대기열 영향. 전체망 기존형 정지율 47.9%→52.1% 증가. 일부 지점 장기 정체 해소 후에도 다른 지점의 무정지 통행 보장 불가

### 한 시간 실험 재현

- 보관 기록 재현은 당시 코드 `b75ff4d` 사용. 현재 코드로 아래 명령 실행 시 복원망의 새 3종 실험 생성. 웹의 3종 실험은 복원 전 기록 유지
- [SSAM 콘솔 설치](#교통안전-분석) 후 새 출력 폴더와 수십 GB의 여유 공간 준비
- 공개 실험의 탐색·평가 모두 CPU와 [libsumo](https://sumo.dlr.de/docs/Libsumo.html) 1.29.0 사용. 일반 TraCI 소켓 결과와 다를 수 있어 동일 환경 권장
- `python -m arebic.ssam`은 압축 FCD 변환을 가속하는 선택적 C++14 빌드. Expat·zlib 필요. 생략 시 Python 변환기 사용

```sh
python -m pip install libsumo==1.29.0
python -m arebic.ssam
LIBSUMO_AS_TRACI=quiet python -m arebic --network va --compare --replications 3 --ssam-only --workers 4 --duration 3600 --scale 1 --penetration 0.5 --output runs/hour/va
LIBSUMO_AS_TRACI=quiet python -m arebic --network district --compare --replications 3 --ssam-only --workers 4 --duration 3600 --scale 1 --penetration 0.5 --output runs/hour/district

```

- 망별 `comparison.csv`에 9개 실행, `comparison.json`의 `pooled`에 가중 합산 결과 저장. 시드별 `search/optimization.csv`에 기본 6개와 필요 시 추가 8개 후보 기록
- 3종 실험을 별도 게시할 때만 `python -m arebic.hourly --root runs/hour`로 `docs/hour.js`와 궤적 갱신. 게시한 도로망 버전에 맞게 화면 설명 수정
- 짧은 시험은 한 망에서 `--replications 3` 생략, `--duration 120 --replay` 지정 후 별도 폴더에 실행
- **기록 열기**에서 `comparison.replay.json`을 골라 세 방식 비교. 장시간 실험은 단일 JSON 용량이 커 분 단위 재생 권장

### 한 시간 웹 뷰어 갱신

- 새 `--replay` 파일에는 교통량·차로 연장·출발지·도착지 집계 포함. 1시간 재생 기록 교체 시 같은 실행의 교통량, 차량별 사건, OD 수요 순으로 갱신
- 세 방식은 `--archive`, 복원망 기존형과 개선형은 각각 `--baseline`·`--improved`에 실제 실행 경로 지정. 변경하지 않은 실험은 분별 파일 60개 해시가 모두 일치할 때만 경로 생략 가능

```sh
python -m arebic.traffic --archive runs/hour --baseline runs/va-base --improved runs/va-meter --workers 3
python -m arebic.vehicle_events --archive runs/hour --baseline runs/va-base --improved runs/va-meter --workers 3
python -m arebic.endpoints --archive runs/hour --baseline runs/va-base --improved runs/va-meter
python -m arebic.examples --assets-only
```

- 교통량은 `fcd.xml.gz`와 도로망으로 집계. 차량별 사건은 AReBIC 제어기의 `events.csv`, 고정·최적화 신호는 FCD 차로 전환으로 확인
- OD 집계에는 로컬 수요·도로망 XML, `all_tripinfo.xml`, `tripinfo.xml` 사용. 매 시점의 출발·도착 대수를 재생 기록과 대조

## 멀티코어와 GPU

```sh
python -m arebic --seed 1 --replications 8 --workers 4 --duration 120 --output runs/seeds
python -m arebic --threads 2 --duration 120 --output runs/threads
python -m arebic --gpu --duration 120 --ssam --replay --output runs/metal
```

- 반복 실험은 `--workers` 권장. 첫 명령은 시드 1~8을 최대 네 프로세스에서 실행해 각 `seed-숫자/`와 `batch.csv`·`batch.json` 생성
- 반복 횟수 생략 시 작업자 수만큼 실행. 최적화 시 작업자별 별도 신호안 평가. 매번 새 출력 경로 사용
- `--threads`는 [SUMO 내부의 실험적 병렬 처리](https://sumo.dlr.de/docs/FAQ.html#can_sumo_be_run_in_parallel_on_multiple_cores_or_computers)로 기본값 1. 작업자 수와 스레드 수의 곱, 디스크와 메모리 여유 고려. 짧은 단일 실행은 병렬화 시 더 느려질 수 있음
- `--gpu`와 `--backend metal`은 동일. Apple Silicon Mac과 Xcode Command Line Tools 필요. Metal 초기화 실패 시 오류 표시
- GPU는 매 스텝 AReBIC의 **차로·격자 예약 시각** 계산. CPU는 SUMO 차량 이동·진입 허가 검사·SSAM 분석 담당
- VA에서 `--mode arebic --gpu` 사용 가능. `--compare --gpu`는 세 방식 중 AReBIC에만 Metal 사용. 위 예시의 `--ssam`은 아래 설치 후 사용하거나 생략
- Apple M6에서 3,610초 기준 실행의 CPU·Metal `events.csv` 바이트 일치. GPU 호출 7,183회, 재계산 포함 차량 요청 1,005,349건
- `summary.json`에 장치와 실행 건수 기록. 처리 속도는 하드웨어·수요에 따라 달라짐

## 교통안전 분석

- `--safety`는 [SUMO SSM](https://sumo.dlr.de/docs/Simulation/Output/SSM_Device.html)을 켜고 `ssm.xml`·`ssm.csv` 생성
- `--ssam`은 SSM을 켜고 [미국 교통부 SSAM 3](https://github.com/usdot-jpo-codehub/SSAM) C++ 콘솔로 같은 주행 궤적 별도 분석. macOS에서 C++14 컴파일러와 curl 준비 후 아래 명령 한 번 실행

```sh
python -m arebic.build_ssam
python -m arebic --duration 120 --step 0.1 --ssam --replay --output runs/safety
```

- 장시간 VA 실험은 메모리 절약을 위해 `--ssam-only` 사용. TTC 1.5초·PET 5초 적용, SSM 전용 열은 공란 유지. SUMO 충돌과 강제 이동은 계속 수집
- 3,600초 이상 VA 실험은 `fcd.xml.gz`로 저장. 분석 성공 후 재생성 가능한 `vehicles.trj` 삭제. `vehicles.ids.json`·압축 궤적·SSAM 결과 보존
- 빌더에서 공식 `SSAMDLL.zip`의 SHA-256 확인 후 Windows DLL 선언을 제외해 로컬 `build/arebic-ssam` 생성. 원본 소스·실행 파일 배포 제외
- 보유 파일은 `--archive /path/to/SSAMDLL.zip`으로 지정하거나 `SSAM_BIN`에 호환 콘솔 절대 경로 지정. 이용·배포 조건은 [원 저장소](https://github.com/usdot-jpo-codehub/SSAM) 참조

| 결과 | 해석 |
|---|---|
| `ssm.csv` | 차량 쌍별로 겹치는 관측을 병합한 상충, 최소 TTC·PET와 최대 요구 감속도 DRAC |
| `fcd.xml`, `vehicles.trj`, `vehicles.ids.json` | SUMO 주행 궤적, SSAM 3.0 이진 궤적, 원래 차량·도로 ID 대응표 |
| `ssam.csv`, `ssam.log` | 공식 콘솔의 상충 목록과 실행 로그. 상충이 없으면 콘솔은 CSV를 생성하지 않는다 |
| `summary.json`, `replay.json` | 두 도구의 개별 건수와 최솟값. `--replay`를 쓰면 SSAM 사건별 위치, 시간과 차량 쌍도 기록한다 |

- TTC는 현재 진행을 가정한 충돌까지의 시간, PET는 선행 차량이 상충 구역을 빠져나간 후 다른 차량이 진입할 때까지의 시간
- **상충과 사고 건수 구분**. 도구별 판정 기준이 달라 직접 합산 금지. 관측 간격과 교통량을 고정해 비교. 표본 없는 값은 `null`
- `ssm_geometry_warning`이 참이면 일부 교차 지점의 SSM 계산 누락. `sumo.log` 및 VA의 `netconvert.log` 확인

## 단일 교차로의 McT7F9 신호안과 SUMO 최적화

```sh
python -m arebic --optimize --cycles 68,78,88 --workers 4 --ssam --replay --output runs/search
python -m arebic --greens 25,35,55,35 --duration 600 --optimize --cycles 120,150,170 --workers 4 --ssam --output runs/comparison
```

- 첫 명령은 기본 78초 신호안 기준. 두 번째는 McT7F9의 170초 계획에서 가져온 녹색 시간으로 웹의 별도 600초 실험 재현
- SSAM 설치 전에는 `--ssam`을 생략해 모든 후보의 SUMO SSM 분석 실행
- 원본 자료 보유 시 TRANSYT-7F 9.x 4현시 정주기 자료 읽기. 경로는 실제 로컬 파일에 맞게 변경

```sh
python -m arebic --transyt "/path/to/T7F_real.zip" --node 1 --phase-order 1,2,3,4 --duration 600 --optimize --cycles 120,150,170 --workers 4 --ssam --output runs/mct
```

- `.TIN`에서 주기 범위와 최소 현시 시간, `.TOF`에서 결과표 주기와 현시별 배분 읽기
- ZIP은 단일 TOF 우선, 없으면 단일 TIN 사용. 최소 시간 제약을 가져오려면 TIN 직접 지정
- `--phase-order`에 남북 좌회전·남북 직진·동서 좌회전·동서 직진에 대응하는 **원본 현시 번호** 지정. 기본값 1,2,3,4로 방향 대응 확인 필요
- 현시별 황색 3초·전적색 2초를 빼고 녹색 최소 5초 확보. Windows TRANSYT 실행 파일·도로망·오프셋·내부 최적화 알고리즘은 이식 범위에서 제외
- 초기안과 주기별 비례 배분안, 최우수 주기에서 녹색 시간을 최대 3초씩 옮긴 후보를 같은 차량 수요로 비교
- 충돌·강제 이동 후보 제외 후 요청부터 도착 또는 종료까지의 **총 소요시간** 최소화. 미출발·미도착 포함. 전역 최적성은 보장하지 않음
- `optimization.csv`·`optimization.json`에 모든 후보와 순위 저장. `--ssam`으로 전 후보 분석 시 시간과 상충 건수 중 하나를 개선하려면 다른 하나가 악화되는 후보를 `pareto_candidates`에 기록
- `--replay` 또는 `--ssam` 지정 시 선정안 재실행 후 `winner/replay.json` 저장
- 시드 1, 600초, 0.5초 간격, 출발 요청 730대의 실제 실행 결과. 15개 후보 중 3개 발췌

| 후보 | 주기 | 현시별 녹색 시간(초) | 총 소요시간(차량·초) | 도착 | SSAM 상충 |
|---|---:|---|---:|---:|---:|
| 1 · 가져온 초기안 | 170초 | 25 / 35 / 55 / 35 | 114,310.344 | 383대 | 336건 |
| 5 | 120초 | 14 / 23 / 40 / 23 | 101,868.344 | 421대 | 346건 |
| 7 · 최소 시간 | 120초 | 20 / 20 / 37 / 23 | 97,916.344 | 433대 | 384건 |

- 최소 시간 안에서 SSAM 상충 건수 증가. 주행 거리나 교통량으로 보정하지 않은 건수로 실도로 안전성이나 다른 시드의 우열 판단 불가

## 단일 교차로에서 같은 수요로 세 방식 비교

```sh
export LIBSUMO_AS_TRACI=quiet
python -m arebic --duration 3610 --seed 1 --output runs/full
python -m arebic --duration 3610 --seed 1 --orchestrate --output runs/full-requests
python -m arebic --duration 3610 --seed 1 --mode fixed --output runs/full-fixed
cmp runs/full/demand.rou.xml runs/full-fixed/demand.rou.xml
cmp runs/full/demand.rou.xml runs/full-requests/demand.rou.xml
```

- 병행 회전 판정 수정 후 **단일 시드 검증**. libsumo 1.29.0에서 3,610초간 실행
- 세 방식 모두 수요 XML 바이트 일치, 충돌·강제 이동 0건. 단일망 장시간 검증에 SSAM 미적용

| 방식 | 요청 | 미출발 | 종료 시 운행 중 | 도착 | 도착 차량 평균 통행 시간 | 평균 대기 시간 |
|---|---:|---:|---:|---:|---:|---:|
| AReBIC · CV 100% | 4,466 | 1,391 | 481 | 2,594 | 509.6초 | 263.6초 |
| 요청 순서형 · CV 100% | 4,466 | 2,403 | 488 | 1,575 | 815.4초 | 470.1초 |
| 고정 신호 | 4,466 | 615 | 363 | 3,488 | 271.7초 | 139.5초 |

- 이 조건에서 이식한 AReBIC의 처리량이 낮음. 선행 차량 후미가 교차로를 벗어날 때까지 상충 이동 차단. 원본과의 수치 동등성·실도로 안전성 미검증
- 통행·대기 시간은 **도착 차량만** 집계. 출발 전 지연은 별도 처리. 정책 평가 시 여러 시드와 수요 수준에서 미완료 차량까지 비교 필요

## 출력 파일

- 아래 파일은 로컬 실행 폴더에 생성. 공개 웹 뷰어는 브라우저에서 재생과 비교에 필요한 자료만 사용. 별도 결과표와 원본 로그는 로컬에만 보관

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
node tests/check_indicators.js
node tests/check_od.js
python -m arebic.examples
```

- 원본 격자·차로 연결·수요 보존·예약 시간·실제 TraCI 및 SSAM 연동 검사. 사용 불가능한 Metal·SSAM 통합 검사는 건너뜀
- Node.js로 600개 분 단위 주행 기록의 해시·디코딩 결과 확인
- 마지막 명령은 SSAM으로 단일 교차로 예제 5개, 요청 순서형 3개, 결합형 2개, 600초 신호 비교표 재생성
- VA 복원망 예제 4개는 [개선형 재현](#개선형-재현), 보관 예제 6개는 [한 시간 실험 재현](#한-시간-실험-재현) 절차 적용. GitHub Pages 게시 원본은 `main`의 `/docs`
- 버스 우선제어는 추가 구현 필요. [MODEL.md](MODEL.md)에 원본 파일별 대응·시간과 단위 보정·차로 선택 확률·신호 주기 가정 정리
- 연동 방법은 [SUMO 공식 문서](https://sumo.dlr.de/docs/index.html)와 [Python TraCI 안내](https://sumo.dlr.de/docs/TraCI/Interfacing_TraCI_from_Python.html) 참조

### 요청 순서와 통신 범위 재검증

- 302번 보정망에서 기존형·협력형 1시간 실험 완료 후 아래 명령 실행. 세 정책의 입력 XML, 체크포인트, 허가 및 속도 명령 대조
- 아래 요청 순서형 장시간 검증에는 SSAM 분석 미포함

```sh
LIBSUMO_AS_TRACI=quiet python -m arebic --network va --orchestrate --duration 3600 --penetration 0.5 --replications 3 --workers 3 --output runs/requests/va
LIBSUMO_AS_TRACI=quiet python -m arebic --network district --orchestrate --duration 3600 --penetration 0.5 --replications 3 --workers 3 --output runs/requests/district
python -m arebic.request_audit --baseline runs/va-base --improved runs/va-meter --requests runs/requests --output runs/requests.csv
```

- 공개 1시간 기록의 방향지시등 추정에는 해당 실행의 FCD와 도로망 필요
- 한 실험만 갱신할 때 해당 경로만 지정. 나머지 기록은 해시 일치 시 기존 표시 유지

```sh
python -m arebic.indicators --archive runs/hour --baseline runs/va-base --improved runs/va-meter --workers 3
python -m arebic.examples --assets-only
node tests/check_indicators.js
```
