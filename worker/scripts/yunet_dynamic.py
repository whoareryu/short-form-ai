"""YuNet 모델을 GPU 검출(faces/models.py OrtYuNet)용 사본으로 바꾼다(가중치는 그대로).

- 입력: uint8 RGB [1, H, W, 3](높이·너비 가변). 앞에 Cast→Transpose→Gather를 붙여 원래 입력(float BGR
  [1, 3, H, W], 0..255)을 GPU에서 만든다. CPU에서 BGR·float로 바꾸고 4배 큰 텐서를 보내던 시간을 던다(출력은 같다).
- 출력 칸 수를 가변으로. onnxruntime은 고정 입력 크기([1,3,640,640])를 바꾸지 못한다.

fetch_models.sh가 `uv run --with onnx`로 부른다(작업자 venv에는 onnx가 없다). 설계: docs/design/worker-gpu-face-detect.md
"""

import sys

import onnx
from onnx import TensorProto, helper

src, dst = sys.argv[1], sys.argv[2]
model = onnx.load(src)
graph = model.graph
old = graph.input[0]  # "input": float [1, 3, 640, 640] BGR
graph.input.remove(old)
graph.input.insert(0, helper.make_tensor_value_info("image", TensorProto.UINT8, [1, "H", "W", 3]))
graph.initializer.append(helper.make_tensor("rgb_to_bgr", TensorProto.INT64, [3], [2, 1, 0]))
front = [
    helper.make_node("Cast", ["image"], ["image_f"], to=TensorProto.FLOAT),
    helper.make_node("Transpose", ["image_f"], ["image_rgb"], perm=[0, 3, 1, 2]),
    helper.make_node("Gather", ["image_rgb", "rgb_to_bgr"], [old.name], axis=1),
]
for i, node in enumerate(front):
    graph.node.insert(i, node)
for out in graph.output:  # cls·obj·bbox·kps_{8,16,32}: [1, 칸 수, k]. 칸 수는 stride마다 다르다
    out.type.tensor_type.shape.dim[1].dim_param = "N" + out.name.split("_")[1]
del graph.value_info[:]  # 640 입력 기준 중간 모양. 남겨 두면 onnxruntime이 프레임마다 모양 경고를 찍는다
onnx.checker.check_model(model)
onnx.save(model, dst)
