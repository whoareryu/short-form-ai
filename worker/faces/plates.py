"""자동차 번호판 찾기·트랙: preprocess가 얼굴 표본 프레임을 함께 받아 번호판 상자를 모은다(docs/design/worker-plate-blur.md).

차량(YOLOX, COCO 차·오토바이·버스·트럭)을 먼저 찾고, 차량이 있는 프레임만 번호판(RT-DETRv2 R18)을 찾는다. 번호판 상자는
중심이 차량 상자(사방 10% 키움) 안일 때만 남긴다. 번호판 모델만으로는 자막·글자 상자를 번호판으로 잡는다(시험 영상 6개에서
0.5초 간격 프레임 1,057장에 694개, 거른 뒤 5개, 설계 2장). 번호판은 가로 원본을 640×640으로 줄이면 작아지므로 긴 변을
따라 정사각형 조각(16:9는 좌우 2개)으로 나눠 찾는다.

onnxruntime·cv2·모델 파일 두 개가 모두 있어야 쓴다. 하나라도 없으면 load_plate_detector()는 None이고 번호판을 찾지 않는다.
"""

import logging
from collections import deque
from collections.abc import Callable, Iterable, Iterator
from concurrent.futures import ThreadPoolExecutor
from math import ceil

import numpy as np

from faces import models
from faces.tracks import SAMPLE_FPS, iou

log = logging.getLogger(__name__)

VEHICLE_MODEL = "object_detection_yolox_2022nov.onnx"  # opencv_zoo, Apache 2.0
PLATE_MODEL = "license_plate_rtdetr_v2_r18vd.onnx"  # Topurrra/rtdetr-license-plate-detection-onnx, Apache 2.0
MODELS = (VEHICLE_MODEL, PLATE_MODEL)
SIZE = 640  # 두 모델 모두 고정 입력 640×640
VEHICLE_CLASSES = (2, 3, 5, 7)  # COCO 차, 오토바이, 버스, 트럭
VEHICLE_SCORE = 0.25
# 이 모델은 점수가 낮게 몰린다(모델 카드: 맞는 상자도 0.10~0.15). 이 파일의 검출기(조각+차량 거르기)로 Open Images
# 시험 이미지 200장(번호판 257개)에서 0.05·0.08의 재현율(IoU 0.3)이 0.911·0.813, 정밀도가 0.53·0.83이었다. 0.05~0.08
# 사이에도 실제 번호판이 많고 오검출은 차량 안에만 생겨 얼굴처럼 확실하지 않으면 흐린다(설계 2장)
PLATE_SCORE = 0.05
GATE_GROW = 0.1  # 차량 상자를 사방으로 폭·높이의 10% 키워 번호판 중심을 본다(범퍼 아래 번호판)
NMS_IOU = 0.5  # 조각이 겹치는 곳에서 같은 번호판이 두 번 잡힌 것을 하나로
# 얼굴 표본(초당 5장) 몇 장마다 찾을지. 번호판은 표본마다 띄엄띄엄 잡혀(604초 영상 서울 거리) 두 장마다면 흐리는 시간이
# 82.6초, 매 장이면 138.0초였다. 비용은 얼굴만 찾을 때보다 +4초와 +14~30초(설계 6장). 노출을 줄이려 매 장 찾는다
EVERY = 1
# CUDA 기본 설정(TF32 켬). 얼굴 검출은 cv2와 상자를 맞추려 TF32를 끄지만(faces.models.CUDA) 번호판은 맞출 짝이 없다.
# RTX 5060 Ti에서 TF32를 끄면 차량 15.5ms·번호판 26.7ms, 켜면 8.4ms·13.8ms(2026-12-17 측정)
CUDA = "CUDAExecutionProvider"
# 번호판은 작고(1280 화면에서 폭 30~60px) 0.4초 사이에 제 폭보다 더 움직여 얼굴처럼 상자 IoU로는 거의 잇지 못한다(604초
# 영상에서 두 장마다 찾았을 때 상자 141개가 트랙 127개). 그래서 상자를 사방으로 제 크기만큼(3배) 키워 IoU를 본다
LINK_GROW = 1.0
LINK_IOU = 0.1
MAX_MISSES = 2  # 번호판 표본 2장(EVERY 1이면 0.4초)까지 놓쳐도 잇는다(얼굴과 같다)
# 번호판은 스레드 하나에서 얼굴 찾기와 겹쳐 돈다(onnxruntime이 실행 중 GIL을 놓는다). 밀린 프레임은 이만큼만 둔다
# (1280×720이면 장당 2.7MB)
MAX_PENDING = 8

Box = tuple[float, float, float, float, float]  # (x, y, w, h, 점수) 화면 비율
Find = Callable[[np.ndarray], list[Box]]  # RGB 프레임 -> 상자들
DetectPlates = Callable[[np.ndarray], list[Box]]


def squares(width: int, height: int) -> list[tuple[int, int, int]]:
    """긴 변을 따라 고르게 놓은 정사각형 조각 (x0, y0, 변). 정사각형에 가까우면 조각 하나(프레임 전체)."""
    side, long = min(width, height), max(width, height)
    n = ceil(long / side - 0.2)  # 긴 변이 짧은 변의 1.2배 이하면 한 장
    if n <= 1:
        return [(0, 0, 0)]  # 변 0: 프레임 전체를 그대로 줄인다
    starts = [round(k * (long - side) / (n - 1)) for k in range(n)]
    return [(s, 0, side) if width >= height else (0, s, side) for s in starts]


def nms(boxes: list[Box], threshold: float = NMS_IOU) -> list[Box]:
    """점수 높은 것부터 남기고 그것과 IoU가 threshold 이상인 상자를 버린다."""
    kept: list[Box] = []
    for b in sorted(boxes, key=lambda b: -b[4]):
        if all(iou(b[:4], k[:4]) < threshold for k in kept):
            kept.append(b)
    return kept


def gate(plates: list[Box], vehicles: list[Box], grow: float = GATE_GROW) -> list[Box]:
    """중심이 어느 차량 상자(사방 grow만큼 키움) 안에 있는 번호판만."""
    out = []
    for p in plates:
        cx, cy = p[0] + p[2] / 2, p[1] + p[3] / 2
        if any(v[0] - v[2] * grow <= cx <= v[0] + v[2] * (1 + grow)
               and v[1] - v[3] * grow <= cy <= v[1] + v[3] * (1 + grow) for v in vehicles):
            out.append(p)
    return out


def tiled(find: Find) -> Find:
    """프레임을 정사각형 조각으로 나눠 find를 돌리고 상자를 프레임 비율로 되돌린다."""
    def run(rgb: np.ndarray) -> list[Box]:
        h, w = rgb.shape[:2]
        out = []
        for x0, y0, side in squares(w, h):
            if not side:
                return find(rgb)
            for x, y, bw, bh, s in find(rgb[y0:y0 + side, x0:x0 + side]):
                out.append(((x0 + x * side) / w, (y0 + y * side) / h, bw * side / w, bh * side / h, s))
        return nms(out)
    return run


def make_detector(find_vehicles: Find, find_plates: Find) -> DetectPlates:
    """차량이 있는 프레임만 번호판을 찾고, 차량 상자 안 번호판만 남긴다."""
    plates = tiled(find_plates)

    def detect(rgb: np.ndarray) -> list[Box]:
        vehicles = find_vehicles(rgb)
        return gate(plates(rgb), vehicles) if vehicles else []
    return detect


def _grown(box: tuple[float, ...]) -> tuple[float, float, float, float]:
    x, y, w, h = box[:4]
    return x - w * LINK_GROW, y - h * LINK_GROW, w * (1 + 2 * LINK_GROW), h * (1 + 2 * LINK_GROW)


class PlateTracks:
    """얼굴 표본 프레임을 그대로 흘려보내며(watch) EVERY장마다 번호판을 찾아 트랙으로 잇는다(표본 번호 k는 EVERY장 단위)."""

    def __init__(self, detect: DetectPlates):
        self.detect = detect
        self.tracks: list[dict] = []  # {"boxes": [(초, x, y, w, h)], "last": 번호판 표본 번호}

    def watch(self, frames: Iterable[np.ndarray]) -> Iterator[np.ndarray]:
        """프레임을 그대로 내보내고, 번호판은 옆 스레드에서 찾는다. 다 흘려보내면 남은 결과를 순서대로 잇는다.
        프레임은 읽기만 한다(얼굴 찾기도 고치지 않는다)."""
        with ThreadPoolExecutor(1, thread_name_prefix="plates") as pool:
            pending: deque = deque()
            for i, frame in enumerate(frames):
                if i % EVERY == 0:
                    pending.append((i // EVERY, i / SAMPLE_FPS, pool.submit(self.detect, frame)))
                    while len(pending) > MAX_PENDING:
                        k, t, job = pending.popleft()
                        self.add(k, t, job.result())
                yield frame
            while pending:
                k, t, job = pending.popleft()
                self.add(k, t, job.result())

    def add(self, k: int, t: float, found: list[Box]) -> None:
        """번호판 표본 k(t초)에서 찾은 상자들을 트랙에 잇는다."""
        boxes = [b[:4] for b in found]
        live = [tr for tr in self.tracks if k - tr["last"] <= MAX_MISSES + 1]
        pairs = sorted(((iou(_grown(tr["boxes"][-1][1:]), _grown(b)), ti, bi) for ti, tr in enumerate(live)
                        for bi, b in enumerate(boxes)), reverse=True)
        used_t, used_b = set(), set()
        for score, ti, bi in pairs:
            if score < LINK_IOU:
                break
            if ti in used_t or bi in used_b:
                continue
            used_t.add(ti)
            used_b.add(bi)
            live[ti]["boxes"].append((t, *boxes[bi]))
            live[ti]["last"] = k
        for bi, b in enumerate(boxes):
            if bi not in used_b:
                self.tracks.append({"boxes": [(t, *b)], "last": k})

    def doc(self) -> list[dict]:
        """faces.json의 plates: [{track_id, boxes: [[초, x, y, w, h], …]}]. 모두 흐린다."""
        return [{"track_id": f"plate-{n}", "boxes": [[round(v, 4) for v in b] for b in tr["boxes"]]}
                for n, tr in enumerate(self.tracks, start=1)]


def _letterbox(rgb: np.ndarray, cv2) -> tuple[np.ndarray, float]:
    """YOLOX 입력: 비율을 지켜 640 안에 넣고 오른쪽·아래를 114로 채운다(opencv_zoo 데모와 같다). RGB, 0~255."""
    h, w = rgb.shape[:2]
    r = min(SIZE / h, SIZE / w)
    pad = np.full((SIZE, SIZE, 3), 114, np.uint8)
    pad[:int(h * r), :int(w * r)] = cv2.resize(np.ascontiguousarray(rgb), (int(w * r), int(h * r)),
                                               interpolation=cv2.INTER_LINEAR)
    return np.ascontiguousarray(pad.transpose(2, 0, 1)[None], dtype=np.float32), r


def _grid() -> tuple[np.ndarray, np.ndarray]:
    grids, strides = [], []
    for s in (8, 16, 32):
        n = SIZE // s
        xv, yv = np.meshgrid(np.arange(n), np.arange(n))
        grids.append(np.stack((xv, yv), 2).reshape(-1, 2))
        strides.append(np.full((n * n, 1), s))
    return np.concatenate(grids).astype(np.float32), np.concatenate(strides).astype(np.float32)


def decode_yolox(out: np.ndarray, ratio: float, w: int, h: int, grid=None) -> list[Box]:
    """YOLOX 출력 [8400, 85]에서 차량 상자(화면 비율). 겹친 상자는 그대로 둔다(거르기에만 쓴다)."""
    g, s = grid or _grid()
    xy = (out[:, :2] + g) * s
    wh = np.exp(out[:, 2:4]) * s
    scores = out[:, 4:5] * out[:, 5:]
    cls, best = scores.argmax(1), scores.max(1)
    keep = (best >= VEHICLE_SCORE) & np.isin(cls, VEHICLE_CLASSES)
    x0y0 = (xy[keep] - wh[keep] / 2) / ratio
    size = wh[keep] / ratio
    return [(x / w, y / h, bw / w, bh / h, float(p)) for (x, y), (bw, bh), p in zip(x0y0, size, best[keep])]


def decode_rtdetr(logits: np.ndarray, boxes: np.ndarray) -> list[Box]:
    """RT-DETR 출력(logits [300, 1], 상자 [300, 4] 중심·크기 비율)에서 PLATE_SCORE 이상인 번호판."""
    scores = 1 / (1 + np.exp(-logits[:, 0]))
    return [(float(cx - bw / 2), float(cy - bh / 2), float(bw), float(bh), float(p))
            for (cx, cy, bw, bh), p in zip(boxes, scores) if p >= PLATE_SCORE]


def _session(ort, path, providers):
    return ort.InferenceSession(str(path), providers=providers)


def load_plate_detector() -> DetectPlates | None:
    vehicle, plate = models.MODEL_DIR / VEHICLE_MODEL, models.MODEL_DIR / PLATE_MODEL  # 테스트가 MODEL_DIR을 바꾼다
    missing = [p.name for p in (vehicle, plate) if not p.is_file()]
    if missing:
        log.warning("번호판 모델이 없어 번호판을 가리지 않는다(scripts/fetch_models.sh): %s", ", ".join(missing))
        return None
    try:
        import cv2
        import onnxruntime as ort
    except ImportError as e:
        log.warning("onnxruntime·cv2를 불러오지 못해 번호판을 가리지 않는다: %s", e)
        return None
    providers = [CUDA, "CPUExecutionProvider"] if CUDA in ort.get_available_providers() else ["CPUExecutionProvider"]
    vs, ps = _session(ort, vehicle, providers), _session(ort, plate, providers)
    used = "gpu" if ps.get_providers()[0] == CUDA else "cpu"  # CUDA 라이브러리를 못 찾으면 조용히 CPU로 내려간다
    log.info("번호판 찾기: %s(onnxruntime)", used)
    grid = _grid()

    def find_vehicles(rgb: np.ndarray) -> list[Box]:
        x, r = _letterbox(rgb, cv2)
        return decode_yolox(vs.run(None, {"images": x})[0][0], r, rgb.shape[1], rgb.shape[0], grid)

    def find_plates(rgb: np.ndarray) -> list[Box]:
        x = cv2.resize(np.ascontiguousarray(rgb), (SIZE, SIZE), interpolation=cv2.INTER_LINEAR)
        x = np.ascontiguousarray((x.astype(np.float32) / 255).transpose(2, 0, 1)[None])
        logits, boxes = ps.run(None, {"pixel_values": x})
        return decode_rtdetr(logits[0], boxes[0])

    detect = make_detector(find_vehicles, find_plates)
    # 분석 캐시 키에 들어가는 실행 경로·라이브러리 버전(가중치 sha는 preprocess가 더한다)
    detect.cache_id = f"plates:{used}:ort={ort.__version__}:cv2={cv2.__version__}"
    return detect
