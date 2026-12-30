# SPDX-License-Identifier: AGPL-3.0-or-later
"""A Pulse-compatible source whose lifetime is independent of audio readers."""
import os
import subprocess as sp
import tempfile
from contextlib import contextmanager
from pathlib import Path
import numpy as np


@contextmanager
def virtual_source(env):
    # A private directory prevents other local users from writing to the FIFO.
    with tempfile.TemporaryDirectory(prefix="npu-mic-", dir=env.get("XDG_RUNTIME_DIR")) as folder:
        fifo = Path(folder) / "samples"
        module = sp.check_output([
            "pactl", "load-module", "module-pipe-source", "source_name=npu_kit_mic",
            "file="+str(fifo), "format=s16le", "rate=48000", "channels=1", "channel_map=mono",
            '''source_properties="device.description='NPU Mic' priority.session=1 node.always-process=true"'''
        ], text=True, env=env, timeout=8).strip()
        try:
            with fifo.open("wb", buffering=0) as writer:
                def send(frame):
                    writer.write((np.clip(frame,-1,1)*32767).astype("<i2").tobytes())
                yield send
        finally:
            sp.run(["pactl","unload-module",module],env=env,timeout=4,check=False)
