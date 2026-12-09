"""render가 쓰는 흐림 시간선: 숏폼 출력 시각마다 흐릴 상자(원본 화면 비율), 그리고 프레임 흐림."""

from bisect import bisect_right
from math import ceil

import numpy as np
from PIL import Image, ImageFilter

EXPAND = 0.25  # 상자를 사방으로 폭·높이의 25%씩 키운다
HOLD = 0.3  # 트랙 앞뒤로 0.3초 더 흐린다(깜빡여 얼굴이 드러나지 않게)

Boxes = list[list[float]]  # [[초, x, y, w, h], …] 시간순


def blur_tracks(doc: dict, protagonist_ids: list[str]) -> list[Boxes]:
    """주인공이 아닌 트랙(person_id가 null인 트랙 포함)의 상자 목록. null이어도 near_person_id가 주인공이면
    (주인공의 잘린 얼굴) 흐리지 않는다."""
    keep = set(protagonist_ids)
    return [sorted(t["boxes"]) for t in doc.get("tracks", [])
            if t["boxes"] and t.get("person_id") not in keep and t.get("near_person_id") not in keep]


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


def cut_frames(cut: dict, fps: float) -> tuple[int, int]:
    """컷이 남기는 원본 프레임 번호 [첫, 끝). render의 trim과 같게 밀리초로 반올림한 start ≤ 시각 < end인 프레임
    (원본 프레임 k의 시각은 k/fps). 경계에 딱 맞는 시각이 부동소수 오차로 밀리지 않게 조금 깎는다."""
    first, end = (ceil(round(cut[k], 3) * fps - 1e-6) for k in ("start", "end"))
    return first, max(first, end)


def source_time(cuts: list[dict], n: int, fps: float) -> float:
    """숏폼 출력 n번째 프레임이 원본 몇 초인지. 컷 길이를 end - start가 아니라 첫 ffmpeg가 실제로 내보내는
    프레임 수로 센다(컷이 많아도 시각이 밀리지 않게)."""
    for cut in cuts:
        first, end = cut_frames(cut, fps)
        if n < end - first:
            return (first + n) / fps
        n -= end - first
    return cuts[-1]["end"]


class Timeline:
    """숏폼 하나의 흐림 시간선. 컷 구간(앞뒤 HOLD 포함)에 걸치는 트랙만 남긴다. 비었으면 거짓."""

    def __init__(self, tracks: list[Boxes], cuts: list[dict], fps: float):
        self.cuts, self.fps = cuts, fps
        self.tracks = [b for b in tracks if any(b[0][0] - HOLD <= c["end"] and b[-1][0] + HOLD >= c["start"]
                                                for c in cuts)]

    def __bool__(self) -> bool:
        return bool(self.tracks)

    def boxes(self, n: int) -> list[tuple[float, float, float, float]]:
        """출력 n번째 프레임에서 흐릴 상자들."""
        t = source_time(self.cuts, n, self.fps)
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
