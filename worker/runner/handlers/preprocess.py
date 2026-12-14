"""preprocess 처리기: 원본에 말소리가 있는지 판정하고, 얼굴을 찾아 인물 목록·썸네일·analysis/faces.json을 올린다.

얼굴 찾기는 cv2와 모델 파일이 있을 때만 한다(faces.models). 없으면 지금처럼 persons는 빈 목록이고 아무것도 올리지 않는다.
설계는 docs/design/worker-face-blur.md 3장.
"""

import json
import tempfile
from pathlib import Path

from faces.models import load_models
from faces.persons import assign_persons, faces_doc, near_persons
from faces.tracks import SAMPLE_FPS, scan
from faces.video import sample_frames
from media.probe import probe, silences
from runner.io import download_source, put_artifact
from runner.jobs import Context, Job, Rejected

SPEECH_MIN_RATIO = 0.2  # 말소리(무음이 아닌 구간) 비율이 이 값 이상이면 speech
MAX_SOURCE_SECONDS = 3600  # 원본 길이 상한(60분). 넘으면 fail(reason=source_too_long), 계약 2장
FACES_ARTIFACT = "analysis/faces.json"


def _media_kind(src: Path, info) -> str:
    if not info.has_audio or info.duration <= 0:
        return "silent"
    silent = sum(end - start for start, end in silences(src))
    return "speech" if 1 - silent / info.duration >= SPEECH_MIN_RATIO else "silent"


def _find_persons(src: Path, info, ctx: Context, work: Path) -> list[dict]:
    models = load_models()
    if models is None:  # 설치 승인 전: 얼굴 찾기를 건너뛴다
        return []
    detect, embed = models
    tracks = scan(sample_frames(src, info, SAMPLE_FPS), detect, embed)
    persons, track_person = assign_persons(tracks)
    result = []
    for pid, thumb in persons:
        jpg = work / f"{pid}.jpg"
        thumb.save(jpg, "JPEG", quality=90)
        name = f"persons/{pid}.jpg"
        put_artifact(ctx, name, jpg, "image/jpeg")
        result.append({"person_id": pid, "thumbnail_name": name})
    doc = work / "faces.json"
    doc.write_text(json.dumps(faces_doc(tracks, track_person, near_persons(tracks, track_person))), encoding="utf-8")
    put_artifact(ctx, FACES_ARTIFACT, doc, "application/json")
    return result


def handle_preprocess(job: Job, ctx: Context) -> dict:
    with tempfile.TemporaryDirectory(prefix="cutpick-pre-") as tmp:
        src = download_source(ctx, Path(tmp) / "source")
        info = probe(src)
        if info.duration > MAX_SOURCE_SECONDS:
            raise Rejected("source_too_long", f"원본 길이 {info.duration:.0f}초가 상한 {MAX_SOURCE_SECONDS}초를 넘는다")
        media_kind = _media_kind(src, info)
        persons = _find_persons(src, info, ctx, Path(tmp))
    return {"media_kind": media_kind, "persons": persons}
