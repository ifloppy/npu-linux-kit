#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Explicit admin-only step. Never unload an existing module or replace its config.
set -euo pipefail
if [[ $EUID != 0 ]]; then echo "Run sudo bash scripts/setup-camera.sh [--persist]" >&2; exit 1; fi
if [[ $# -gt 1 || ( $# -eq 1 && ${1:-} != --persist ) ]]; then exit 2; fi
if ! modinfo v4l2loopback >/dev/null 2>&1; then
    echo "Install v4l2loopback for the running kernel first." >&2; exit 1
fi
if [[ -d /sys/module/v4l2loopback || -e /dev/video10 ]]; then
    if [[ ! -r /sys/class/video4linux/video10/name || $(cat /sys/class/video4linux/video10/name) != 'NPU Camera' ]]; then
        echo 'Another loopback setup or /dev/video10 already exists. No changes made.' >&2; exit 1
    fi
else
    modprobe v4l2loopback video_nr=10 'card_label=NPU Camera' exclusive_caps=1 max_buffers=8
    udevadm settle --timeout=10
fi
[[ -c /dev/video10 && $(cat /sys/class/video4linux/video10/name) == 'NPU Camera' ]]
if [[ ${1:-} == --persist ]]; then
    umask 022
    mkdir -p /etc/modules-load.d /etc/modprobe.d
    set -C
    opts='options v4l2loopback video_nr=10 card_label="NPU Camera" exclusive_caps=1 max_buffers=8'
    for f in /etc/{modprobe,modules-load}.d/npu-camera.conf; do
        if [[ -e "$f" || -L "$f" ]]; then
            expected=v4l2loopback
            if [[ "$f" == /etc/modprobe.d/* ]]; then expected=$opts; fi
            if [[ -L "$f" || $(cat "$f") != "$expected" ]]; then
                echo "Review existing file $f; not overwriting." >&2; exit 1
            fi
        fi
    done
    [[ -e /etc/modprobe.d/npu-camera.conf ]] || echo "$opts" > /etc/modprobe.d/npu-camera.conf
    [[ -e /etc/modules-load.d/npu-camera.conf ]] || echo v4l2loopback > /etc/modules-load.d/npu-camera.conf
fi
echo 'NPU Camera is available on /dev/video10. Start virtual output before selecting it in a meeting app.'
