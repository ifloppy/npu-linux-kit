# SPDX-License-Identifier: AGPL-3.0-or-later
"""Run the AMD ONNX runtime separately from Python's CPU ONNX runtime."""
from pathlib import Path
import os
import subprocess
import numpy as np

BASE = Path(__file__).resolve().parents[1] / ".local"


class RyzenSeg:
    def __init__(self, size=256):
        if size not in (128, 256):
            raise ValueError(size)
        self.size = size
        self.verified = False
        base = BASE if size == 256 else BASE / "small"
        model = "static.onnx" if size == 256 else "small.onnx"
        root = Path(os.environ["ROOT_AI"])
        env = os.environ.copy()
        env["RYZEN_AI_INSTALLATION_PATH"] = str(root / "ryzenai")
        env["LD_LIBRARY_PATH"] = f"{root}/ryzenai/lib:{root}/python/lib:" + env["LD_LIBRARY_PATH"]
        with (base / "modnet.log").open("wb") as log:
            self.proc = subprocess.Popen(
                [base / "worker", base / model, root / "config/bf16.json", base / "cache"],
                cwd=base, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log)

    def predict(self, inp):
        x = np.ascontiguousarray(inp, dtype=np.float32)
        if x.shape != (1, 3, self.size, self.size):
            raise ValueError(x.shape)
        if not self.verified:
            from meter import jobs
            initial = jobs([self.proc.pid]).get(self.proc.pid, 0)
        self.proc.stdin.write(x.tobytes())
        self.proc.stdin.flush()
        buf = self.proc.stdout.read(self.size ** 2 * 4)
        if len(buf) != self.size ** 2 * 4:
            raise RuntimeError("AMD 分割进程退出，请查看 .local/modnet.log")
        if not self.verified:
            if jobs([self.proc.pid]).get(self.proc.pid, 0) <= initial:
                raise RuntimeError("未检测到 MODNet 的 NPU 任务。请检查 AMD 日志，或手动选择 CPU 分割。")
            self.verified = True
        return np.frombuffer(buf, np.float32).reshape(self.size, self.size)

    def close(self):
        try:
            self.proc.stdin.close()
        except BrokenPipeError:
            pass
        try:
            self.proc.wait(timeout=2)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait()
        self.proc.stdout.close()
