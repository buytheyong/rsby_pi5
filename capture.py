#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
capture.py — Phase 0: OV5647 카메라로 사진을 찍어 파일로 저장하는 학습용 스크립트.

이 스크립트는 "카메라가 제대로 동작하는지 검증"하는 것이 목적이다.
불량 검출 로직은 아직 없다. 오직 '깨끗한 이미지 한 장을 안정적으로 얻는 것'에 집중한다.

⚠️ 이 코드는 라즈베리파이5(+picamera2)에서만 동작한다. 맥/윈도우에서는 picamera2가 없어 실행되지 않는다.

실행 예시 (Pi5에서):
    python3 capture.py                              # 사진 1장
    python3 capture.py --count 5 --interval 1.0     # 1초 간격 5장
    python3 capture.py --width 1640 --height 1232   # 해상도 지정
    python3 capture.py --preview                    # (모니터 연결 시) 실시간 미리보기 후 촬영
"""

import argparse          # 커맨드라인 옵션(--count 등)을 받기 위한 표준 라이브러리
import time              # 촬영 간격(sleep), 파일명 타임스탬프에 사용
from pathlib import Path # 폴더/파일 경로를 다루기 쉬운 표준 라이브러리


def parse_args():
    """커맨드라인 옵션을 정의하고 읽어온다. 모든 값은 코드 수정 없이 실행 시 바꿀 수 있다."""
    p = argparse.ArgumentParser(description="OV5647 카메라 캡처 (Phase 0 검증용)")
    p.add_argument("--width", type=int, default=1280, help="가로 해상도 (기본 1280)")
    p.add_argument("--height", type=int, default=720, help="세로 해상도 (기본 720)")
    p.add_argument("--count", type=int, default=1, help="찍을 사진 장수 (기본 1)")
    p.add_argument("--interval", type=float, default=0.5, help="사진 사이 간격(초) (기본 0.5)")
    p.add_argument("--outdir", type=str, default="captures", help="저장 폴더 (기본 captures)")
    p.add_argument("--preview", action="store_true", help="촬영 전 3초간 실시간 미리보기 (모니터 필요)")
    return p.parse_args()


def main():
    args = parse_args()

    # picamera2는 Pi 전용이라 import를 함수 안에서 한다.
    # 이렇게 하면 맥에서 실행해도 "이 스크립트는 Pi에서 실행하세요"라는 친절한 안내를 띄울 수 있다.
    try:
        from picamera2 import Picamera2       # 카메라 제어 핵심 클래스
        from picamera2 import Preview          # 미리보기 창 종류
    except ImportError:
        print("[오류] picamera2 를 찾을 수 없습니다.")
        print("       이 스크립트는 라즈베리파이5에서 실행해야 합니다.")
        print("       설치: sudo apt install -y python3-picamera2")
        return

    # 저장 폴더를 만든다 (이미 있으면 그냥 넘어감).
    outdir = Path(args.outdir)
    outdir.mkdir(parents=True, exist_ok=True)

    # ── 1) 카메라 객체 생성 ───────────────────────────────────────────────
    picam2 = Picamera2()

    # ── 2) 촬영 설정(configuration) 만들기 ───────────────────────────────
    #    "still"(정지 사진)용 설정을 만든다. main={"size": (가로, 세로)} 로 해상도를 지정.
    #    format "RGB888" 은 우리가 다루기 쉬운 R,G,B 3채널 형식.
    config = picam2.create_still_configuration(
        main={"size": (args.width, args.height), "format": "RGB888"}
    )
    picam2.configure(config)

    # ── 3) (선택) 실시간 미리보기 ────────────────────────────────────────
    #    초점/구도를 눈으로 확인할 때 쓴다. 모니터가 연결돼 있어야 창이 뜬다.
    if args.preview:
        picam2.start_preview(Preview.QTGL)  # GPU 가속 미리보기 창

    # ── 4) 카메라 시작 ───────────────────────────────────────────────────
    picam2.start()

    # 센서가 밝기/초점을 안정화할 시간을 잠깐 준다(웜업). 첫 프레임이 어두운 것을 방지.
    time.sleep(2)

    print(f"[정보] 해상도 {args.width}x{args.height}, {args.count}장, 간격 {args.interval}s")

    # ── 5) 사진 촬영 & 저장 루프 ─────────────────────────────────────────
    for i in range(args.count):
        # 파일명에 촬영 시각을 넣어 겹치지 않게 한다. 예: capture_20260705_231500_00.jpg
        ts = time.strftime("%Y%m%d_%H%M%S")
        filename = outdir / f"capture_{ts}_{i:02d}.jpg"

        # capture_file() 은 현재 프레임을 찍어 바로 파일로 저장해준다.
        picam2.capture_file(str(filename))
        print(f"[저장] {filename}")

        # 마지막 장이 아니면 지정한 간격만큼 쉬었다가 다음 장.
        if i < args.count - 1:
            time.sleep(args.interval)

    # ── 6) 정리 ──────────────────────────────────────────────────────────
    picam2.stop()
    if args.preview:
        picam2.stop_preview()
    picam2.close()

    print(f"[완료] 총 {args.count}장을 '{outdir}/' 에 저장했습니다.")
    print("       → 파일을 열어 초점/밝기가 쓸 만한지 확인하세요.")


if __name__ == "__main__":
    main()
