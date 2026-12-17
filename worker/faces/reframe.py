"""plan이 쓰는 리프레이밍: 주인공 얼굴을 따라가는 9:16 크롭 중심 키프레임(EDL reframe, docs/design/worker-reframe.md 3장).

원본 높이 전체를 쓰는 크롭이라 x만 움직인다(cy는 늘 0.5). 0.2초마다 출력 시각을 찍어 데드존 → 지수 이동 평균 → 최대 속도로
따라가고, 컷 경계와 원본의 장면 전환에서는 같은 t의 키 두 개로 순간 이동한다. render는 키 사이를 직선으로 잇는다(`cx_at`).
"""

from bisect import bisect_right
from math import ceil

from faces.timeline import is_protagonist
from faces.tracks import SAMPLE_FPS

STEP = 1 / SAMPLE_FPS  # 0.2초
MIN_VISIBLE = 0.6  # 출력 시간의 이 비율 이상에서 주인공 얼굴이 보여야 한다
MAX_APART = 0.2  # 주인공과 다른 얼굴이 크롭 폭보다 멀리 떨어져 함께 나오는 시간이 이 비율 미만이어야 한다
DEAD_ZONE = 0.15  # 크롭 폭 대비. 목표가 이 안이면 움직이지 않는다
ALPHA = 0.3  # 지수 이동 평균(시간 상수 약 0.56초)
MAX_SPEED = 0.4  # 크롭 폭/초
SWITCH_GAP = 0.4  # 주인공 트랙이 끝나고 이 초 안에 다른 트랙이 시작하면 장면 전환
TOLERANCE = 0.002  # 키 줄이기: 이웃을 잇는 직선과 원본 폭의 0.2% 안이면 지운다

Track = list[list[float]]  # [[초, x, y, w, h], …] 시간순, 화면 비율


def crop_ratio(width: int, height: int) -> float:
    """원본 높이 전체를 쓰는 9:16 크롭 폭(짝수 화소)의 원본 폭 대비 비율. render의 `_crop_size`와 같은 값이다."""
    w = height * 9 // 16
    return (w - w % 2) / width


def _center(track: Track, t: float) -> tuple[float, float] | None:
    """t초(원본)의 얼굴 상자 중심 x와 넓이. 표본 사이는 선형 보간, 트랙 밖이면 None(`box_at`과 달리 키우지 않는다)."""
    if t < track[0][0] or t > track[-1][0]:
        return None
    k = bisect_right([b[0] for b in track], t)
    if k == len(track):
        k -= 1
    (t0, *a), (t1, *b) = track[max(0, k - 1)], track[k]
    f = (t - t0) / (t1 - t0) if t1 > t0 else 0.0
    x, _, w, h = (p + (q - p) * f for p, q in zip(a, b))
    return x + w / 2, w * h


def _split(doc: dict, protagonist_ids: list[str], track_ids: list[str] = ()) -> tuple[list[Track], list[Track]]:
    """(주인공 트랙, 그 밖 트랙). 주인공 기준은 흐리지 않는 트랙과 같다(`faces/timeline.py`의 `is_protagonist`)."""
    people, own = set(protagonist_ids), set(track_ids)
    mine, others = [], []
    for t in doc.get("tracks", []):
        if t["boxes"]:
            (mine if is_protagonist(t, people, own) else others).append(sorted(t["boxes"]))
    return mine, others


def _samples(cuts: list[dict]):
    """컷마다 (출력 시작 시각, 출력 끝 시각, [(출력 시각, 원본 시각), …]) 0.2초 간격."""
    offset = 0.0
    for cut in cuts:
        length = cut["end"] - cut["start"]
        n = max(1, ceil(length / STEP - 1e-9))  # k * STEP < length
        # faces.json 시각(소수 넷째 자리)과 맞게 반올림한다. 2.4000000000000004처럼 트랙 끝을 넘지 않게
        yield offset, offset + length, [(min(round(offset + k * STEP, 4), offset + length),
                                         round(cut["start"] + k * STEP, 4)) for k in range(n)]
        offset += length


def _pick(tracks: list[Track], t: float) -> tuple[int, float] | None:
    """t초에 보이는 주인공 트랙 중 상자가 가장 큰 것의 (번호, 중심 x)."""
    best = None
    for i, track in enumerate(tracks):
        c = _center(track, t)
        if c is not None and (best is None or c[1] > best[2]):
            best = (i, c[0], c[1])
    return best and (best[0], best[1])


def judge(doc: dict, protagonist_ids: list[str], cuts: list[dict], width: int, height: int,
          track_ids: list[str] = ()) -> tuple[float, float]:
    """(주인공 얼굴이 보이는 출력 시간 비율, 주인공과 다른 얼굴이 크롭 폭보다 멀리 떨어져 함께 나오는 비율). 2.1의 3·4번."""
    mine, others = _split(doc, protagonist_ids, track_ids)
    cw = crop_ratio(width, height)
    total = visible = apart = 0
    for _, _, points in _samples(cuts):
        for _, src in points:
            total += 1
            got = _pick(mine, src)
            if got is None:
                continue
            visible += 1
            if any((c := _center(o, src)) is not None and abs(c[0] - got[1]) > cw for o in others):
                apart += 1
    return (visible / total, apart / total) if total else (0.0, 0.0)


def _follow(mine: list[Track], points: list[tuple[float, float]], cw: float) -> list[tuple[float, float]]:
    """컷 하나의 (출력 시각, 크롭 중심) 목록. 같은 출력 시각이 두 번이면 순간 이동이다."""
    lo, hi = cw / 2, 1 - cw / 2
    picks = [_pick(mine, src) for _, src in points]
    first = next((p[1] for p in picks if p is not None), 0.5)  # 컷 시작부터 없으면 처음 보이는 위치, 내내 없으면 0.5
    dead, max_step = DEAD_ZONE * cw, MAX_SPEED * cw * STEP
    out: list[tuple[float, float]] = []
    pos, last, target = min(max(first, lo), hi), None, first
    for (t, src), pick in zip(points, picks):
        if pick is not None:
            target = pick[1]
        goal = min(max(target, lo), hi)
        d = goal - pos
        if pick is not None and last is not None and pick[0] != last and abs(d) > dead:
            # 앞 트랙이 끝나고 SWITCH_GAP초 안에 다른 트랙이 시작했으면 원본의 장면 전환
            prev, cur = mine[last], mine[pick[0]]
            if prev[-1][0] <= src and cur[0][0] - prev[-1][0] <= SWITCH_GAP:
                out.append((t, pos))
                pos = goal
                out.append((t, pos))
                last = pick[0]
                continue
        if abs(d) > dead:
            pulled = goal - dead if d > 0 else goal + dead
            step = ALPHA * (pulled - pos)
            pos += max(-max_step, min(max_step, step))
        if pick is not None:
            last = pick[0]
        out.append((t, pos))
    return out


def _thin(points: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """이웃 키를 잇는 직선과 TOLERANCE 안으로 맞는 키를 지운다(처음과 끝, 순간 이동 키는 남는다)."""
    keep = [points[0]]
    i = 0
    while i < len(points) - 1:
        j = i + 1
        # i에서 j+1까지 직선으로 그 사이 키가 모두 맞으면 j를 건너뛴다
        while j + 1 < len(points) and points[j + 1][0] > points[i][0] and all(
                abs(points[i][1] + (points[j + 1][1] - points[i][1]) * (p[0] - points[i][0])
                    / (points[j + 1][0] - points[i][0]) - p[1]) <= TOLERANCE
                for p in points[i + 1:j + 1]):
            j += 1
        keep.append(points[j])
        i = j
    return keep


def reframe_keys(doc: dict, protagonist_ids: list[str], cuts: list[dict], width: int, height: int,
                 track_ids: list[str] = ()) -> list[dict]:
    """EDL reframe 키 목록 `[{t, cx, cy}]`. 리프레이밍이 맞지 않으면 빈 목록(지금 배치). 2.1의 네 조건을 본다.
    track_ids는 payload `protagonist_track_ids`(인물을 나눈 경우)."""
    if not (protagonist_ids or track_ids) or width * 16 <= height * 9:
        return []
    visible, apart = judge(doc, protagonist_ids, cuts, width, height, track_ids)
    if visible < MIN_VISIBLE or apart >= MAX_APART:
        return []
    mine, _ = _split(doc, protagonist_ids, track_ids)
    cw = crop_ratio(width, height)
    keys: list[tuple[float, float]] = []
    for _, end, points in _samples(cuts):
        followed = _follow(mine, points, cw)
        followed.append((end, followed[-1][1]))  # 컷 끝까지 마지막 위치를 유지한다
        if keys and abs(keys[-1][1] - followed[0][1]) <= TOLERANCE:
            followed = followed[1:]  # 컷이 바뀌어도 위치가 같으면 순간 이동 키가 필요 없다
        keys += followed
    keys = _thin(keys)
    if len(keys) > 1 and abs(keys[-1][1] - keys[-2][1]) <= TOLERANCE:
        keys.pop()  # 마지막 키 뒤로는 그 값을 유지한다
    return [{"t": t, "cx": round(cx, 4), "cy": 0.5} for t, cx in keys]


def cx_at(keys: list[dict], t: float) -> float:
    """출력 t초의 크롭 중심 x. 키 사이는 직선, 첫 키 앞과 마지막 키 뒤는 그 값, 같은 t인 두 키는 뒤 값(순간 이동)."""
    k = bisect_right([key["t"] for key in keys], t)
    if k == 0:
        return keys[0]["cx"]
    if k == len(keys):
        return keys[-1]["cx"]
    a, b = keys[k - 1], keys[k]
    return a["cx"] + (b["cx"] - a["cx"]) * (t - a["t"]) / (b["t"] - a["t"])
