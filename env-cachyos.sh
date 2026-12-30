# SPDX-License-Identifier: AGPL-3.0-or-later
# Scoped to npu-kit and the compiler process. No changes to the login shell.
kit_dir="$(dirname "$(realpath "${BASH_SOURCE[0]}")")"
export VIRTUAL_ENV="$kit_dir/.venv"
export PATH="$VIRTUAL_ENV/bin:$PATH"
export MLIR_AIE_DIR="$kit_dir/.local/mlir-aie"
export ROOT_AI="${NPU_KIT_RYZEN_AI_ROOT:-/opt/ryzen-ai/1.9.0}"
if [[ -z "${NPU_KIT_RYZEN_AI_ROOT:-}" && -s "$kit_dir/.local/ryzen-root" ]]; then
    export ROOT_AI="$(<"$kit_dir/.local/ryzen-root")"
fi
export XILINX_XRT="$ROOT_AI/xrt"
export PEANO_INSTALL_DIR="$kit_dir/.local/llvm-aie"
export MLIR_AIE_INSTALL_DIR="$VIRTUAL_ENV/lib/python3.12/site-packages/mlir_aie"
export PATH="$MLIR_AIE_INSTALL_DIR/bin:$XILINX_XRT/bin:$PATH"
export PYTHONPATH="$MLIR_AIE_INSTALL_DIR/python:$XILINX_XRT/python"
export LD_LIBRARY_PATH="$MLIR_AIE_INSTALL_DIR/lib:$XILINX_XRT/lib:$ROOT_AI/compat/lib:$ROOT_AI/compat/usr/lib/x86_64-linux-gnu"
export NPU2=1
if [[ -z "${NPU_KIT_BDF:-}" ]]; then
    for node in /sys/class/accel/accel*/device; do
        [[ -r "$node/vendor" && "$(<"$node/vendor")" == 0x1022 ]] || continue
        export NPU_KIT_BDF="$(basename "$(realpath "$node")")"
        break
    done
fi
