"""preprocess 처리기: 원본에 말소리가 있는지 판정하고, 얼굴을 찾아 인물 목록·썸네일·analysis/faces.json을 올린다.

얼굴 찾기는 cv2와 모델 파일이 있을 때만 한다(faces.models). 없으면 지금처럼 persons는 빈 목록이고 아무것도 올리지 않는다.
설계는 docs/design/worker-face-blur.md 3장.
번호판은 얼굴 찾기와 같은 표본 프레임에서 찾아 faces.json의 plates에 넣는다. 번호판 모델이 없으면 plates 키가 없다
(faces.plates, docs/design/worker-plate-blur.md).
"""

import io
import json
import tempfile
from pathlib import Path

from faces import models as face_models
from faces import plates as plate_models
from faces.models import load_models
from faces.persons import assign_persons, faces_doc, near_persons
from faces.plates import PlateTracks, load_plate_detector
from faces.tracks import SAMPLE_FPS, scan
from faces.video import sample_frames
from media.probe import probe, silences
from runner.analysis_cache import cached, code_id, model_sha256
from runner.io import download_source, put_artifact
from runner.jobs import Context, Job, Rejected

SPEECH_MIN_RATIO = 0.2  # 말소리(무음이 아닌 구간) 비율이 이 값 이상이면 speech
MAX_SOURCE_SECONDS = 3600  # 원본 길이 상한(60분). 넘으면 fail(reason=source_too_long), 계약 2장
FACES_ARTIFACT = "analysis/faces.json"
PERSONS = "persons.json"  # 캐시 항목 안의 인물 목록(산출물이 아니다)
# 얼굴 찾기 결과에 영향을 주는 코드. 바뀌면 분석 캐시가 무효가 된다(runner/analysis_cache.py)
# faces/video.py가 회전·HDR 판정과 TO_SDR을 media/probe.py, render/compose.py에서 가져온다
FACES_CODE = ("faces/models.py", "faces/tracks.py", "faces/persons.py", "faces/video.py", "faces/plates.py",
              "runner/handlers/preprocess.py", "media/probe.py", "render/compose.py")


def _media_kind(src: Path, info) -> str:
    if not info.has_audio or info.duration <= 0:
        return "silent"
    silent = sum(end - start for start, end in silences(src))
    return "speech" if 1 - silent / info.duration >= SPEECH_MIN_RATIO else "silent"


def _scan(src: Path, info, detect, embed, detect_plates=None) -> dict[str, bytes]:
    """얼굴(과 번호판 검출기가 있으면 번호판)을 찾아 {산출물 이름: 내용}과 인물 목록(PERSONS)을 만든다."""
    frames = sample_frames(src, info, SAMPLE_FPS)
    plates = PlateTracks(detect_plates) if detect_plates else None
    tracks = scan(plates.watch(frames) if plates else frames, detect, embed)
    persons, track_person = assign_persons(tracks)
    files, listing = {}, []
    for pid, thumb in persons:
        buf = io.BytesIO()
        thumb.save(buf, "JPEG", quality=90)
        name = f"persons/{pid}.jpg"
        files[name] = buf.getvalue()
        listing.append({"person_id": pid, "thumbnail_name": name})
    doc = faces_doc(tracks, track_person, near_persons(tracks, track_person))
    if plates:
        doc["plates"] = plates.doc()
    files[FACES_ARTIFACT] = json.dumps(doc).encode("utf-8")
    files[PERSONS] = json.dumps(listing).encode("utf-8")
    return files


def _faces_version(detect, detect_plates=None) -> str | None:
    """분석 캐시의 얼굴 찾기 버전: 검출 경로·라이브러리, 번호판 실행 경로(없으면 plates=none), 모델 파일 sha, 코드.
    가짜 검출기(cache_id 없음)면 None. 가짜 번호판 검출기(cache_id 없음)도 캐시를 쓰지 않는다."""
    used = getattr(detect, "cache_id", None)
    plates = getattr(detect_plates, "cache_id", None) if detect_plates else "plates=none"
    if used is None or plates is None:
        return None
    names = (face_models.YUNET, face_models.YUNET_DYN, face_models.SFACE, *plate_models.MODELS)
    weights = [f"{n}={model_sha256(face_models.MODEL_DIR / n)[:16]}" for n in names
               if (face_models.MODEL_DIR / n).is_file()]
    return ":".join([used, plates, *weights, code_id(*FACES_CODE)])


def _find_persons(src: Path, info, ctx: Context, work: Path) -> list[dict]:
    models = load_models()
    if models is None:  # 설치 승인 전: 얼굴 찾기를 건너뛴다
        return []
    detect, embed = models
    detect_plates = load_plate_detector()  # 번호판 모델이 없으면 None(번호판을 찾지 않는다)
    files = cached("faces", src, lambda: _faces_version(detect, detect_plates),
                   lambda: _scan(src, info, detect, embed, detect_plates))
    persons = json.loads(files[PERSONS])
    for p in persons:
        jpg = work / f"{p['person_id']}.jpg"
        jpg.write_bytes(files[p["thumbnail_name"]])
        put_artifact(ctx, p["thumbnail_name"], jpg, "image/jpeg")
    doc = work / "faces.json"
    doc.write_bytes(files[FACES_ARTIFACT])
    put_artifact(ctx, FACES_ARTIFACT, doc, "application/json")
    return persons


def handle_preprocess(job: Job, ctx: Context) -> dict:
    with tempfile.TemporaryDirectory(prefix="cutpick-pre-") as tmp:
        src = download_source(ctx, Path(tmp) / "source")
        info = probe(src)
        if info.duration > MAX_SOURCE_SECONDS:
            raise Rejected("source_too_long", f"원본 길이 {info.duration:.0f}초가 상한 {MAX_SOURCE_SECONDS}초를 넘는다")
        media_kind = _media_kind(src, info)
        persons = _find_persons(src, info, ctx, Path(tmp))
    return {"media_kind": media_kind, "persons": persons}
