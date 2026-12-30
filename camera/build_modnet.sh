#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
set -eo pipefail
cd "$(dirname "$0")/.."
source env-cachyos.sh
size=${1:-256}
case "$size" in
  256) base=.local ;;
  128) base=.local/small ;;
  *) exit 2 ;;
esac
mkdir -p "$base/cache"
R=$ROOT_AI/ryzenai
g++ -std=c++17 -O2 -DSIDE="$size" camera/modnet_worker.cpp -I"$R/include/onnxruntime" -L"$R/lib" -Wl,-rpath,"$R/lib" -lonnxruntime -o "$base/worker.new"
mv "$base/worker.new" "$base/worker"
python - "$size" <<'PY'
import sys
import onnx
import onnxruntime as rt
size = int(sys.argv[1])
m = onnx.load(".local/modnet.onnx")
for i in [*m.graph.input, *m.graph.output]:
    for dim, v in zip(i.type.tensor_type.shape.dim, [1, 3 if i.name=="input" else 1, size, size]):
        dim.dim_value = v
if size == 256:
    onnx.save(onnx.shape_inference.infer_shapes(m), ".local/static.onnx")
else:
    opts = rt.SessionOptions()
    opts.graph_optimization_level = rt.GraphOptimizationLevel.ORT_ENABLE_BASIC
    opts.optimized_model_filepath = ".local/small/small.onnx"
    rt.InferenceSession(m.SerializeToString(), opts)
PY
python -u camera/check_seg.py "$size"
