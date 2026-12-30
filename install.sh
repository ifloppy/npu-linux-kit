#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
set -euo pipefail
cd "$(dirname "$(realpath "$0")")"
npu=0
desktop=1
for opt in "$@"; do
    case "$opt" in
        --npu) npu=1 ;;
        --no-desktop) desktop=0 ;;
        -h|--help) echo "Usage: ./install.sh [--npu] [--no-desktop]"; exit 0 ;;
        *) echo "Unknown option: $opt" >&2; exit 2 ;;
    esac
done
die() { echo "Install failed: $*" >&2; exit 1; }
[[ $(uname -sm) == 'Linux x86_64' ]] || die 'Linux x86-64 required'
for cmd in uv curl sha256sum; do command -v "$cmd" >/dev/null || die "missing $cmd"; done
mkdir -p .local
if (( npu )); then
    for cmd in g++ unzip; do command -v "$cmd" >/dev/null || die "missing $cmd"; done
    root=${NPU_KIT_RYZEN_AI_ROOT:-/opt/ryzen-ai/1.9.0}
    if [[ -z ${NPU_KIT_RYZEN_AI_ROOT:-} && -s .local/ryzen-root ]]; then root=$(<.local/ryzen-root); fi
    for file in xrt/bin/xrt-smi config/bf16.json ryzenai/lib/libonnxruntime.so ryzenai/include/onnxruntime/onnxruntime_cxx_api.h; do
        [[ -f "$root/$file" ]] || die "missing $root/$file (see README for AMD prerequisites)"
    done
    realpath "$root" > .local/ryzen-root
fi
if [[ ! -x .venv/bin/python ]]; then uv venv --python 3.12 .venv; fi
.venv/bin/python -c 'import sys; assert sys.version_info[:2]==(3,12)' || die 'expected a Python 3.12 .venv'
uv pip install --python .venv/bin/python -r requirements-linux.lock
while read -r group hash name url; do
    if [[ $group == npu && $npu == 0 ]]; then continue; fi
    dest=".local/$name"
    mkdir -p "$(dirname "$dest")"
    if [[ ! -f "$dest" ]] || ! echo "$hash  $dest" | sha256sum --status -c -; then
        echo "Downloading $name"
        curl -fsSL --retry 3 --proto '=https' --proto-redir '=https' "$url" -o "$dest.part"
        echo "$hash  $dest.part" | sha256sum --status -c - || die "checksum mismatch: $name"
        mv "$dest.part" "$dest"
    fi
    case $name in
        llvm_aie-*.whl) unzip -oq "$dest" 'llvm-aie/*' -d .local ;;
        mlir_aie-*.whl) uv pip install --python .venv/bin/python --no-deps "$dest" ;;
    esac
done < scripts/assets.tsv
uv pip check --python .venv/bin/python
./npu-kit test cpu
if (( npu )); then
    ./npu-kit jobs >/dev/null || die 'XRT cannot query your NPU'
    ./npu-kit test edge
    ./npu-kit test blur
    ./npu-kit mic-test
    echo "Building MODNet for your NPU. First compilation can take several minutes."
    bash camera/build_modnet.sh 256
    ./npu-kit test ryzen
fi
if (( desktop )); then
    bin="$HOME/.local/bin/npu-kit"
    entry="${XDG_DATA_HOME:-$HOME/.local/share}/applications/npu-linux-kit.desktop"
    mkdir -p "$(dirname "$bin")" "$(dirname "$entry")"
    if [[ -e "$bin" || -L "$bin" ]]; then
        [[ "$bin" -ef npu-kit ]] || die "$bin already points elsewhere; use --no-desktop"
    else
        ln -s "$PWD/npu-kit" "$bin"
    fi
    cat > "$entry" <<DESKTOP
[Desktop Entry]
Type=Application
Name=NPU Camera
Comment=Camera effects and microphone noise suppression
Exec="$bin" gui
Icon=camera-web
Terminal=false
Categories=AudioVideo;Video;
Actions=Tray;

[Desktop Action Tray]
Name=Start in system tray
Name[zh_CN]=仅启动托盘
Exec="$bin" tray
DESKTOP
fi
echo "Ready. Run ./npu-kit gui or ./npu-kit tray"
