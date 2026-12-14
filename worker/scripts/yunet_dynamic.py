"""YuNet 모델의 입력 높이·너비와 출력 칸 수를 가변 차원으로 바꾼 사본을 만든다(가중치는 그대로).

onnxruntime은 고정 입력 크기([1,3,640,640])를 바꾸지 못해 GPU 검출(faces/models.py)이 이 사본을 쓴다.
fetch_models.sh가 `uv run --with onnx`로 부른다(작업자 venv에는 onnx가 없다). 설계: docs/design/worker-gpu-face-detect.md
"""

import sys

import onnx

src, dst = sys.argv[1], sys.argv[2]
model = onnx.load(src)
dims = model.graph.input[0].type.tensor_type.shape.dim
dims[2].dim_param, dims[3].dim_param = "H", "W"
for out in model.graph.output:  # cls·obj·bbox·kps_{8,16,32}: [1, 칸 수, k]. 칸 수는 stride마다 다르다
    out.type.tensor_type.shape.dim[1].dim_param = "N" + out.name.split("_")[1]
del model.graph.value_info[:]  # 640 입력 기준 중간 모양. 남겨 두면 onnxruntime이 프레임마다 모양 경고를 찍는다
onnx.checker.check_model(model)
onnx.save(model, dst)
