# SPDX-License-Identifier: AGPL-3.0-or-later
"""Expose a running exclusive-caps loopback to PipeWire camera clients."""
import json
import subprocess as sp
import sys
from pathlib import Path


def sources():
    data = sp.check_output(["pw-dump"], timeout=3)
    for obj in json.loads(data):
        props = obj.get("info", {}).get("props", {})
        if props.get("media.class") == "Video/Source":
            yield props


def publish(device):
    try:
        return _publish(str(device))
    except (OSError, ValueError, sp.SubprocessError) as exc:
        # Keep direct V4L2 working even without PipeWire or its CLI tools.
        print(f"PipeWire camera unavailable: {exc}", file=sys.stderr)


def _publish(device):
    # The system monitor may have probed before the writer set capture caps.
    name = Path(device).name
    if not name.startswith("video") or not name[5:].isdigit() or device != "/dev/"+name:
        return
    if Path("/sys/class/video4linux", name, "name").read_text().strip() != "NPU Camera":
        return
    if any(p.get("api.v4l2.path") == device for p in sources()):
        return
    # Keep the owning client connected. Closing its pipe removes the node,
    # including when the video process exits unexpectedly.
    proc = sp.Popen(["pw-cli"], stdin=sp.PIPE, stdout=sp.DEVNULL, stderr=sp.DEVNULL, text=True)
    try:
        proc.stdin.write('create-node spa-node-factory { factory.name=api.v4l2.source '
                         f'api.v4l2.path={device} node.name=npu_kit_{name} '
                         'node.description="NPU Camera" node.nick="NPU Camera" '
                         'media.class=Video/Source media.role=Camera priority.session=1 '
                         'object.linger=false }\n')
        proc.stdin.flush()
        return proc
    except BaseException:
        proc.kill()
        proc.wait()
        raise


def close(proc):
    if proc is not None:
        try:
            proc.communicate("quit\n", timeout=1)
        except sp.TimeoutExpired:
            proc.kill()
            proc.wait()
