# SPDX-License-Identifier: AGPL-3.0-or-later
"""Mirror v4l2loopback capture capability in the directory watched by Firefox."""
import os
import signal
import time
from pathlib import Path

DEVICE = Path("/sys/devices/virtual/video4linux/video10")
LINK = Path("/dev/v4l/by-path/virtual-npu-camera-video-index0")
TARGET = "../../video10"


def active(device):
    try:
        return ((device / "name").read_text().strip() == "NPU Camera"
                and (device / "state").read_text().strip() == "capture")
    except FileNotFoundError:
        return False


def sync(link, enabled):
    if enabled:
        link.parent.mkdir(parents=True, exist_ok=True)
        try:
            link.symlink_to(TARGET)
        except FileExistsError:
            if not link.is_symlink() or os.readlink(link) != TARGET:
                raise
    elif link.is_symlink() and os.readlink(link) == TARGET:
        link.unlink(missing_ok=True)


def stop(*_):
    raise SystemExit


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, stop)
    try:
        while True:
            sync(LINK, active(DEVICE))
            time.sleep(1)
    finally:
        sync(LINK, False)
