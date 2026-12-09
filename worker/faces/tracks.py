"""표본 프레임마다 찾은 얼굴을 트랙으로 잇고, 트랙마다 임베딩 후보와 썸네일을 모은다.

프레임은 하나씩 흘려보낸다(전체를 메모리에 두지 않는다). 상자는 화면 비율(0~1)로 저장한다.
"""

from collections.abc import Iterable
from dataclasses import dataclass, field

import numpy as np
from PIL import Image

from faces.models import MIN_SCORE, Det, Detect, Embed

SAMPLE_FPS = 5
LINK_IOU = 0.3
MAX_MISSES = 2  # 2표본(0.4초)까지 놓쳐도 잇는다
EMBED_MIN_SIDE = 40  # 짧은 변이 이 화소 이상인 얼굴만 임베딩
EMBEDS_PER_TRACK = 5
THUMB_SIZE = 256
THUMB_MARGIN = 0.4  # 얼굴 크기의 40%를 사방 여백으로


@dataclass
class Track:
    boxes: list[tuple[float, float, float, float, float]] = field(default_factory=list)  # (초, x, y, w, h)
    last: int = 0  # 마지막으로 보인 표본 번호
    embeds: list[tuple[float, np.ndarray]] = field(default_factory=list)  # (점수, 임베딩) 점수 높은 5개
    thumb: Image.Image | None = None
    thumb_side: float = 0.0

    def embedding(self) -> np.ndarray | None:
        """임베딩 후보의 평균을 길이 1로. 큰 얼굴이 한 번도 없었으면 None."""
        if not self.embeds:
            return None
        mean = np.mean([e for _, e in self.embeds], axis=0)
        norm = np.linalg.norm(mean)
        return mean / norm if norm > 0 else None


def iou(a: tuple[float, ...], b: tuple[float, ...]) -> float:
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    iw = max(0.0, min(ax + aw, bx + bw) - max(ax, bx))
    ih = max(0.0, min(ay + ah, by + bh) - max(ay, by))
    inter = iw * ih
    union = aw * ah + bw * bh - inter
    return inter / union if union > 0 else 0.0


def _thumb(frame: np.ndarray, det: Det) -> Image.Image:
    """얼굴 가운데 정사각형(여백 40%)을 잘라 256px로. 화면 밖으로 넘치면 안쪽으로 민다."""
    h, w = frame.shape[:2]
    side = min(max(det.w, det.h) * (1 + 2 * THUMB_MARGIN), w, h)
    left = min(max(det.x + det.w / 2 - side / 2, 0), w - side)
    top = min(max(det.y + det.h / 2 - side / 2, 0), h - side)
    x0, y0, s = int(round(left)), int(round(top)), max(1, int(round(side)))
    crop = frame[y0:y0 + s, x0:x0 + s]
    return Image.fromarray(np.ascontiguousarray(crop)).resize((THUMB_SIZE, THUMB_SIZE), Image.LANCZOS)


def _add(track: Track, i: int, frame: np.ndarray, det: Det, box: tuple[float, ...], embed: Embed) -> None:
    track.boxes.append((i / SAMPLE_FPS, *box))
    track.last = i
    if min(det.w, det.h) >= EMBED_MIN_SIDE and (
            len(track.embeds) < EMBEDS_PER_TRACK or det.score > track.embeds[-1][0]):
        track.embeds.append((det.score, np.asarray(embed(frame, det), np.float32)))
        track.embeds.sort(key=lambda e: -e[0])
        del track.embeds[EMBEDS_PER_TRACK:]
    side = max(det.w, det.h)
    if side > track.thumb_side:
        track.thumb, track.thumb_side = _thumb(frame, det), side


def scan(frames: Iterable[np.ndarray], detect: Detect, embed: Embed) -> list[Track]:
    """초당 SAMPLE_FPS장 표본 프레임(RGB)을 차례로 받아 트랙 목록을 만든다."""
    tracks: list[Track] = []
    for i, frame in enumerate(frames):
        h, w = frame.shape[:2]
        dets = [d for d in detect(frame) if d.score >= MIN_SCORE]
        boxes = [(d.x / w, d.y / h, d.w / w, d.h / h) for d in dets]
        live = [t for t in tracks if i - t.last <= MAX_MISSES + 1]
        # 탐욕 매칭: IoU가 큰 짝부터 잇는다
        pairs = sorted(((iou(t.boxes[-1][1:], b), ti, di) for ti, t in enumerate(live) for di, b in enumerate(boxes)),
                       reverse=True)
        used_t, used_d = set(), set()
        for score, ti, di in pairs:
            if score < LINK_IOU:
                break
            if ti in used_t or di in used_d:
                continue
            used_t.add(ti)
            used_d.add(di)
            _add(live[ti], i, frame, dets[di], boxes[di], embed)
        for di, det in enumerate(dets):
            if di not in used_d:
                track = Track()
                tracks.append(track)
                _add(track, i, frame, det, boxes[di], embed)
    return tracks
