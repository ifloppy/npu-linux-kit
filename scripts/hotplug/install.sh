#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
set -euo pipefail
cd "$(dirname "$(realpath "$0")")"
[[ $EUID == 0 && -x /usr/bin/python3 ]]
[[ $(cat /sys/devices/virtual/video4linux/video10/name) == 'NPU Camera' ]]
[[ -r /sys/devices/virtual/video4linux/video10/state ]]
for path in /usr/local/libexec/npu-camera-hotplug.py /etc/systemd/system/npu-camera-hotplug.service; do
    if [[ -L $path || ( -e $path && ! -f $path ) ]]; then exit 1; fi
    if [[ -f $path ]] && ! cmp -s "$path" "${path##*/}"; then
        echo "Existing file differs: $path" >&2
        exit 1
    fi
done
install -Dm644 npu-camera-hotplug.py /usr/local/libexec/npu-camera-hotplug.py
install -Dm644 npu-camera-hotplug.service /etc/systemd/system/npu-camera-hotplug.service
systemctl daemon-reload
systemctl enable --now npu-camera-hotplug.service
