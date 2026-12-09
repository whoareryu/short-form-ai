"""표본 프레임마다 찾은 얼굴을 트랙으로 잇고, 트랙마다 임베딩 후보와 썸네일을 모은다.

프레임은 하나씩 흘려보낸다(전체를 메모리에 두지 않는다). 상자는 화면 비율(0~1)로 저장한다.
임베딩·썸네일은 또렷한 얼굴(충분히 크고 점수가 높고 화면 가장자리에 걸리지 않은 얼굴)에서만 뽑는다. 가장자리에 잘린
얼굴은 SFace 정렬이 틀어져 같은 사람도 다른 사람처럼 보이므로, 그런 얼굴만 있는 트랙은 약한 임베딩만 갖는다.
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
GOOD_SCORE = 0.9  # 또렷한 얼굴 점수(세 시험 영상 얼굴 점수 중앙값 0.92~0.93, 컵 로고 오검출은 0.87 이하)
EDGE_MARGIN = 0.02  # 상자가 화면 가장자리에서 폭·높이의 2% 안쪽에 있어야 또렷한 얼굴
SPLIT_SIM = 0.363  # 또렷한 얼굴이 트랙의 직전 또렷한 얼굴과 이 코사인 미만이면(SFace 같은 사람 기준) 잇지 않는다
EMBEDS_PER_TRACK = 5
THUMB_SIZE = 256
THUMB_MARGIN = 0.4  # 얼굴 크기의 40%를 사방 여백으로


@dataclass
class Track:
    boxes: list[tuple[float, float, float, float, float]] = field(default_factory=list)  # (초, x, y, w, h)
    last: int = 0  # 마지막으로 보인 표본 번호
    embeds: list[tuple[float, np.ndarray]] = field(default_factory=list)  # 또렷한 얼굴 (점수, 임베딩) 높은 5개
    weak: list[tuple[float, np.ndarray]] = field(default_factory=list)  # 또렷하지 않은 큰 얼굴 (점수, 임베딩) 5개
    last_vec: np.ndarray | None = None  # 마지막 또렷한 얼굴의 임베딩(다른 사람이 이어 붙지 않게)
    thumb: Image.Image | None = None  # 가장 큰 또렷한 얼굴
    thumb_side: float = 0.0
    eyes_cut: int = 0  # 두 눈 점이 화면 위 여백 밖인 표본 수(셀카에서 이마·눈이 잘린 얼굴)

    def embedding(self) -> np.ndarray | None:
        """또렷한 얼굴 임베딩의 평균을 길이 1로. 또렷한 얼굴이 없었으면 None."""
        return _mean(self.embeds)

    def weak_embedding(self) -> np.ndarray | None:
        """또렷하지 않은 큰 얼굴(가장자리·낮은 점수) 임베딩의 평균. 기존 인물에 붙일지만 판단한다."""
        return _mean(self.weak)


def _mean(cands: list[tuple[float, np.ndarray]]) -> np.ndarray | None:
    if not cands:
        return None
    mean = np.mean([e for _, e in cands], axis=0)
    norm = np.linalg.norm(mean)
    return mean / norm if norm > 0 else None


def is_clear(det: Det, w: int, h: int) -> bool:
    """임베딩·인물 묶기·썸네일에 쓸 또렷한 얼굴: 짧은 변 40px 이상, 점수 0.9 이상, 상자와 눈·코·입 점이 모두
    화면 가장자리 여백 안."""
    mx, my = w * EDGE_MARGIN, h * EDGE_MARGIN
    inside = all(mx <= px <= w - mx for px in det.points[0::2]) and all(my <= py <= h - my for py in det.points[1::2])
    return (min(det.w, det.h) >= EMBED_MIN_SIDE and det.score >= GOOD_SCORE and inside and det.x >= mx
            and det.y >= my and det.x + det.w <= w - mx and det.y + det.h <= h - my)


def _keep(cands: list[tuple[float, np.ndarray]], score: float, vec) -> None:
    """점수 높은 EMBEDS_PER_TRACK개만 남긴다. vec는 임베딩이거나 임베딩을 만드는 함수(필요할 때만 부른다)."""
    if len(cands) < EMBEDS_PER_TRACK or score > cands[-1][0]:
        cands.append((score, np.asarray(vec() if callable(vec) else vec, np.float32)))
        cands.sort(key=lambda e: -e[0])
        del cands[EMBEDS_PER_TRACK:]


def _cos(a: np.ndarray, b: np.ndarray) -> float:
    return float(a @ b / (np.linalg.norm(a) * np.linalg.norm(b) or 1.0))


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


def _add(track: Track, i: int, frame: np.ndarray, det: Det, box: tuple[float, ...], embed: Embed,
         vec: np.ndarray | None) -> None:
    """vec는 또렷한 얼굴의 임베딩(또렷하지 않으면 None)."""
    track.boxes.append((i / SAMPLE_FPS, *box))
    track.last = i
    if det.points and max(det.points[1], det.points[3]) < frame.shape[0] * EDGE_MARGIN:
        track.eyes_cut += 1
    if vec is not None:
        _keep(track.embeds, det.score, vec)
        track.last_vec = vec
        side = max(det.w, det.h)
        if side > track.thumb_side:
            track.thumb, track.thumb_side = _thumb(frame, det), side
    elif min(det.w, det.h) >= EMBED_MIN_SIDE:
        _keep(track.weak, det.score, lambda: embed(frame, det))


def scan(frames: Iterable[np.ndarray], detect: Detect, embed: Embed) -> list[Track]:
    """초당 SAMPLE_FPS장 표본 프레임(RGB)을 차례로 받아 트랙 목록을 만든다."""
    tracks: list[Track] = []
    for i, frame in enumerate(frames):
        h, w = frame.shape[:2]
        dets = [d for d in detect(frame) if d.score >= MIN_SCORE]
        boxes = [(d.x / w, d.y / h, d.w / w, d.h / h) for d in dets]
        vecs = [np.asarray(embed(frame, d), np.float32) if is_clear(d, w, h) else None for d in dets]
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
            last = live[ti].last_vec
            if vecs[di] is not None and last is not None and _cos(vecs[di], last) < SPLIT_SIM:
                continue  # 장면이 바뀌어 같은 자리에 다른 사람이 나왔다
            used_t.add(ti)
            used_d.add(di)
            _add(live[ti], i, frame, dets[di], boxes[di], embed, vecs[di])
        for di, det in enumerate(dets):
            if di not in used_d:
                track = Track()
                tracks.append(track)
                _add(track, i, frame, det, boxes[di], embed, vecs[di])
    return tracks
