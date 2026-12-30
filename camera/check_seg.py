# SPDX-License-Identifier: AGPL-3.0-or-later
"""Check segmentation separately from any blur or camera workloads."""
import time
import sys
import numpy as np
from ryzen_seg import RyzenSeg
from meter import jobs
from npu_background_blur import load_seg


def check(size):
    cpu = load_seg(".local/modnet.onnx")[1]
    model = RyzenSeg(size)
    try:
        rng = np.random.default_rng(42)
        samples = [rng.uniform(-1,1,(1,3,size,size)).astype(np.float32) for i in range(3)]
        samples.append(np.zeros_like(samples[0]))
        model.predict(samples[0])
        pid = model.proc.pid
        start = jobs([pid]).get(pid,0)
        t = time.perf_counter()
        for i in range(40):
            model.predict(samples[i%4])
        ms = (time.perf_counter()-t)*25
        count = jobs([pid]).get(pid,0)-start
        print(f"MODNet {size} PID {pid}: {count} XRT completions / 40 inputs, {ms:.2f} ms/frame")
        if count < 40:
            raise RuntimeError("未确认分割进程的 NPU 任务")
        for x in samples:
            ref = cpu.run(None, {"input":x})[0][0,0]
            actual = model.predict(x)
            diff = np.abs(actual-ref)
            print(f"MAE {diff.mean():.6f}, max {diff.max():.6f}, range {actual.min():.6f}..{actual.max():.6f}")
            if not np.isfinite(actual).all() or diff.mean()>0.05:
                raise RuntimeError("分割误差过大")
    finally:
        model.close()


if __name__ == "__main__":
    check(int(sys.argv[1]) if len(sys.argv)>1 else 256)
