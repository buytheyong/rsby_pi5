#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
capture_burst.py — Phase 0.5: "움직이는 와이어의 멈춤 순간"을 자동으로 포착하는 검증 스크립트.

왜 이게 필요한가?
    우리 대상(와이어 포밍/스프링)은 계속 움직이다가 사이클마다 '아주 찰나' 멈춘다.
    그리고 기계에서 "지금 찍어라"는 트리거 신호를 받을 수 없다.
    → 그래서 카메라를 연속으로 돌리면서, 프로그램이 스스로
      "지금이 멈춘 순간이다"를 알아내 그 순간의 '가장 선명한 프레임'을 저장해야 한다.

이 스크립트가 하는 일(핵심 아이디어):
    1) 카메라를 비디오 모드로 계속 돌리며 프레임을 numpy 배열로 받는다.
    2) 직전 프레임과의 '차이(diff)'를 계산한다. 차이가 크면 = 움직이는 중, 작으면 = 멈춤.
    3) '멈춤 구간' 동안 프레임들을 모아, 그 중 '가장 선명한(sharpness 최대)' 한 장을 저장한다.
    4) 실제 달성 FPS, diff/sharpness 통계를 리포트로 출력해 "촬영이 가능한지"를 실측으로 판단한다.

⚠️ 라즈베리파이5(+picamera2)에서만 동작한다. 맥/윈도우에서는 실행되지 않는다.
    저장에는 Pillow(PIL)가 필요하다. 없으면: sudo apt install -y python3-pil

실행 예시 (Pi5에서):
    # 1) 먼저 '진단 모드' — 10초간 모든 프레임을 저장해 흐림 정도를 눈으로 본다
    python3 capture_burst.py --save-all --seconds 5

    # 2) 노출을 짧게 고정해 움직임을 얼려본다 (백라이트 조명일수록 효과 큼)
    python3 capture_burst.py --save-all --seconds 5 --exposure 2000

    # 3) '자동 선별 모드' — 멈춤 순간의 선명한 프레임만 저장 (본 목적)
    python3 capture_burst.py --seconds 20 --exposure 2000
"""

import argparse          # 커맨드라인 옵션
import time              # FPS 측정, 타임스탬프
from pathlib import Path # 경로 처리


def parse_args():
    """모든 값은 코드 수정 없이 실행 시 바꿀 수 있게 옵션으로 뺀다."""
    p = argparse.ArgumentParser(description="와이어 멈춤 순간 자동 포착 (Phase 0.5 검증용)")
    p.add_argument("--width", type=int, default=1280, help="가로 해상도 (기본 1280)")
    p.add_argument("--height", type=int, default=720, help="세로 해상도 (기본 720)")
    p.add_argument("--seconds", type=float, default=10.0, help="총 촬영 시간(초) (기본 10)")
    p.add_argument("--outdir", type=str, default="burst_captures", help="저장 폴더")
    # 노출/게인을 '고정'하는 것이 이 실험의 핵심. 짧은 노출 = 움직임을 얼림(모션블러↓).
    p.add_argument("--exposure", type=int, default=0,
                   help="노출 시간(마이크로초). 0=자동. 움직임을 얼리려면 1000~4000 시도")
    p.add_argument("--gain", type=float, default=0.0,
                   help="아날로그 게인(밝기 증폭). 0=자동. 노출을 줄이면 밝기 보충용으로 올림")
    # 멈춤 판정 임계값. 안 주면 앞부분을 보고 자동으로 정한다(캘리브레이션).
    p.add_argument("--motion-thresh", type=float, default=0.0,
                   help="멈춤 판정 diff 임계값. 0=자동 계산")
    p.add_argument("--save-all", action="store_true",
                   help="진단 모드: 멈춤 여부와 무관하게 '모든' 프레임을 저장(흐림 확인용)")
    return p.parse_args()


# ── 이미지 분석 헬퍼 (OpenCV 없이 numpy만으로) ──────────────────────────────
# Phase 0.5는 의존성을 최소로 둔다. 본격 영상처리(OpenCV)는 Phase 2에서 들어온다.

def to_gray(np, frame):
    """RGB(또는 BGR) 3채널 프레임을 흑백(2차원) float 배열로. 밝기값만 필요하므로 평균으로 충분."""
    return frame[:, :, :3].mean(axis=2)


def frame_diff(np, gray, prev_gray):
    """두 흑백 프레임의 '평균 절대 차이'. 값이 크면 장면이 많이 변함 = 움직이는 중."""
    return float(np.abs(gray - prev_gray).mean())


def sharpness(np, gray):
    """
    선명도 점수 = 라플라시안(2차 미분)의 분산.
    초점이 맞고 흔들림이 없으면 경계가 뚜렷해 이 값이 커진다. 흐릿하면 작아진다.
    (OpenCV의 대표적 흐림 판정 지표를 numpy 슬라이싱으로 직접 구현)
    """
    # 라플라시안: 상하좌우 이웃과의 차이 합. 가장자리는 계산에서 제외(안쪽만).
    lap = (
        gray[1:-1, 1:-1] * 4
        - gray[:-2, 1:-1]   # 위
        - gray[2:, 1:-1]    # 아래
        - gray[1:-1, :-2]   # 왼쪽
        - gray[1:-1, 2:]    # 오른쪽
    )
    return float(lap.var())


def save_jpeg(frame, path):
    """
    numpy 프레임을 JPG로 저장. picamera2의 'RGB888' capture_array는 실제로 BGR 순서라,
    색을 바르게 저장하려면 마지막 축을 뒤집어(RGB로) PIL에 넘긴다.
    """
    from PIL import Image  # 저장 시점에만 import (없으면 친절히 안내)
    rgb = frame[:, :, :3][:, :, ::-1]  # BGR → RGB
    Image.fromarray(rgb).save(str(path), quality=92)


def main():
    args = parse_args()

    # picamera2 / numpy 는 Pi 전용이라 함수 안에서 import → 맥에서 실행 시 친절한 안내.
    try:
        import numpy as np
        from picamera2 import Picamera2
    except ImportError:
        print("[오류] picamera2 또는 numpy 를 찾을 수 없습니다.")
        print("       이 스크립트는 라즈베리파이5에서 실행해야 합니다.")
        print("       설치: sudo apt install -y python3-picamera2 python3-numpy python3-pil")
        return

    outdir = Path(args.outdir)
    outdir.mkdir(parents=True, exist_ok=True)

    # ── 1) 카메라를 '비디오(연속)' 설정으로 만든다 ──────────────────────────
    #    still이 아니라 video 설정을 쓰는 이유: 프레임을 빠르게 연속으로 받아야 하기 때문.
    picam2 = Picamera2()
    config = picam2.create_video_configuration(
        main={"size": (args.width, args.height), "format": "RGB888"}
    )
    picam2.configure(config)

    # ── 2) 노출/게인 '고정' — 검사 카메라의 황금률: 모든 것을 고정하라 ─────────
    controls = {}
    if args.exposure > 0:
        controls["AeEnable"] = False          # 자동 노출 끄기
        controls["ExposureTime"] = args.exposure  # 노출 시간(us) 고정
    if args.gain > 0:
        controls["AnalogueGain"] = args.gain  # 게인 고정
    if controls:
        picam2.set_controls(controls)

    picam2.start()
    time.sleep(1.5)  # 센서 안정화(웜업)

    exp_msg = f"{args.exposure}us" if args.exposure > 0 else "자동"
    gain_msg = f"{args.gain}" if args.gain > 0 else "자동"
    print(f"[정보] {args.width}x{args.height}, {args.seconds}s, 노출={exp_msg}, 게인={gain_msg}")
    print(f"[정보] 모드: {'진단(모든 프레임 저장)' if args.save_all else '자동 선별(멈춤 순간만)'}")
    print("[정보] 촬영 시작… (Ctrl+C 로 중단 가능)\n")

    # ── 3) 상태 변수들 ──────────────────────────────────────────────────────
    prev_gray = None
    diffs = []                 # 모든 diff 기록(리포트/자동 임계값 계산용)
    frame_count = 0
    saved_count = 0
    t_start = time.monotonic()

    # 멈춤 구간에서 '가장 선명한' 프레임을 들고 있기 위한 버퍼
    best_frame = None
    best_sharp = -1.0
    in_still = False           # 지금 멈춤 구간에 들어와 있는가?

    # 자동 임계값: 처음 일정 시간(캘리브레이션) 동안 diff를 모아서 결정.
    thresh = args.motion_thresh          # 0이면 아직 미정
    calib_until = t_start + 2.0          # 처음 2초는 캘리브레이션

    try:
        while time.monotonic() - t_start < args.seconds:
            frame = picam2.capture_array("main")   # 현재 프레임(numpy)
            gray = to_gray(np, frame)
            frame_count += 1

            # 진단 모드: 그냥 다 저장하고 넘어간다(흐림 정도를 눈으로 보려는 목적).
            if args.save_all:
                ts = time.strftime("%H%M%S")
                fn = outdir / f"burst_{ts}_{frame_count:04d}.jpg"
                save_jpeg(frame, fn)
                saved_count += 1
                prev_gray = gray
                continue

            # 첫 프레임은 비교 대상이 없으니 기준만 잡고 넘어간다.
            if prev_gray is None:
                prev_gray = gray
                continue

            d = frame_diff(np, gray, prev_gray)
            diffs.append(d)
            prev_gray = gray

            # ── 캘리브레이션 구간: 임계값이 아직 없으면 결정 ─────────────────
            if thresh <= 0:
                if time.monotonic() < calib_until:
                    continue  # 아직 데이터 모으는 중
                # 멈춤 순간의 diff는 낮다. 관측된 최소~중앙값 사이 지점을 임계값으로.
                dmin = min(diffs)
                dmed = sorted(diffs)[len(diffs) // 2]
                thresh = dmin + 0.35 * (dmed - dmin)
                print(f"[캘리브레이션] diff 최소={dmin:.2f} 중앙={dmed:.2f} "
                      f"→ 멈춤 임계값={thresh:.2f}\n")
                continue

            # ── 멈춤 판정 & 선명 프레임 선별 ────────────────────────────────
            if d < thresh:
                # 멈춤(정지)에 해당 → 이 구간의 선명도 최고 프레임을 갱신
                in_still = True
                s = sharpness(np, gray)
                if s > best_sharp:
                    best_sharp = s
                    best_frame = frame.copy()
            else:
                # 다시 움직이기 시작 → 방금 지난 멈춤 구간의 대표 1장을 저장
                if in_still and best_frame is not None:
                    ts = time.strftime("%H%M%S")
                    fn = outdir / f"still_{ts}_{saved_count:03d}_sharp{int(best_sharp)}.jpg"
                    save_jpeg(best_frame, fn)
                    saved_count += 1
                    print(f"[저장] 멈춤 순간 포착 → {fn.name} (선명도 {best_sharp:.0f})")
                # 다음 멈춤 구간을 위해 초기화
                in_still = False
                best_frame = None
                best_sharp = -1.0
    except KeyboardInterrupt:
        print("\n[중단] 사용자가 Ctrl+C 로 중단했습니다.")
    finally:
        # 루프가 멈춤 구간 중에 끝났다면, 들고 있던 대표 프레임을 저장.
        if not args.save_all and in_still and best_frame is not None:
            ts = time.strftime("%H%M%S")
            fn = outdir / f"still_{ts}_{saved_count:03d}_sharp{int(best_sharp)}.jpg"
            save_jpeg(best_frame, fn)
            saved_count += 1
            print(f"[저장] (마지막) 멈춤 순간 → {fn.name} (선명도 {best_sharp:.0f})")
        picam2.stop()
        picam2.close()

    # ── 4) 리포트 — '촬영이 가능한지' 판단할 실측 근거 ───────────────────────
    elapsed = time.monotonic() - t_start
    fps = frame_count / elapsed if elapsed > 0 else 0.0
    print("\n──────────── 결과 리포트 ────────────")
    print(f"총 프레임      : {frame_count} 장")
    print(f"실제 FPS       : {fps:.1f} (초당 {fps:.1f}장 → 멈춤이 이보다 짧으면 놓칠 수 있음)")
    print(f"저장한 프레임  : {saved_count} 장  → '{outdir}/'")
    if diffs:
        print(f"프레임 diff    : 최소 {min(diffs):.2f} / 최대 {max(diffs):.2f} "
              f"(차이가 클수록 움직임이 큼)")
    print("─────────────────────────────────────")
    print("판단 요령:")
    print("  • 저장된 이미지에서 와이어 형상이 '또렷'하면 → 통과. Phase 1(데이터 수집)로.")
    print("  • 흐릿하면 → --exposure 를 더 짧게(예: 1000) + 조명(백라이트)을 더 밝게.")
    print("  • FPS가 너무 낮아 멈춤을 못 잡으면 → 해상도를 낮추거나 GPIO 트리거 도입 검토.")


if __name__ == "__main__":
    main()
