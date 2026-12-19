"""여행일지 사진 정리: 주인공을 뺀 얼굴과 번호판을 흐린다(여행일지 compose).

주인공은 사진 2장 이상에 나온 얼굴 묶음(SFace 임베딩, faces.persons.group) 중 가장 많은 사진에 나온 1명이다
(같으면 얼굴 수, 그다음 먼저 나온 묶음, `pick_protagonist`). 없으면 모든 얼굴을 흐린다. 임베딩을 못 낸 얼굴(작거나 잘린
얼굴)은 늘 흐린다. 영상 여행일지·브이로그(diary_compose)는 클립 트랙과 사진 얼굴을 함께 묶어 주인공을 정하고, 남길 얼굴을
`keep`으로 넘긴다.
흐림 모양은 영상 흐림과 같다(faces.timeline: 상자 사방 EXPAND, 타원 가우시안, 가장자리 섞기). EXIF는 exif.py가 지운다.
"""

import logging
from collections.abc import Callable

import numpy as np

from faces.models import Detect, Embed
from faces.persons import group
from faces.plates import DetectPlates
from faces.timeline import EXPAND, blur_frame
from faces.tracks import is_clear

log = logging.getLogger(__name__)


def _pixel_box(x: float, y: float, w: float, h: float) -> tuple[int, int, int, int]:
    """화소 상자를 사방 EXPAND만큼 키운다. 화면 밖으로 나가도 자르지 않는다(타원 중심이 그대로이게, blur_frame이 자른다)."""
    return (int(x - w * EXPAND), int(y - h * EXPAND), int(np.ceil(x + w * (1 + EXPAND))),
            int(np.ceil(y + h * (1 + EXPAND))))


def pick_protagonist(groups: list[tuple[set[int], float]]) -> int | None:
    """groups[g] = (그 묶음이 나온 입력 번호들, 나온 초). 입력 2개 이상에 나온 묶음 중 (입력 수, 나온 초)가 가장 큰 묶음의
    번호(같으면 앞 묶음). 없으면 None(모든 얼굴을 흐린다)."""
    best = None
    for g, (inputs, seconds) in enumerate(groups):
        if len(inputs) < 2:
            continue
        rank = (len(inputs), seconds)
        if best is None or rank > best[0]:
            best = (rank, g)
    return None if best is None else best[1]


Keep = Callable[[int, object], bool]  # (사진 번호, 얼굴 Det) -> 흐리지 않을 주인공 얼굴인가


def blur_photos(images: list[np.ndarray], detect: Detect, embed: Embed, detect_plates: DetectPlates,
                keep: Keep | None = None) -> dict:
    """images(RGB, 제자리에서 고친다)의 주인공이 아닌 얼굴과 번호판을 흐린다. 센 값(로그용 수)만 돌려준다.
    keep을 주면 주인공을 여기서 고르지 않고 keep이 참인 얼굴만 남긴다(영상과 사진을 함께 묶은 주인공)."""
    faces = [(i, det) for i, img in enumerate(images) for det in detect(img)]
    if keep is not None:
        kept = {k for k, (i, det) in enumerate(faces) if keep(i, det)}
    else:
        with_vec = []
        for k, (i, det) in enumerate(faces):
            h, w = images[i].shape[:2]
            if is_clear(det, w, h):
                with_vec.append((k, embed(images[i], det)))
        members = sorted(([with_vec[m][0] for m in g] for g in group([v for _, v in with_vec])), key=min)
        best = pick_protagonist([({faces[k][0] for k in ks}, float(len(ks))) for ks in members])
        kept = set(members[best]) if best is not None else set()
    blurred_faces = plates = 0
    for i, img in enumerate(images):
        h, w = img.shape[:2]
        boxes = [_pixel_box(d.x, d.y, d.w, d.h) for k, (j, d) in enumerate(faces) if j == i and k not in kept]
        blurred_faces += len(boxes)
        found = detect_plates(img)
        plates += len(found)
        boxes += [_pixel_box(x * w, y * h, bw * w, bh * h) for x, y, bw, bh, _ in found]
        blur_frame(img, boxes)
    counts = {"faces": len(faces), "protagonist_faces": len(kept), "blurred_faces": blurred_faces, "plates": plates}
    log.info("여행 사진 흐림: %s", counts)
    return counts
