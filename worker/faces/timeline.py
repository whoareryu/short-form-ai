"""render가 쓰는 흐림 시간선: 숏폼 출력 시각마다 흐릴 상자(원본 화면 비율), 그리고 프레임 흐림."""

from bisect import bisect_right
from math import ceil

import numpy as np
from PIL import Image, ImageFilter

EXPAND = 0.1  # 상자를 사방으로 폭·높이의 10%씩 키운다(흐림 타원은 이 상자 네 귀퉁이를 지나므로 실제로는 더 넓다)
FEATHER = 0.15  # 타원 바깥으로 반지름의 15%만큼 서서히 옅어진다
HOLD = 0.3  # 트랙 앞뒤로 0.3초 더 흐린다(깜빡여 얼굴이 드러나지 않게)

NEXT = 0.25  # 이웃 표본 간격이 이 초 이하일 때만 섞는다(표본은 0.2초마다, 놓친 곳은 건너뛴다)

Boxes = list[list[float]]  # [[초, x, y, w, h], …] 시간순


def smooth(boxes: Boxes) -> Boxes:
    """상자 떨림을 줄인다: 앞·뒤 표본이 바로 이웃이면 중심과 크기를 1:2:1로 섞는다. 가운데 기준이라 고르게 움직이는
    얼굴을 늦게 따라가지 않는다. 원래 상자 네 귀퉁이가 흐림 타원 밖으로 나가면 그만큼 키운다. 끝 표본과 놓친 곳 옆 표본은 그대로 둔다."""
    out = [list(b) for b in boxes]
    for k in range(1, len(boxes) - 1):
        a, b, c = boxes[k - 1], boxes[k], boxes[k + 1]
        if b[0] - a[0] > NEXT or c[0] - b[0] > NEXT:
            continue
        mid = [[p[1] + p[3] / 2, p[2] + p[4] / 2, p[3], p[4]] for p in (a, b, c)]
        cx, cy, w, h = ((p + 2 * q + r) / 4 for p, q, r in zip(*mid))
        # 원래 상자 네 귀퉁이가 흐림 타원(완전히 흐린 부분) 밖이면 그만큼 키운다
        rx, ry = w * (1 + 2 * EXPAND) / 2 ** 0.5, h * (1 + 2 * EXPAND) / 2 ** 0.5  # 타원 반지름
        reach = (abs(mid[1][0] - cx) + b[3] / 2) / rx, (abs(mid[1][1] - cy) + b[4] / 2) / ry
        grow = max(1.0, (reach[0] ** 2 + reach[1] ** 2) ** 0.5)
        w, h = w * grow, h * grow
        out[k] = [b[0], cx - w / 2, cy - h / 2, w, h]
    return out


def is_protagonist(track: dict, person_ids, track_ids=()) -> bool:
    """faces.json 트랙이 주인공인지(흐리지 않고 리프레이밍이 따라간다). 계약 3장: person_id나 near_person_id가
    protagonist_person_ids에 있거나 track_id가 protagonist_track_ids에 있다. 인물을 나눴으면 백엔드가 그 인물의
    person_id 대신 트랙 id만 보내므로 떼어 낸 트랙이 person_id로 다시 주인공이 되지 않는다. near_person_id는 person_ids와만
    비교한다(나눈 인물의 잘린 얼굴은 어느 쪽인지 모르므로 흐린다)."""
    return (track.get("person_id") in person_ids or track.get("track_id") in track_ids
            or track.get("near_person_id") in person_ids)


def blur_tracks(doc: dict, protagonist_ids: list[str], track_ids: list[str] = ()) -> list[Boxes]:
    """주인공이 아닌 트랙(person_id가 null인 트랙 포함)의 상자 목록(떨림을 줄인 것). 주인공 판정은 `is_protagonist`.
    번호판 트랙(plates, docs/design/worker-plate-blur.md)은 주인공 판정 없이 모두 흐린다."""
    people, own = set(protagonist_ids), set(track_ids)
    faces = [smooth(sorted(t["boxes"])) for t in doc.get("tracks", [])
             if t["boxes"] and not is_protagonist(t, people, own)]
    return faces + [smooth(sorted(t["boxes"])) for t in doc.get("plates", []) if t["boxes"]]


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
    """RGB 프레임의 화소 상자 (x0, y0, x1, y1)마다 그 네 귀퉁이를 지나는 타원 안을 가우시안 흐림(반경 = 상자 폭/4)으로
    제자리에서 덮는다. 타원 밖 FEATHER 띠는 원본과 서서히 섞어 가장자리가 네모로 잘리지 않게 한다."""
    h, w = frame.shape[:2]
    for bx0, by0, bx1, by1 in boxes:
        a, b = (bx1 - bx0) / 2 * 2 ** 0.5, (by1 - by0) / 2 * 2 ** 0.5
        if a < 1 or b < 1:
            continue
        cx, cy, reach = (bx0 + bx1) / 2, (by0 + by1) / 2, 1 + FEATHER
        x0, y0 = max(0, int(cx - a * reach)), max(0, int(cy - b * reach))
        x1, y1 = min(w, ceil(cx + a * reach) + 1), min(h, ceil(cy + b * reach) + 1)
        if x1 - x0 < 2 or y1 - y0 < 2:
            continue
        region = frame[y0:y1, x0:x1]
        blurred = np.asarray(Image.fromarray(np.ascontiguousarray(region))
                             .filter(ImageFilter.GaussianBlur(max(1.0, (bx1 - bx0) / 4))), dtype=np.float32)
        # 행·열 벡터를 float32로 펼친다(전체 격자를 float64로 만들면 흐림만큼 오래 걸렸다, 2026-12-14 측정)
        yy, xx = np.ogrid[y0:y1, x0:x1]
        d = np.hypot(((xx - cx) / a).astype(np.float32), ((yy - cy) / b).astype(np.float32))
        alpha = np.clip((reach - d) / np.float32(FEATHER), 0.0, 1.0)[..., None]
        frame[y0:y1, x0:x1] = np.rint(blurred * alpha + region * (1 - alpha)).astype(np.uint8)
