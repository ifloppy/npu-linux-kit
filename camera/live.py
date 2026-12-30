# SPDX-License-Identifier: AGPL-3.0-or-later
"""Local 720p preview, virtual output and camera-free tests."""
import argparse
import atexit
import os
import subprocess
from pathlib import Path

import cv2
import numpy as np
import npu_background_blur as bg
from features import NPU, SEG

W, H = 1280, 720
cv2.setNumThreads(2)


def effect(name):
    if name == "edge":
        import npu_camera_daemon as cam
        from edge_detect import edge_detect
        cam._DESIGN = edge_detect
        buffers = [cam.iron.zeros(n, dtype=dt, device="npu") for n, dt in
                   [(W*H*4, np.int8), (256, np.int32), (W*H*4, np.int8)]]
        return lambda f: cam.npu_effect(f, W, H, *buffers)
    if name in ("ryzen", "lite"):
        from ryzen_seg import RyzenSeg
        worker = RyzenSeg(128 if name == "lite" else 256)
        atexit.register(worker.close)
        seg = ("ryzen", worker)
    else:
        seg = bg.load_seg(".local/modnet.onnx")
    if seg[0] not in ("onnx", "ryzen"):
        raise RuntimeError("MODNet unavailable")
    return lambda f: bg.background_blur(f, W, H, None, None, None, seg, 1, name != "cpu")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["preview", "virtual", "test"])
    parser.add_argument("effect", nargs="?", choices=["ryzen", "lite", "blur", "edge", "cpu"])
    parser.add_argument("--device", default="/dev/video0")
    parser.add_argument("--loopback", default="/dev/video10")
    args = parser.parse_args()
    sample = np.random.default_rng(42).integers(0, 256, (H, W, 3), np.uint8)
    if args.mode == "test":
        tests = ["cpu"]
        if NPU:
            tests.extend(["edge", "blur"])
        if SEG:
            tests.append("ryzen")
        for name in ([args.effect] if args.effect else tests):
            bg._mask_cache.update(m=None, i=-1)
            process = effect(name)
            out = process(sample)
            if out.shape != sample.shape or not out.any() or np.array_equal(out, sample):
                raise RuntimeError(f"{name} invalid output")
            if name == "blur":
                for i in range(5):
                    frame = np.random.default_rng(i).integers(0, 256, (180, 320, 3), np.uint8)
                    ref = cv2.GaussianBlur(frame, (3, 3), 0, borderType=cv2.BORDER_REPLICATE)
                    np.testing.assert_array_equal(bg._blur_planes_npu(frame, 320, 180, 1), ref)
            print(name, "OK")
        return
    if args.mode == "virtual" and not Path(args.loopback).exists():
        raise SystemExit('先运行 sudo modprobe v4l2loopback video_nr=10 card_label="NPU Camera" exclusive_caps=1 max_buffers=8')
    process = effect(args.effect or ("ryzen" if SEG else "cpu"))
    process(sample)
    bg._mask_cache.update(m=None, i=-1)
    cap = cv2.VideoCapture(args.device, cv2.CAP_V4L2)
    sink = player = None
    try:
        cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, W)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, H)
        cap.set(cv2.CAP_PROP_FPS, 30)
        if args.mode == "preview":
            player = subprocess.Popen(
                ["ffplay", "-autoexit", "-loglevel", "error", "-window_title", "NPU Camera",
                 "-f", "rawvideo", "-pixel_format", "bgr24", "-video_size", "1280x720",
                 "-framerate", "30", "-sync", "video", "-noframedrop", "-probesize", "32", "-i", "pipe:0"],
                stdin=subprocess.PIPE, env={k:v for k,v in os.environ.items() if k != "LD_LIBRARY_PATH"})
        else:
            from virtual_output import VirtualCamera
            sink = VirtualCamera(width=W, height=H, fps=30, device=args.loopback)
        while True:
            ok, frame = cap.read()
            if not ok:
                raise SystemExit(f"无法读取 {args.device}")
            out = process(cv2.resize(frame, (W, H)))
            if player:
                player.stdin.write(out.tobytes())
            else:
                sink.send(out)
    except (BrokenPipeError, KeyboardInterrupt):
        pass
    finally:
        cap.release()
        if sink:
            sink.close()
        if player:
            try:
                player.stdin.close()
            except BrokenPipeError:
                pass
            try:
                player.wait(timeout=2)
            except subprocess.TimeoutExpired:
                player.kill()
                player.wait()


if __name__ == "__main__":
    main()
