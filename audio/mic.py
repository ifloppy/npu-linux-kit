# SPDX-License-Identifier: AGPL-3.0-or-later
"""PipeWire virtual source. No changes to the system default or persistent configuration."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import os
import signal
import subprocess as sp
import time
import numpy as np
from denoise import Denoiser
from meter import jobs
from virtual_source import virtual_source


def process_block(denoiser, block, strength):
    # Let the XRT command complete before acting on a stop request.
    previous = signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGTERM, signal.SIGINT})
    try:
        return denoiser.process(block, strength)
    finally:
        signal.pthread_sigmask(signal.SIG_SETMASK, previous)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("source")
    parser.add_argument("strength", type=int, choices=range(1,101), default=85, nargs="?")
    args = parser.parse_args()
    if args.source.startswith("npu_kit_mic"):
        raise ValueError("不能把输出设备作为输入")
    env = os.environ.copy()
    env.pop("LD_LIBRARY_PATH", None)
    if "npu_kit_mic" in sp.check_output(["pactl","list","short","sources"], text=True, env=env):
        raise RuntimeError("NPU Mic 已在运行")
    denoiser = Denoiser()
    rng = np.random.default_rng(42)
    process_block(denoiser, np.zeros(480,np.float32), 1.0)
    denoiser.floor = None
    pid = os.getpid()
    count = jobs([pid]).get(pid,0)
    if not count:
        raise RuntimeError("未检测到 NPU 降噪任务")
    sampler = ThreadPoolExecutor(max_workers=1)
    pending = None
    capture = None
    with virtual_source(env) as send:
        try:
            t = deadline = time.monotonic()
            print("NPU Mic  ·  48 kHz / S16",flush=True)
            while True:
                if args.source != "demo":
                    if capture is None:
                        capture = sp.Popen([
                            "parec","--device="+args.source,"--raw","--format=float32le",
                            "--rate=48000","--channels=1","--latency-msec=10",
                            "--client-name=NPU Camera"],stdout=sp.PIPE,env=env)
                    buf = capture.stdout.read(1920)
                    if len(buf) != 1920:
                        capture.wait(timeout=2)
                        capture = None
                        print("输入中断，正在重连所选麦克风…",flush=True)
                        time.sleep(.5)
                        continue
                    block = np.frombuffer(buf,np.float32)
                else:
                    block = rng.normal(0,.01,480).astype(np.float32)
                    deadline = max(time.monotonic()-.02,deadline+.01)
                    time.sleep(max(0,deadline-time.monotonic()))
                send(process_block(denoiser,block,args.strength/100))
                if pending is None and time.monotonic()-t >= 1:
                    pending = sampler.submit(jobs, [pid])
                if pending is not None and pending.done():
                    try:
                        current = pending.result().get(pid,0)
                        now = time.monotonic()
                        print(f"NPU Mic  ·  {(current-count)/(now-t):.0f} NPU 任务/秒",flush=True)
                        count,t = current,now
                    except (sp.SubprocessError, OSError, ValueError, KeyError):
                        print("NPU Mic  ·  暂无性能计数",flush=True)
                        t=time.monotonic()
                    pending = None
        finally:
            sampler.shutdown(wait=False, cancel_futures=True)
            if capture:
                capture.terminate()
                try:
                    capture.wait(timeout=1)
                except sp.TimeoutExpired:
                    capture.kill()
                    capture.wait()


if __name__ == "__main__":
    def stop(*_):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM,stop)
    try:
        main()
    except KeyboardInterrupt:
        pass
