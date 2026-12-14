"""얼굴 검출기(YuNet)와 임베더(SFace)를 작은 함수 뒤에 둔다.

cv2(opencv-python-headless)와 모델 파일(assets/models/, scripts/fetch_models.sh로 받는다)이 모두 있어야 쓴다.
하나라도 없으면 load_models()는 None이고, preprocess는 얼굴 찾기를 건너뛴다(설치 승인 전).
"""

from collections.abc import Callable
from pathlib import Path
from typing import Any, NamedTuple

import numpy as np

MODEL_DIR = Path(__file__).resolve().parent.parent / "assets" / "models"
YUNET = "face_detection_yunet_2023mar.onnx"
SFACE = "face_recognition_sface_2021dec.onnx"
MIN_SCORE = 0.6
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


def load_models() -> tuple[Detect, Embed] | None:
    yunet, sface = MODEL_DIR / YUNET, MODEL_DIR / SFACE
    if not (yunet.is_file() and sface.is_file()):
        return None
    try:
        import cv2
    except ImportError:
        return None
    cv2.setNumThreads(CV_THREADS)
    detector = cv2.FaceDetectorYN.create(str(yunet), "", (320, 320), MIN_SCORE)
    recognizer = cv2.FaceRecognizerSF.create(str(sface), "")

    def detect(frame: np.ndarray) -> list[Det]:
        bgr = np.ascontiguousarray(frame[:, :, ::-1])
        detector.setInputSize((bgr.shape[1], bgr.shape[0]))
        _, faces = detector.detect(bgr)
        if faces is None:
            return []
        return [Det(float(f[0]), float(f[1]), float(f[2]), float(f[3]), float(f[14]), f, tuple(map(float, f[4:14])))
                for f in faces]

    def embed(frame: np.ndarray, det: Det) -> np.ndarray:
        aligned = recognizer.alignCrop(np.ascontiguousarray(frame[:, :, ::-1]), det.extra)
        vec = recognizer.feature(aligned).ravel().astype(np.float32)
        return vec / (np.linalg.norm(vec) or 1.0)  # 길이 1(평균을 낼 때 얼굴마다 같은 무게)

    return detect, embed
