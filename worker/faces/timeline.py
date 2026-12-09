"""render가 쓰는 흐림 시간선: 숏폼 출력 시각마다 흐릴 상자(원본 화면 비율), 그리고 프레임 흐림."""

from bisect import bisect_right

import numpy as np
from PIL import Image, ImageFilter

EXPAND = 0.25  # 상자를 사방으로 폭·높이의 25%씩 키운다
HOLD = 0.3  # 트랙 앞뒤로 0.3초 더 흐린다(깜빡여 얼굴이 드러나지 않게)

Boxes = list[list[float]]  # [[초, x, y, w, h], …] 시간순


def blur_tracks(doc: dict, protagonist_ids: list[str]) -> list[Boxes]:
    """주인공이 아닌 트랙(person_id가 null인 트랙 포함)의 상자 목록."""
    keep = set(protagonist_ids)
    return [sorted(t["boxes"]) for t in doc.get("tracks", []) if t["boxes"] and t.get("person_id") not in keep]


def box_at(boxes: Boxes, t: float) -> tuple[float, float, float, float] | None:
    """t초(원본)의 상자(키운 뒤). 표본 사이는 선형 보간, 앞뒤로 HOLD초 유지, 그 밖은 None."""
    if t < boxes[0][0] - HOLD or t > boxes[-1][0] + HOLD:
        return None
    k = bisect_right([b[0] for b in boxes], t)
    if k == 0:
        x, y, w, h = boxes[0][1:]
    elif k == len(boxes):
        x, y, w, h = boxes[-1][1:]
    else:
        (t0, *a), (t1, *b) = boxes[k - 1], boxes[k]
        f = (t - t0) / (t1 - t0) if t1 > t0 else 0.0
        x, y, w, h = (p + (q - p) * f for p, q in zip(a, b))
    return x - w * EXPAND, y - h * EXPAND, w * (1 + 2 * EXPAND), h * (1 + 2 * EXPAND)


def source_time(cuts: list[dict], t_out: float) -> float:
    """숏폼 출력 t초가 원본 몇 초인지(컷을 이어 붙인 순서대로)."""
    for cut in cuts:
        length = cut["end"] - cut["start"]
        if t_out < length:
            return cut["start"] + t_out
        t_out -= length
    return cuts[-1]["end"]


class Timeline:
    """숏폼 하나의 흐림 시간선. 컷 구간(앞뒤 HOLD 포함)에 걸치는 트랙만 남긴다. 비었으면 거짓."""

    def __init__(self, tracks: list[Boxes], cuts: list[dict]):
        self.cuts = cuts
        self.tracks = [b for b in tracks if any(b[0][0] - HOLD <= c["end"] and b[-1][0] + HOLD >= c["start"]
                                                for c in cuts)]

    def __bool__(self) -> bool:
        return bool(self.tracks)

    def boxes(self, t_out: float) -> list[tuple[float, float, float, float]]:
        t = source_time(self.cuts, t_out)
        return [box for b in self.tracks if (box := box_at(b, t)) is not None]


def blur_frame(frame: np.ndarray, boxes: list[tuple[int, int, int, int]]) -> None:
    """RGB 프레임의 화소 상자 (x0, y0, x1, y1)마다 가우시안 흐림(반경 = 상자 폭/4)을 제자리에 건다."""
    h, w = frame.shape[:2]
    for x0, y0, x1, y1 in boxes:
        x0, y0, x1, y1 = max(0, x0), max(0, y0), min(w, x1), min(h, y1)
        if x1 - x0 < 2 or y1 - y0 < 2:
            continue
        region = Image.fromarray(np.ascontiguousarray(frame[y0:y1, x0:x1]))
        frame[y0:y1, x0:x1] = np.asarray(region.filter(ImageFilter.GaussianBlur(max(1.0, (x1 - x0) / 4))))
