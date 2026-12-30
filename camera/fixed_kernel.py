# SPDX-License-Identifier: AGPL-3.0-or-later
"""Build once per fixed stream shape instead of rechecking the JIT recipe every frame."""
from functools import lru_cache


@lru_cache(maxsize=3)
def fixed_kernel(design, width, height, buffers):
    from aie.utils.npukernel import NPUKernel
    variant = design.specialize(width=width, height=height)
    binary, instructions = variant.compile()
    if instructions is None:
        return variant
    return NPUKernel(binary, instructions, kernel_name="MLIR_AIE", num_host_bos=buffers)
