# SPDX-License-Identifier: AGPL-3.0-or-later
"""Detect installed components without initializing XRT on a CPU-only host."""
import os
from pathlib import Path
from importlib.util import find_spec
from shutil import which

BASE = Path(__file__).resolve().parents[1]
NPU = (os.environ.get("NPU_KIT_CPU_ONLY") != "1"
       and find_spec("aie") is not None and find_spec("pyxrt") is not None
       and any(os.access(dev, os.R_OK | os.W_OK) for dev in Path("/dev/accel").glob("accel*")))
SEG = (NPU and (BASE / ".local/worker").is_file()
       and (BASE / ".local/cache/modnet256/modnet256.rai").is_file())
MIC = NPU and all(which(name) for name in ("pactl", "parec"))
