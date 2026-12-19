"""compose 처리기: 사진 홍보 영상의 장면 구성표를 Claude로 쓴다(docs/design/promo-video.md 7장).

사진 프로젝트에는 원본 영상이 없다. 사진은 payload photos 이름마다 산출물에서 받는다.
구성표를 만든 뒤 글(post)을 따로 묻는다. 실패하면 글 없이 구성표만 낸다(docs/design/worker-llm.md 6장).

payload mode가 "travel"이면 여행일지(사진만)다(계약 3장·5장):
1. 사진 EXIF에서 촬영 시각·GPS를 읽는다. 이미 travel/meta.json이 있으면(다시 돌림) 시각·장소는 그것을 쓴다.
2. GPS는 도시 이름으로만 바꾼다(show_place가 거짓이면 버림). 도시 표가 없으면 올리기 전에 Retryable로 멈춘다. 좌표는 이 처리기 밖(결과, 산출물, 로그, LLM 입력)으로
   내보내지 않고, 내보내기 전 media.privacy가 기계로 본다(걸리면 재시도 없는 실패).
3. 촬영 시각순으로 정렬한다(시각 없는 사진은 올린 순서대로 뒤로).
4. blur가 참이면 주인공을 뺀 얼굴·번호판을 흐린다. 모델이 없으면 건너뛰지 않고 실패한다(fail closed).
5. 올리는 순서: travel/meta.json → clean/{n}.jpg(n은 정렬 뒤 1..N, EXIF 없음) → 원본을 EXIF 지운 사본으로 덮어쓰기.
6. 흐린 clean 사진으로 구성표(음성 없음), 7. 글(write_travel_post, 실패하면 글 없이). 결과 {storyboard, post?}.
"""

import json
import logging
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from faces.models import load_models
from faces.plates import load_plate_detector
from llm import LlmError, LlmOutputError
from llm.caption import write_promo_post, write_travel_post
from llm.claude_cli import Runner
from llm.compose import TRAVEL_MAX_PHOTOS, TRAVEL_MIN_PHOTOS, compose_storyboard
from media.exif import FORMATS, load_clean, read_photo_meta, save_jpeg, strip_copy
from media.geo import load_places
from media.privacy import assert_no_coords, guard_runner
from media.sanitize import blur_photos
from runner.io import get_artifact, put_artifact
from runner.jobs import Context, Job, Retryable
from tts.voice import load_voice

log = logging.getLogger(__name__)

META = "travel/meta.json"
CLEAN_MAX_SIDE = 2048  # clean 사진의 긴 변(렌더는 1080×1920)


def handle_compose(job: Job, ctx: Context, *, run: Runner = subprocess.run,
                   voice_loader=load_voice, face_loader=load_models, plate_loader=load_plate_detector,
                   places_loader=load_places) -> dict[str, Any]:
    payload = job.payload
    mode = payload.get("mode", "promo")
    if mode == "travel":
        return _travel(job, ctx, run, face_loader, plate_loader, places_loader)
    if mode != "promo":
        raise ValueError(f"알 수 없는 compose mode: {mode}")
    voice = voice_loader()
    if voice is None:
        log.warning("음성 모델이 없어 장면 길이를 맞추지 않는다")
    with tempfile.TemporaryDirectory(prefix="cutpick-compose-") as tmp:
        photos = [get_artifact(ctx, name, Path(tmp) / f"{n}{Path(name).suffix}")
                  for n, name in enumerate(payload["photos"], 1)]
        storyboard = _storyboard(payload["prompt"], photos, run=run,
                                 voice_seconds=voice.seconds if voice else None)
    post = write_promo_post(payload["prompt"], storyboard, run=run)
    return {"storyboard": storyboard} if post is None else {"storyboard": storyboard, "post": post}


def _storyboard(prompt: str, photos: list[Path], **kwargs) -> dict[str, Any]:
    try:
        return compose_storyboard(prompt, photos, **kwargs)
    except LlmOutputError:
        raise  # 이미 한 번 다시 물었다. 같은 입력이면 같은 결과라 재시도하지 않는다
    except LlmError as e:
        raise Retryable(f"LLM 실행 실패: {e}") from e


def _read_meta(ctx: Context, dest: Path, count: int) -> list[dict[str, Any]] | None:
    """다시 돌릴 때 앞에서 올린 travel/meta.json의 사진별 {index, taken_at, place}. 없으면 None."""
    try:
        get_artifact(ctx, META, dest)
    except FileNotFoundError:
        return None
    photos = json.loads(dest.read_text(encoding="utf-8"))["photos"]
    if sorted(p["index"] for p in photos) != list(range(1, count + 1)):
        raise ValueError("travel/meta.json의 사진 번호가 payload photos와 맞지 않는다")
    return [{"index": p["index"], "taken_at": p["taken_at"], "place": p["place"]}
            for p in sorted(photos, key=lambda p: p["index"])]


def _travel(job: Job, ctx: Context, run: Runner, face_loader, plate_loader, places_loader) -> dict[str, Any]:
    payload = job.payload
    names = payload["photos"]
    options = payload.get("travel") or {}
    show_place, blur = options.get("show_place", False) is True, options.get("blur", True) is not False
    if not TRAVEL_MIN_PHOTOS <= len(names) <= TRAVEL_MAX_PHOTOS:
        raise ValueError(f"여행일지 사진은 {TRAVEL_MIN_PHOTOS}~{TRAVEL_MAX_PHOTOS}장이어야 한다(받은 {len(names)}장)")
    if any(Path(n).suffix.lower() not in FORMATS for n in names):
        raise ValueError("여행일지 사진은 jpg·png·webp만 받는다")
    blurrer = None
    if blur:
        models, plates = face_loader(), plate_loader()
        if models is None or plates is None:  # 흐림을 건너뛰고 얼굴이 드러난 사진을 내지 않는다
            raise RuntimeError("흐림이 켜져 있는데 얼굴·번호판 모델이 없어 작업을 멈춘다(scripts/fetch_models.sh)")
        blurrer = (*models, plates)
    with tempfile.TemporaryDirectory(prefix="cutpick-travel-") as tmp:
        work = Path(tmp)
        originals = [get_artifact(ctx, name, work / "orig" / f"{n}{Path(name).suffix.lower()}")
                     for n, name in enumerate(names, 1)]
        # 좌표는 이 함수 안에서만 쓴다: 도시 이름으로 바꾸고, 내보내는 값에 섞이지 않았는지 보는 데만 쓴다
        read = [read_photo_meta(p) for p in originals]
        coords = [gps for _, gps in read if gps is not None]
        meta = _read_meta(ctx, work / "meta.json", len(names))
        if meta is None:
            places = places_loader() if show_place and coords else None
            if show_place and coords and places is None:
                # 원본을 덮어쓰면 GPS가 사라져 다음에 도시 이름을 붙일 수 없다. 올리기 전에 멈추고 다시 시도한다
                raise Retryable("도시 표가 없어 사진 위치를 쓸 수 없다(worker/scripts/fetch_geonames.sh)")
            meta = [{"index": n, "taken_at": taken,
                     "place": places.nearest(*gps) if places is not None and gps is not None else None}
                    for n, (taken, gps) in enumerate(read, 1)]
        if not show_place:
            for m in meta:
                m["place"] = None
        assert_no_coords(meta, coords)
        order = sorted(meta, key=lambda m: (m["taken_at"] is None, m["taken_at"] or "", m["index"]))
        images = [load_clean(originals[m["index"] - 1], CLEAN_MAX_SIDE) for m in order]
        if blurrer is not None:
            blur_photos(images, *blurrer)
        clean = [save_jpeg(img, work / f"clean-{n}.jpg") for n, img in enumerate(images, 1)]
        stripped = [(name, work / f"stripped-{n}{Path(name).suffix.lower()}") for n, name in enumerate(names, 1)]
        types = [strip_copy(src, dest) for src, (_, dest) in zip(originals, stripped)]

        meta_file = work / "meta-out.json"
        meta_file.write_text(json.dumps({"version": 1, "photos": meta}, ensure_ascii=False), encoding="utf-8")
        put_artifact(ctx, META, meta_file, "application/json")
        for n, path in enumerate(clean, 1):
            put_artifact(ctx, f"clean/{n}.jpg", path, "image/jpeg")
        for (name, path), content_type in zip(stripped, types):
            put_artifact(ctx, name, path, content_type)

        info = [{"photo": n, "date": m["taken_at"][:10] if m["taken_at"] else None, "place": m["place"]}
                for n, m in enumerate(order, 1)]
        assert_no_coords({"memo": payload["prompt"], "photos": info}, coords)
        guarded = guard_runner(run, coords)
        storyboard = _storyboard(payload["prompt"], clean, run=guarded, travel=info)
    post = write_travel_post(payload["prompt"], storyboard, info, run=guarded)
    result = {"storyboard": storyboard} if post is None else {"storyboard": storyboard, "post": post}
    assert_no_coords(result, coords)
    return result
