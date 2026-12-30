# SPDX-License-Identifier: AGPL-3.0-or-later
"""Read only hardware contexts owned by the active pipeline."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
from features import NPU


def jobs(pids):
    if not NPU:
        return {}
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "npu.json"
        subprocess.run(["xrt-smi", "examine", "-d", os.environ.get("NPU_KIT_BDF","0"), "-r", "aie-partitions",
                        "-f", "JSON", "-o", str(path)], capture_output=True, check=True, timeout=2)
        parts = json.loads(path.read_text())["devices"][0]["aie_partitions"].get("partitions", [])
    values = {}
    for part in parts:
        for hw in part.get("hw_contexts", []):
            pid = int(hw["pid"])
            if pid in pids:
                values[pid] = values.get(pid, 0) + int(hw["command_completions"])
    return values


def usage(pid):
    fields = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
    return (int(fields[11])+int(fields[12])) / os.sysconf("SC_CLK_TCK")


class Meter:
    def __init__(self):
        self.prev = None

    def sample(self, child=None):
        pids = [os.getpid()] + ([child] if child else [])
        cpu = sum(usage(p) for p in pids)
        try:
            values = jobs(pids)
        except (OSError, ValueError, KeyError, subprocess.SubprocessError):
            values = {}
        t = time.monotonic()
        old = self.prev
        self.prev = t, cpu, values
        if not old:
            return "正在采样…"
        elapsed = t-old[0]
        load = max(0, (cpu-old[1])/elapsed*100)
        rates = [f"{max(0,(values[p]-old[2][p])/elapsed):.0f}" if p in values and p in old[2] else "—"
                 for p in pids]
        text = f"CPU   {load:.0f}%     ·     主进程 NPU   {rates[0]} 任务/秒"
        if child:
            text += f"\n分割进程 NPU   {rates[1]} 任务/秒"
        return text
