"""트랙을 같은 사람끼리 묶어 인물 목록(p1, p2…)을 만들고 analysis/faces.json 내용을 만든다.

인물은 또렷한 얼굴이 있는 트랙끼리만 묶어 만든다. 또렷한 얼굴이 없는 트랙(가장자리에 잘린 얼굴 등)은 약한 임베딩이
어느 인물과 충분히 가까울 때만 그 인물에 붙고, 아니면 person_id가 null(늘 흐림)이다.
"""

import numpy as np
from PIL import Image

from faces.tracks import SAMPLE_FPS, Track

SAME_PERSON = 0.4  # 코사인 유사도(SFace 같은 사람 기준 0.363보다 조금 엄격)
ATTACH_SAME = 0.55  # 약한 임베딩을 인물에 붙이는 평균 코사인(시험 영상 세 개에서 고름, 설계 3장)
MIN_SECONDS = 1.0
MAX_PERSONS = 20
FACES_VERSION = 1


def group(vecs: list[np.ndarray], threshold: float = SAME_PERSON) -> list[list[int]]:
    """평균 연결 병합. 평균 코사인 유사도가 threshold 이상인 가장 가까운 두 묶음을 계속 합친다."""
    n = len(vecs)
    if n == 0:
        return []
    m = np.stack(vecs).astype(np.float64)
    sim = m @ m.T
    np.fill_diagonal(sim, -np.inf)
    members = [[i] for i in range(n)]
    alive = np.ones(n, bool)
    while True:
        masked = np.where(alive[:, None] & alive[None, :], sim, -np.inf)
        a, b = np.unravel_index(np.argmax(masked), masked.shape)
        if masked[a, b] < threshold:
            break
        na, nb = len(members[a]), len(members[b])
        sim[a, :] = sim[:, a] = (na * sim[a, :] + nb * sim[b, :]) / (na + nb)
        sim[a, a] = -np.inf
        members[a] += members[b]
        alive[b] = False
    return [members[i] for i in range(n) if alive[i]]


def assign_persons(tracks: list[Track]) -> tuple[list[tuple[str, Image.Image]], list[str | None]]:
    """(인물 목록 [(person_id, 썸네일)], 트랙마다 person_id 또는 None). 나온 시간이 긴 순서로 최대 20명."""
    with_vec = [(i, v) for i, t in enumerate(tracks) if (v := t.embedding()) is not None]
    clusters = [[with_vec[k][0] for k in g] for g in group([v for _, v in with_vec])]
    vecs = dict(with_vec)
    attached = [[] for _ in clusters]  # 썸네일 후보는 아니다(또렷한 얼굴이 없다)
    for i, t in enumerate(tracks):
        if i in vecs or (w := t.weak_embedding()) is None or not clusters:
            continue
        sims = [np.mean([w @ vecs[j] for j in c]) for c in clusters]
        best = int(np.argmax(sims))
        if sims[best] >= ATTACH_SAME:
            attached[best].append(i)
    clusters = [c + a for c, a in zip(clusters, attached)]
    seconds = [sum(len(tracks[i].boxes) for i in c) / SAMPLE_FPS for c in clusters]
    order = sorted((k for k in range(len(clusters)) if seconds[k] >= MIN_SECONDS), key=lambda k: -seconds[k])
    persons = []
    track_person: list[str | None] = [None] * len(tracks)
    for rank, k in enumerate(order[:MAX_PERSONS], start=1):
        pid = f"p{rank}"
        biggest = max((i for i in clusters[k] if i in vecs), key=lambda i: tracks[i].thumb_side)
        persons.append((pid, tracks[biggest].thumb))
        for i in clusters[k]:
            track_person[i] = pid
    return persons, track_person


def faces_doc(tracks: list[Track], track_person: list[str | None]) -> dict:
    """analysis/faces.json. person_id가 null인 트랙은 늘 흐린다."""
    return {"version": FACES_VERSION, "sample_fps": SAMPLE_FPS, "tracks": [
        {"track_id": f"t{i}", "person_id": pid, "boxes": [[round(v, 4) for v in b] for b in t.boxes]}
        for i, (t, pid) in enumerate(zip(tracks, track_person), start=1)]}
