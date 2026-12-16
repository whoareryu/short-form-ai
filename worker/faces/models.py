"""얼굴 검출기(YuNet)와 임베더(SFace)를 작은 함수 뒤에 둔다.

cv2(opencv-python-headless)와 모델 파일(assets/models/, scripts/fetch_models.sh로 받는다)이 모두 있어야 쓴다.
하나라도 없으면 load_models()는 None이고, preprocess는 얼굴 찾기를 건너뛴다(설치 승인 전).

검출은 onnxruntime CUDA와 가변 입력 사본(YUNET_DYN)이 있으면 GPU(OrtYuNet)로, 없으면 cv2 FaceDetectorYN으로 한다.
두 경로의 결과는 같다(docs/design/worker-gpu-face-detect.md).
"""

import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any, NamedTuple

import numpy as np

log = logging.getLogger(__name__)

MODEL_DIR = Path(__file__).resolve().parent.parent / "assets" / "models"
YUNET = "face_detection_yunet_2023mar.onnx"
YUNET_DYN = "face_detection_yunet_2023mar_dyn.onnx"  # 입력 H·W를 가변으로 바꾼 사본(scripts/yunet_dynamic.py)
SFACE = "face_recognition_sface_2021dec.onnx"
MIN_SCORE = 0.6
NMS_THRESHOLD = 0.3  # cv2 FaceDetectorYN 생성 기본값과 같게
TOP_K = 5000
STRIDES = (8, 16, 32)
# TF32를 켜 두면(기본) cv2와 상자가 최대 6.2px 달라지고, 끄면 같다. 속도는 같다(2026-12-14 측정)
CUDA = ("CUDAExecutionProvider", {"use_tf32": 0})
# 검출 스레드. 기본(코어 수 16)은 오히려 느리다. 10분 영상 얼굴 찾기(디코딩과 함께)가 16개 81~84초, 4개 68~72초,
# 8개 64초(2026-12-14 측정, docs/review-verification/worker-gpu-pc.md)
CV_THREADS = 8


class Det(NamedTuple):
    """프레임 화소 기준 얼굴 상자와 점수. extra는 검출기만 아는 값(YuNet은 검출 행 전체), points는 눈·코·입 점
    (x, y)를 이어 놓은 값(없으면 빈 튜플)."""

    x: float
    y: float
    w: float
    h: float
    score: float
    extra: Any = None
    points: tuple[float, ...] = ()


Detect = Callable[[np.ndarray], list[Det]]  # RGB 프레임 -> 얼굴들
Embed = Callable[[np.ndarray, Det], np.ndarray]  # (RGB 프레임, 얼굴) -> 임베딩
Find = Callable[[np.ndarray], np.ndarray]  # RGB 프레임 -> YuNet 행들(N, 15)


class OrtYuNet:
    """cv2 FaceDetectorYN(OpenCV 5.x face_detect.cpp)의 전후처리를 그대로 옮겨 onnxruntime으로 돌린다.

    입력: RGB uint8 프레임을 오른쪽·아래로 32의 배수까지 0으로 채워 그대로 보낸다. BGR·float 변환은 사본 모델 앞단이
    GPU에서 한다(scripts/yunet_dynamic.py). 출력 행: x, y, w, h, 눈코입 5점(x, y), 점수.
    """

    def __init__(self, model: Path, providers: list, score: float = MIN_SCORE):
        import onnxruntime as ort

        self.session = ort.InferenceSession(str(model), providers=providers)
        self.score = score
        self.names = [f"{k}_{s}" for k in ("cls", "obj", "bbox", "kps") for s in STRIDES]
        self.pad, self.shape = np.zeros((1, 0, 0, 3), np.uint8), (0, 0)  # 같은 크기 프레임이 이어지므로 다시 쓴다

    def __call__(self, rgb: np.ndarray) -> np.ndarray:
        import cv2

        h, w = rgb.shape[:2]
        ph, pw = -(-h // 32) * 32, -(-w // 32) * 32
        if self.shape != (h, w):  # 크기가 바뀌면 새로 만든다: 채운 칸에 이전 프레임 화소가 남지 않게
            self.pad, self.shape = np.zeros((1, ph, pw, 3), np.uint8), (h, w)
        self.pad[0, :h, :w] = rgb
        out = dict(zip(self.names, self.session.run(self.names, {"image": self.pad})))
        rows = []
        for s in STRIDES:
            cols = pw // s
            score = np.sqrt(np.clip(out[f"cls_{s}"][0, :, 0], 0, 1) * np.clip(out[f"obj_{s}"][0, :, 0], 0, 1))
            keep = np.nonzero(score >= self.score)[0]
            if not len(keep):
                continue
            r, c = (keep // cols).astype(np.float32), (keep % cols).astype(np.float32)
            box, kps = out[f"bbox_{s}"][0, keep], out[f"kps_{s}"][0, keep].copy()
            cx, cy = (c + box[:, 0]) * s, (r + box[:, 1]) * s
            bw, bh = np.exp(box[:, 2]) * s, np.exp(box[:, 3]) * s
            kps[:, 0::2] = (kps[:, 0::2] + c[:, None]) * s
            kps[:, 1::2] = (kps[:, 1::2] + r[:, None]) * s
            rows.append(np.column_stack([cx - bw / 2, cy - bh / 2, bw, bh, kps, score[keep]]))
        if not rows:
            return np.zeros((0, 15), np.float32)
        faces = np.concatenate(rows).astype(np.float32)
        if len(faces) < 2:
            return faces
        boxes = [tuple(int(v) for v in f[:4]) for f in faces]  # cv2처럼 정수 상자로 겹침을 본다
        keep = cv2.dnn.NMSBoxes(boxes, faces[:, 14].tolist(), self.score, NMS_THRESHOLD, 1.0, TOP_K)
        return faces[np.asarray(keep, dtype=int).ravel()]


def _gpu_find(model: Path) -> Find | None:
    """CUDA로 도는 OrtYuNet. 사본·onnxruntime·CUDA 중 하나라도 없으면 None."""
    if not model.is_file():
        return None
    try:
        import onnxruntime as ort
    except ImportError:
        return None
    if CUDA[0] not in ort.get_available_providers():
        return None
    find = OrtYuNet(model, [CUDA])
    if find.session.get_providers()[0] != CUDA[0]:  # CUDA 라이브러리를 못 찾으면 조용히 CPU로 내려간다
        return None
    if find.session.get_inputs()[0].name != "image":  # uint8 입력 이전 사본: fetch_models.sh를 다시 돌려야 한다
        log.warning("얼굴 검출 사본이 예전 형식이라 cv2를 쓴다(scripts/fetch_models.sh로 다시 만든다)")
        return None
    return find


def _cv2_find(cv2, model: Path) -> Find:
    detector = cv2.FaceDetectorYN.create(str(model), "", (320, 320), MIN_SCORE)

    def find(rgb: np.ndarray) -> np.ndarray:
        bgr = np.ascontiguousarray(rgb[:, :, ::-1])
        detector.setInputSize((bgr.shape[1], bgr.shape[0]))
        _, faces = detector.detect(bgr)
        return np.zeros((0, 15), np.float32) if faces is None else faces

    return find


def load_models() -> tuple[Detect, Embed] | None:
    yunet, sface = MODEL_DIR / YUNET, MODEL_DIR / SFACE
    if not (yunet.is_file() and sface.is_file()):
        return None
    try:
        import cv2
    except ImportError:
        return None
    cv2.setNumThreads(CV_THREADS)
    find = _gpu_find(MODEL_DIR / YUNET_DYN)
    log.info("얼굴 검출: %s", "GPU(onnxruntime CUDA)" if find else "cv2")
    used = "cv2"
    if find:
        import onnxruntime as ort

        used = f"gpu:ort={ort.__version__}"
    find = find or _cv2_find(cv2, yunet)
    recognizer = cv2.FaceRecognizerSF.create(str(sface), "")

    def detect(frame: np.ndarray) -> list[Det]:
        faces = find(frame)
        return [Det(float(f[0]), float(f[1]), float(f[2]), float(f[3]), float(f[14]), f, tuple(map(float, f[4:14])))
                for f in faces]

    def embed(frame: np.ndarray, det: Det) -> np.ndarray:
        aligned = recognizer.alignCrop(np.ascontiguousarray(frame[:, :, ::-1]), det.extra)
        vec = recognizer.feature(aligned).ravel().astype(np.float32)
        return vec / (np.linalg.norm(vec) or 1.0)  # 길이 1(평균을 낼 때 얼굴마다 같은 무게)

    # 분석 캐시 키에 들어가는 검출 경로·라이브러리 버전(가중치 sha는 preprocess가 더한다, runner/analysis_cache.py)
    detect.cache_id = f"{used}:cv2={cv2.__version__}"
    return detect, embed
