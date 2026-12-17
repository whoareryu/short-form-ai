"""트랙을 같은 사람끼리 묶어 인물 목록(p1, p2…)을 만들고 analysis/faces.json 내용을 만든다.

인물은 또렷한 얼굴이 있는 트랙끼리만 묶어 만든다. 또렷한 얼굴이 없는 트랙(가장자리에 잘린 얼굴 등)은 약한 임베딩이
어느 인물과 충분히 가까울 때만 그 인물에 붙고, 아니면 person_id가 null이다. null 트랙 중 주인공일 수 있는 것은
near_person_id를 남겨 render가 그 인물이 주인공으로 뽑혔을 때 흐리지 않게 한다(설계 3장).
"""

import numpy as np
from PIL import Image

from faces.tracks import SAMPLE_FPS, Track

SAME_PERSON = 0.4  # 코사인 유사도(SFace 같은 사람 기준 0.363보다 조금 엄격)
ATTACH_SAME = 0.55  # 약한 임베딩을 인물에 붙이는 평균 코사인(시험 영상 세 개에서 고름, 설계 3장)
NEAR_KEEP = 0.4  # null 약한 트랙의 가장 가까운 인물 평균 코사인이 이 값 이상이면 near_person_id(설계 3장)
EYES_CUT_SHARE = 0.5  # 두 눈이 화면 위로 나간 표본이 이 비율 이상인 null 트랙은 가장 오래 나온 인물(p1) 가까이로 본다
MIN_SECONDS = 1.0
MAX_PERSONS = 20
FACES_VERSION = 1
MAX_TRACKS = 2000  # preprocess 결과의 트랙 상한(계약 4장)
MAX_TRACK_THUMBS = 40  # 그중 썸네일이 있는 트랙 상한(계약 4장)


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


def near_persons(tracks: list[Track], track_person: list[str | None]) -> list[tuple[str, float] | None]:
    """person_id가 null이고 또렷한 얼굴이 없는 트랙마다 (가까운 인물, 평균 코사인) 또는 None.

    두 눈이 화면 위로 나간 표본이 절반 이상이면 가장 오래 나온 인물(p1)로 본다. 눈이 없는 얼굴은 임베딩으로 누군지
    알 수 없고, 시험 영상에서 이런 트랙은 셀카를 찍는 주인공뿐이었다. 그 밖에는 약한 임베딩과 평균 코사인이 가장
    높은 인물이 NEAR_KEEP 이상일 때만."""
    members: dict[str, list[np.ndarray]] = {}
    for t, pid in zip(tracks, track_person):
        if pid is not None and (v := t.embedding()) is not None:
            members.setdefault(pid, []).append(v)
    near: list[tuple[str, float] | None] = [None] * len(tracks)
    if not members:
        return near
    for i, (t, pid) in enumerate(zip(tracks, track_person)):
        if pid is not None or t.embedding() is not None:
            continue
        w = t.weak_embedding()
        sims = {p: float(np.mean([w @ v for v in vs])) for p, vs in members.items()} if w is not None else {}
        if t.eyes_cut >= EYES_CUT_SHARE * len(t.boxes) and "p1" in members:
            near[i] = ("p1", sims.get("p1", 0.0))
        elif sims:
            best = max(sims, key=sims.get)
            if sims[best] >= NEAR_KEEP:
                near[i] = (best, sims[best])
    return near


def faces_doc(tracks: list[Track], track_person: list[str | None],
              near: list[tuple[str, float] | None] | None = None) -> dict:
    """analysis/faces.json. person_id가 null인 트랙은 흐린다. 다만 near_person_id가 주인공으로 뽑힌 인물이면 render가
    흐리지 않는다(주인공의 잘린 얼굴)."""
    near = near or [None] * len(tracks)
    out = []
    for i, (t, pid, nr) in enumerate(zip(tracks, track_person, near), start=1):
        doc = {"track_id": f"t{i}", "person_id": pid}
        if nr is not None:
            doc["near_person_id"], doc["near_similarity"] = nr[0], round(nr[1], 4)
        doc["boxes"] = [[round(v, 4) for v in b] for b in t.boxes]
        out.append(doc)
    return {"version": FACES_VERSION, "sample_fps": SAMPLE_FPS, "tracks": out}


def track_thumbnail(track_id: str) -> str:
    return f"tracks/{track_id}.jpg"


def person_tracks(doc: dict, sides: dict[str, float]) -> dict[str, list[dict]]:
    """인물마다 그 인물로 묶인 faces.json 트랙 목록 `[{track_id, thumbnail_name}]`(계약 4장 `tracks`).

    sides는 또렷한 얼굴이 있는 트랙의 가장 큰 얼굴 변(화소)이다. 썸네일은 MAX_TRACK_THUMBS개까지만 두는데, 인물마다
    가장 큰 얼굴 트랙 하나를 먼저 남기고 나머지는 나온 시간이 긴 트랙부터 채운다. 그 밖과 또렷한 얼굴이 없는 트랙은
    null이다. 트랙이 MAX_TRACKS개를 넘으면 썸네일 없는 짧은 트랙부터 뺀다. 순서는 썸네일 얼굴이 큰 트랙부터, 그다음
    썸네일 없는 트랙을 나온 시간이 긴 순서로."""
    tracks = [t for t in doc.get("tracks", []) if t.get("person_id") is not None]
    length = {t["track_id"]: len(t["boxes"]) for t in tracks}
    by_person: dict[str, list[str]] = {}
    for t in tracks:
        by_person.setdefault(t["person_id"], []).append(t["track_id"])
    thumbs = set()
    for ids in by_person.values():
        clear = [i for i in ids if i in sides]
        if clear:
            thumbs.add(max(clear, key=lambda i: sides[i]))
    rest = sorted((i for i in length if i in sides and i not in thumbs), key=lambda i: -length[i])
    thumbs.update(rest[:max(0, MAX_TRACK_THUMBS - len(thumbs))])
    if len(length) > MAX_TRACKS:
        keep = set(sorted(length, key=lambda i: (i not in thumbs, -length[i]))[:MAX_TRACKS])
        by_person = {p: [i for i in ids if i in keep] for p, ids in by_person.items()}
    return {p: [{"track_id": i, "thumbnail_name": track_thumbnail(i) if i in thumbs else None}
                for i in sorted(ids, key=lambda i: (i not in thumbs, -sides.get(i, 0) if i in thumbs else -length[i]))]
            for p, ids in by_person.items()}
