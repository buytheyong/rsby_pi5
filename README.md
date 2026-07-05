# factory-inspector — 라즈베리파이5 제조 불량 검출 시스템

라즈베리파이5(8GB) + OV5647 5MP 카메라 + Hailo-8(26 TOPS)로 제조 불량을 실시간 검출하는 학습형 프로젝트.

## 진행 방식
함께 개발하며 공부한다. 각 단계마다 `docs/`에 학습 문서를 남기고, 작게 만들고 → Pi5에서 직접 실행 확인 → 다음 단계로.

## 단계 (Phase)
- **Phase 0** — 카메라 캡처 검증 ← *지금 여기* (`capture.py`, `docs/phase0-camera.md`)
- **Phase 1** — 데이터 수집 도구 (`data_collector.py`)
- **Phase 2** — 규칙기반(OpenCV) 검출 (`detector/`)
- **Phase 3** — 대시보드 + 하드웨어/텔레그램 알림 (`dashboard/`, `notifier/`)
- **Phase 4** — Hailo-8 NPU 딥러닝 검출

전체 계획: `~/.claude/plans/5-giggly-cray.md`

## 폴더 구조
```
factory-inspector/
├── capture.py          # Phase 0: 카메라 캡처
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
