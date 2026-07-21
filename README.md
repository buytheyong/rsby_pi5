# factory-inspector — 라즈베리파이5 제조 불량 검출 시스템

라즈베리파이5(8GB) + OV5647 5MP 카메라 + Hailo-8(26 TOPS) + Pironman5로 제조 불량을 실시간 검출하는 학습형 프로젝트.

## 검사 대상 (확정)
- **제품**: 와이어 포밍 / 스프링 성형품 (금속 와이어를 특정 모양으로 성형)
- **불량 종류**: ① 끊김(단선) ② 형상 이상 ③ 미부착/미공급
- **동작**: 연속 동작 중 사이클마다 찰나 멈춤 · 트리거 신호 없음(자동 감지) · 조명 미정
- **조명 권고**: 백라이트(실루엣) 방식 — 반사 심한 금속 형상 검사에 유리 (Phase 0.5에서 확정)

## 진행 방식
함께 개발하며 공부한다. 각 단계마다 `docs/`에 학습 문서를 남기고, 작게 만들고 → Pi5에서 직접 실행 확인 → 다음 단계로.

## 단계 (Phase)
- **Phase 0** — 카메라 캡처 검증 (`capture.py`, `docs/phase0-camera.md`)
- **Phase 0.5** — 촬영 타이밍 & 조명 검증 (`capture_burst.py`, `docs/phase0_5-timing-lighting.md`)
- **Phase 1** — 데이터 수집 도구 ← *지금 여기* (`data_collector.py`, `docs/phase1-data.md`)
- **Phase 2** — 규칙기반(OpenCV) 검출 (`detector/`)
- **Phase 3** — 대시보드 + 하드웨어/텔레그램 알림 (`dashboard/`, `notifier/`)
- **Phase 4** — Hailo-8 NPU 딥러닝 검출

전체 계획: `~/.claude/plans/5-giggly-cray.md`

## 폴더 구조
```
factory-inspector/
├── capture.py          # Phase 0: 카메라 캡처(정지 1장)
├── capture_burst.py    # Phase 0.5: 멈춤 순간 자동 포착
├── data_collector.py   # Phase 1: 데이터셋 수집/라벨링
├── docs/               # 단계별 학습 문서
├── detector/           # 검출 엔진 (rule_based, hailo_dnn)
├── notifier/           # 알림 (hardware, app)
├── dashboard/          # 웹 대시보드
└── captures/           # 촬영 결과 (자동 생성)
```

## 개발 환경 안내 (중요)
- **코드 작성**: 맥/PC 어디서든 가능
- **카메라·Hailo 실행**: 라즈베리파이5에서만 동작 (picamera2, HailoRT는 Pi 전용)

### 맥에서 작성한 코드를 Pi5로 옮기는 법 (택1)
```bash
# 방법 A) rsync — 폴더 통째로 Pi에 복사 (Pi 주소를 본인 것으로)
rsync -av --exclude captures ~/factory-inspector/ pi@raspberrypi.local:~/factory-inspector/

# 방법 B) git — 깃 저장소로 만들어 Pi에서 pull (권장, 이력 관리됨)
```

## Phase 0 실행 (Pi5에서)
```bash
cd ~/factory-inspector
rpicam-hello --list-cameras     # OV5647 인식 확인
python3 capture.py              # 사진 1장 촬영 → captures/
```
자세한 설명은 `docs/phase0-camera.md` 참고.

## Phase 0.5 실행 (Pi5에서)
와이어가 실제로 도는 상태에서 실행한다.
```bash
python3 capture_burst.py --save-all --seconds 10               # ① 진단: 흐림 정도 확인
python3 capture_burst.py --save-all --seconds 10 --exposure 2000  # ② 노출 짧게 → 움직임 얼리기
python3 capture_burst.py --seconds 30 --exposure 2000          # ③ 멈춤 순간만 자동 저장
```
자세한 설명은 `docs/phase0_5-timing-lighting.md` 참고.

## Phase 1 실행 (Pi5에서) — 지금 단계
Phase 0.5에서 찾은 노출값을 그대로 사용한다.
```bash
sudo apt install -y python3-opencv                      # 라벨링 화면 표시용

python3 data_collector.py collect --exposure 2000       # ① 수집 → dataset/_inbox/
python3 data_collector.py label                         # ② 라벨링 (n=정상 d=불량 s=건너뜀 q=종료)
```
결과: `dataset/normal/`, `dataset/defect/`. 자세한 설명은 `docs/phase1-data.md` 참고.
