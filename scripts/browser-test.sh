#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Disposable Wayland Firefox profile. Only the loopback device is visible.
set -euo pipefail
unset LD_LIBRARY_PATH PYTHONPATH
cd "$(dirname "$(realpath "$0")")"
for cmd in bwrap firefox v4l2-ctl dbus-run-session; do
    command -v "$cmd" >/dev/null || { echo "Missing $cmd" >&2; exit 1; }
done
socket=${WAYLAND_DISPLAY:-wayland-0}
[[ $socket == /* ]] || socket="${XDG_RUNTIME_DIR:?}/$socket"
[[ -S $socket ]] || { echo "Wayland session required" >&2; exit 1; }
if [[ $(cat /sys/class/video4linux/video10/name 2>/dev/null) != "NPU Camera" ]] ||
   ! v4l2-ctl -d /dev/video10 --get-fmt-video >/dev/null; then
    echo "请先从托盘开启虚拟摄像头 NPU Camera" >&2
    exit 1
fi
exec bwrap --ro-bind /usr /usr --ro-bind /etc /etc --dev /dev \
    --dev-bind /dev/video10 /dev/video10 --symlink usr/lib /lib --symlink usr/lib /lib64 \
    --symlink usr/bin /bin --proc /proc --ro-bind /sys /sys --tmpfs /tmp --tmpfs /run \
    --unshare-net --unshare-pid --die-with-parent --dir /tmp/profile --dir /tmp/runtime \
    --bind "$socket" /tmp/runtime/wayland-0 --setenv WAYLAND_DISPLAY wayland-0 \
    --setenv MOZ_ENABLE_WAYLAND 1 --setenv HOME /tmp --setenv XDG_RUNTIME_DIR /tmp/runtime \
    --unsetenv DBUS_SESSION_BUS_ADDRESS --unsetenv DISPLAY --chdir /tmp \
    --ro-bind "$PWD/camera-test.html" /camera-test.html \
    /usr/bin/dbus-run-session -- /usr/bin/firefox --no-remote --profile /tmp/profile --new-window file:///camera-test.html
