# SPDX-License-Identifier: AGPL-3.0-or-later
"""48 kHz mono overlap-add noise suppressor with a 10 ms hop."""
import os
import time
import numpy as np
import aie.iron as iron
from aie.iron import In, Out, ObjectFifo, Worker, Runtime, Program
from aie.iron.kernels._common import _make_extern
from aie.utils.npukernel import NPUKernel


@iron.jit
def reduce_noise(data: In, output: Out):
    src = np.ndarray[(2048,), np.dtype[np.float32]]
    dst = np.ndarray[(1536,), np.dtype[np.float32]]
    fn = _make_extern("suppress", os.path.join(os.path.dirname(__file__), "suppress.cc"), [src, dst])
    x = ObjectFifo(src, depth=1, name="spectrum")
    y = ObjectFifo(dst, depth=1, name="filtered")

    def apply(i, o, run):
        a = i.acquire(1)
        b = o.acquire(1)
        run(a, b)
        i.release(1)
        o.release(1)

    worker = Worker(apply, [x.cons(), y.prod(), fn])

    def sequence(a, b, fill, drain):
        fill.fill(a)
        drain.drain(b, wait=True)

    rt = Runtime(sequence, [src, dst, x.prod(), y.cons()])
    return Program(iron.get_current_device(), rt, workers=[worker]).resolve_program()


class Denoiser:
    def __init__(self):
        self.x = iron.zeros(2048, dtype=np.float32, device="npu")
        self.y = iron.zeros(1536, dtype=np.float32, device="npu")
        self.kernel = NPUKernel(*reduce_noise.compile(), kernel_name="MLIR_AIE", num_host_bos=2)
        self.window = np.sqrt(np.hanning(961)[:-1]).astype(np.float32)
        self.frame = np.zeros(960, np.float32)
        self.tail = np.zeros(480, np.float32)
        self.gain = np.ones(512, np.float32)
        self.floor = None

    def process(self, block, strength=1.0):
        self.frame[:480] = self.frame[480:]
        self.frame[480:] = block
        z = np.fft.rfft(self.frame * self.window)
        power = np.abs(z)**2
        if self.floor is None:
            self.floor = np.minimum(power, 0.02)
        # Asymmetric tracker follows quiet intervals, ignoring short speech bursts.
        self.floor += np.where(power < self.floor, .055, .004) * (np.minimum(power, self.floor*5 + 1e-5) - self.floor)
        with self.x.overwrite() as data:
            planes = data.reshape(4,512)
            planes.fill(0)
            planes[0,:481], planes[1,:481] = z.real, z.imag
            planes[2,:481] = (self.floor + 1e-8)*2.8
            planes[3] = self.gain
        self.kernel(self.x, self.y)
        re, im, gain = self.y.numpy().reshape(3,512)
        self.gain[:] = gain
        clean = re[:481] + 1j*im[:481]
        signal = np.fft.irfft(z + strength*(clean-z))*self.window
        out = self.tail + signal[:480]
        self.tail = signal[480:].copy()
        return np.clip(out, -1, 1).astype(np.float32)


if __name__ == "__main__":
    from meter import jobs
    d = Denoiser()
    rng = np.random.default_rng(42)
    noise = rng.normal(0,.01,(500,480)).astype(np.float32)
    d.process(noise[0])
    pid = os.getpid()
    count = jobs([pid])[pid]
    times, results = [], []
    for block in noise:
        t = time.perf_counter()
        results.append(d.process(block))
        times.append((time.perf_counter()-t)*1000)
    done = jobs([pid])[pid] - count
    reduction = 20*np.log10(np.std(noise[-100:])/np.std(results[-100:]))
    print("XRT",done,"mean/p99 ms",np.mean(times),np.percentile(times,99),"noise reduction dB",reduction)
    assert done>=500 and reduction>3 and np.percentile(times,99)<10
