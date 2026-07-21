#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
data_collector.py — Phase 1: 딥러닝 학습에 쓸 데이터셋을 모으는 도구.

왜 지금 데이터부터 모으나?
    정상/불량 샘플 이미지가 거의 없다. 데이터가 없으면 Phase 4(딥러닝)를 학습시킬 수 없다.
    그래서 '지금부터' 기계가 돌아가는 동안 이미지를 축적해 둔다. 이게 나중의 밑천이 된다.

설계 철학 — '수집'과 '라벨링'을 분리한다:
    기계가 도는 동안에는 라벨을 고민할 여유가 없다. 그래서 두 단계로 나눈다.
      1) collect 모드: 멈춤 순간의 선명한 프레임을 'dataset/_inbox/'에 계속 쌓기만 한다(빠름, GUI 불필요).
      2) label 모드: 나중에 _inbox 이미지를 한 장씩 보며 키로 분류한다(정상/불량/건너뛰기).
    이렇게 하면 수집 중 흐름이 끊기지 않고, 라벨은 차분히 정확하게 달 수 있다.

멈춤 순간 포착 로직은 Phase 0.5의 capture_burst.py 것을 '재사용'한다(코드 중복 방지).

⚠️ collect 모드: 라즈베리파이5(picamera2) 필요. label 모드: 화면 표시에 OpenCV 필요.
    설치: sudo apt install -y python3-picamera2 python3-pil python3-opencv

실행 예시 (Pi5에서):
    # 1) 수집 — 기계 돌리며 멈춤 순간 프레임을 계속 모은다 (Ctrl+C 로 종료)
    python3 data_collector.py collect --exposure 2000

    # 2) 라벨링 — 모은 이미지를 보며 분류 (n=정상 d=불량 s=건너뜀 q=종료)
    python3 data_collector.py label
"""

import argparse
import time
import shutil
from pathlib import Path

# Phase 0.5에서 만든 함수들을 그대로 재사용한다(모듈화의 이점).
# to_gray/frame_diff/sharpness/save_jpeg 는 첫 인자로 numpy 모듈(np)을 받는다.
from capture_burst import to_gray, frame_diff, sharpness, save_jpeg


def parse_args():
    p = argparse.ArgumentParser(description="데이터셋 수집/라벨링 도구 (Phase 1)")
    sub = p.add_subparsers(dest="mode", required=True, help="collect(수집) 또는 label(라벨링)")

    # ── collect 모드 ─────────────────────────────────────────────────────
    c = sub.add_parser("collect", help="멈춤 순간 프레임을 _inbox에 수집")
    c.add_argument("--width", type=int, default=1280, help="가로 해상도")
    c.add_argument("--height", type=int, default=720, help="세로 해상도")
    c.add_argument("--exposure", type=int, default=0, help="노출(us). 0=자동. Phase 0.5에서 찾은 값 사용")
    c.add_argument("--gain", type=float, default=0.0, help="게인. 0=자동")
    c.add_argument("--seconds", type=float, default=0.0, help="수집 시간(초). 0=Ctrl+C까지 무제한")
    c.add_argument("--motion-thresh", type=float, default=0.0, help="멈춤 판정 임계값. 0=자동")
    c.add_argument("--min-interval", type=float, default=0.3,
                   help="저장 간 최소 간격(초). 같은 정지에서 중복 저장 방지")
    c.add_argument("--outroot", type=str, default="dataset", help="데이터셋 루트 폴더")

    # ── label 모드 ───────────────────────────────────────────────────────
    l = sub.add_parser("label", help="_inbox 이미지를 보며 정상/불량으로 분류")
    l.add_argument("--outroot", type=str, default="dataset", help="데이터셋 루트 폴더")
    return p.parse_args()


# ═══════════════════════════════════════════════════════════════════════
#  collect 모드 — 멈춤 순간의 선명한 프레임을 _inbox에 쌓는다
# ═══════════════════════════════════════════════════════════════════════
def run_collect(args):
    try:
        import numpy as np
        from picamera2 import Picamera2
    except ImportError:
        print("[오류] picamera2/numpy 를 찾을 수 없습니다. 라즈베리파이5에서 실행하세요.")
        print("       설치: sudo apt install -y python3-picamera2 python3-numpy python3-pil")
        return

    inbox = Path(args.outroot) / "_inbox"
    inbox.mkdir(parents=True, exist_ok=True)

    # 비디오(연속) 설정 + 노출/게인 고정 (Phase 0.5와 동일한 원리)
    picam2 = Picamera2()
    config = picam2.create_video_configuration(
        main={"size": (args.width, args.height), "format": "RGB888"}
    )
    picam2.configure(config)
    controls = {}
    if args.exposure > 0:
        controls["AeEnable"] = False
        controls["ExposureTime"] = args.exposure
    if args.gain > 0:
        controls["AnalogueGain"] = args.gain
    if controls:
        picam2.set_controls(controls)
    picam2.start()
    time.sleep(1.5)

    exp_msg = f"{args.exposure}us" if args.exposure > 0 else "자동"
    limit_msg = f"{args.seconds}s" if args.seconds > 0 else "무제한(Ctrl+C 종료)"
    print(f"[정보] 수집 시작 · {args.width}x{args.height} · 노출={exp_msg} · {limit_msg}")
    print(f"[정보] 저장 위치: {inbox}/  (나중에 label 모드로 분류)\n")

    # 상태 변수 (capture_burst 의 자동 선별과 동일한 구조)
    prev_gray = None
    diffs = []
    saved = 0
    in_still = False
    best_frame = None
    best_sharp = -1.0
    last_save_t = 0.0
    thresh = args.motion_thresh
    t_start = time.monotonic()
    calib_until = t_start + 2.0

    try:
        while True:
            if args.seconds > 0 and time.monotonic() - t_start >= args.seconds:
                break
            frame = picam2.capture_array("main")
            gray = to_gray(np, frame)

            if prev_gray is None:
                prev_gray = gray
                continue
            d = frame_diff(np, gray, prev_gray)
            diffs.append(d)
            prev_gray = gray

            # 자동 임계값 캘리브레이션
            if thresh <= 0:
                if time.monotonic() < calib_until:
                    continue
                dmin = min(diffs)
                dmed = sorted(diffs)[len(diffs) // 2]
                thresh = dmin + 0.35 * (dmed - dmin)
                print(f"[캘리브레이션] 멈춤 임계값={thresh:.2f}\n")
                continue

            if d < thresh:  # 멈춤 구간 → 선명도 최고 프레임 유지
                in_still = True
                s = sharpness(np, gray)
                if s > best_sharp:
                    best_sharp = s
                    best_frame = frame.copy()
            else:           # 다시 움직임 → 방금 멈춤의 대표 1장 저장
                now = time.monotonic()
                if in_still and best_frame is not None and (now - last_save_t) >= args.min_interval:
                    ts = time.strftime("%Y%m%d_%H%M%S")
                    fn = inbox / f"raw_{ts}_{saved:04d}.jpg"
                    save_jpeg(best_frame, fn)
                    saved += 1
                    last_save_t = now
                    print(f"\r[수집] {saved} 장 저장됨 (최근: {fn.name})", end="", flush=True)
                in_still = False
                best_frame = None
                best_sharp = -1.0
    except KeyboardInterrupt:
        print("\n[중단] 수집을 종료합니다.")
    finally:
        picam2.stop()
        picam2.close()

    print(f"\n[완료] 총 {saved} 장을 '{inbox}/' 에 모았습니다.")
    print("       → 다음: python3 data_collector.py label  (정상/불량 분류)")


# ═══════════════════════════════════════════════════════════════════════
#  label 모드 — _inbox 이미지를 한 장씩 보며 정상/불량으로 분류
# ═══════════════════════════════════════════════════════════════════════
def run_label(args):
    try:
        import cv2  # 화면 표시 + 키 입력에 사용 (Phase 2에서 본격 사용할 OpenCV)
    except ImportError:
        print("[오류] OpenCV(cv2) 가 필요합니다. 설치: sudo apt install -y python3-opencv")
        return

    root = Path(args.outroot)
    inbox = root / "_inbox"
    normal_dir = root / "normal"
    defect_dir = root / "defect"
    for d in (normal_dir, defect_dir):
        d.mkdir(parents=True, exist_ok=True)

    images = sorted(inbox.glob("*.jpg"))
    if not images:
        print(f"[정보] '{inbox}/' 에 분류할 이미지가 없습니다. 먼저 collect 모드로 수집하세요.")
        return

    print(f"[정보] 분류할 이미지 {len(images)} 장.")
    print("       키:  n=정상  d=불량  s=건너뜀  u=취소(뒤로)  q=종료\n")

    n_normal = n_defect = n_skip = 0
    history = []  # (원본경로, 이동된경로) — u(취소)로 되돌리기 위함
    idx = 0
    while idx < len(images):
        path = images[idx]
        img = cv2.imread(str(path))
        if img is None:
            idx += 1
            continue

        # 안내 문구를 이미지 위에 얹어 표시
        label = f"[{idx+1}/{len(images)}] n=normal d=defect s=skip u=undo q=quit"
        disp = img.copy()
        cv2.putText(disp, label, (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 0), 2)
        cv2.imshow("label (data_collector)", disp)
        key = cv2.waitKey(0) & 0xFF

        if key == ord("q"):
            break
        elif key == ord("n"):
            dest = normal_dir / path.name
            shutil.move(str(path), str(dest)); history.append((path, dest))
            n_normal += 1; idx += 1
        elif key == ord("d"):
            dest = defect_dir / path.name
            shutil.move(str(path), str(dest)); history.append((path, dest))
            n_defect += 1; idx += 1
        elif key == ord("s"):
            n_skip += 1; idx += 1  # 파일은 _inbox에 그대로 둔다
        elif key == ord("u") and history:
            src, dest = history.pop()  # 직전 분류를 _inbox로 되돌린다
            shutil.move(str(dest), str(src))
            idx -= 1
            if dest.parent == normal_dir: n_normal -= 1
            else: n_defect -= 1
            print("[취소] 직전 분류를 되돌렸습니다.")
        # 그 외 키는 무시하고 같은 이미지 재표시

    cv2.destroyAllWindows()
    print(f"\n[완료] 정상 {n_normal} · 불량 {n_defect} · 건너뜀 {n_skip}")
    print(f"       정상: {normal_dir}/   불량: {defect_dir}/")


def main():
    args = parse_args()
    if args.mode == "collect":
        run_collect(args)
    elif args.mode == "label":
        run_label(args)


if __name__ == "__main__":
    main()
