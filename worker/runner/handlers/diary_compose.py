"""diary_compose 처리기: 영상 클립(과 사진)으로 여행일지·브이로그 구성표와 clean 장면을 만든다(계약 3장·5장).

payload `{style: "travel" | "vlog", prompt, items: [{name, kind: "clip" | "photo"}], show_place, blur}`.
1. 사전 검사: blur가 참인데 얼굴·번호판 모델이 없으면 실패(fail closed). 받아 probe해 클립이 180초를 넘거나 클립 합이
   600초를 넘으면 Rejected("clips_too_long").
2. 메타: diary/meta.json이 있으면(다시 돌림) 그것을 쓰고, 없으면 클립 태그(media.video_meta)·사진 EXIF에서 촬영 시각과
   위치를 읽는다. 위치는 도시 이름으로만 바꾼다(show_place가 거짓이면 버림, 참인데 도시 표가 없으면 올리기 전에
   Retryable). 좌표는 이 처리기의 지역 변수와 assert_no_coords 목록에만 둔다.
3. 원본은 바로 메타를 지운 사본으로 바꿔 두고(클립은 영상·소리 스트림 하나씩만) 이후 모든 처리는 그 사본으로 한다.
4. 촬영 시각순 정렬(시각 없는 입력은 올린 순서대로 뒤로), 후보 장면(클립마다 최대 3개, 6초 미만은 통째, 전체 40개 이하,
   사진은 1개), 무음 구간으로 말소리 구간을 잡는다(받아쓰기 안 함).
5. 흐림 1층: 후보 창(±1.5초)을 초당 5장 얼굴·번호판 트랙으로 보고, 클립 트랙과 사진 얼굴을 함께 묶어 주인공(입력 2개
   이상에 나온 묶음 중 입력 수·나온 초가 가장 큰 1명, 없으면 없음)을 정한다. 2층: clean 장면 렌더가 모든 프레임에서
   얼굴을 다시 찾아 주인공 상자와 겹치지 않는 얼굴을 흐린다(runner.handlers.render.render_blurred).
6. 흐린 대표 프레임(긴 변 512)과 후보 정보·메모로 Claude가 장면을 고르고(llm.diary), 작업자가 길이를 15~60초로 맞춘다.
7. clean/scenes/{k}.mp4(1080×1920 30fps, AAC 48kHz, 메타 없음)를 만든다.
8. 올리는 순서: diary/meta.json → clean/scenes/* → 원본 inputs/*를 메타 지운 사본으로 덮어쓰기.
9. 글(write_diary_post, 실패하면 글 없이). 결과 {storyboard, post?}.
"""

import json
import logging
import subprocess
import tempfile
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

from faces.models import load_models
from faces.persons import group
from faces.plates import PlateTracks, load_plate_detector
from faces.timeline import Boxes, blur_frame, box_at, smooth
from faces.tracks import SAMPLE_FPS, is_clear, iou, scan
from faces.video import sample_frames
from llm import LlmError, LlmOutputError
from llm.caption import write_diary_post
from llm.claude_cli import Runner
from llm.diary import MIN_SCENE_SECONDS, PHOTO_SECONDS, SPEECH_SHARE, Candidate, assemble, compose_diary
from media.exif import FORMATS, load_clean, read_photo_meta, save_jpeg, strip_copy
from media.geo import load_places
from media.privacy import assert_no_coords, guard_runner
from media.probe import SOURCE_INPUT, MediaInfo, probe, silences
from media.sanitize import _pixel_box, blur_photos, pick_protagonist
from media.video_meta import read_clip_meta
from plan.silent import candidates as scene_cuts
from plan.silent import read_samples
from render.compose import TO_SDR, hdr_to_sdr_supported
from render.diary import clean_scene_command, photo_scene_command, strip_clip_command
from render.promo import scene_frame
from runner.handlers.render import KEEP_IOU, _ffmpeg_error, render_short
from runner.io import get_artifact, put_artifact
from runner.jobs import Context, Job, Rejected, Retryable

log = logging.getLogger(__name__)

META = "diary/meta.json"
STYLES = ("travel", "vlog")
MIN_ITEMS, MAX_ITEMS = 3, 20
CLIP_TYPES = {".mp4": "video/mp4", ".mov": "video/quicktime"}
MAX_CLIP_SECONDS = 180  # 클립 하나(사용자 결정 3분)
MAX_CLIPS_SECONDS = 600  # 클립 합(사용자 결정 10분)
MAX_SIDE = 4096  # 클립 화면 긴 변 상한(업로드 상한과 같다)
WINDOW = 1.5  # 흐림 1층이 후보 앞뒤로 더 보는 초. 장면은 이 창 안에서만 늘인다
SHORT_CLIP = 6.0  # 이보다 짧은 클립은 통째로 후보 하나
PER_CLIP = 3
MAX_CANDIDATES = 40
CLEAN_MAX_SIDE = 2048  # 사진 clean 이미지의 긴 변(렌더는 1080×1920)
FRAME_SIDE = 512  # Claude에 보내는 대표 프레임의 긴 변


def clean_scene_name(k: int) -> str:
    return f"clean/scenes/{k}.mp4"


def part_of_day(taken: str | None) -> str | None:
    if not taken:
        return None
    hour = int(taken[11:13])
    return "아침" if 5 <= hour < 11 else "낮" if 11 <= hour < 17 else "저녁" if 17 <= hour < 21 else "밤"


def _check_items(payload: dict) -> tuple[str, list[dict], bool, bool]:
    style = payload.get("style")
    if style not in STYLES:
        raise ValueError(f"알 수 없는 style: {style}")
    items = payload["items"]
    if not MIN_ITEMS <= len(items) <= MAX_ITEMS:
        raise ValueError(f"입력은 {MIN_ITEMS}~{MAX_ITEMS}개여야 한다(받은 {len(items)}개)")
    allowed = {"clip": CLIP_TYPES, "photo": FORMATS}
    if any(Path(i["name"]).suffix.lower() not in allowed.get(i["kind"], ()) for i in items):
        raise ValueError("입력은 클립(mp4·mov)이나 사진(jpg·png·webp)이어야 한다")
    if not any(i["kind"] == "clip" for i in items):
        raise ValueError("클립이 하나 이상 있어야 한다")
    return style, items, payload.get("show_place", False) is True, payload.get("blur", True) is not False


def _read_meta(ctx: Context, dest: Path, items: list[dict]) -> list[dict] | None:
    """다시 돌릴 때 앞에서 올린 diary/meta.json의 입력별 정보. 없으면 None."""
    try:
        get_artifact(ctx, META, dest)
    except FileNotFoundError:
        return None
    rows = sorted(json.loads(dest.read_text(encoding="utf-8"))["items"], key=lambda r: r["index"])
    if [r["index"] for r in rows] != list(range(1, len(items) + 1)) or \
            [r["kind"] for r in rows] != [i["kind"] for i in items]:
        raise ValueError("diary/meta.json의 입력이 payload items와 맞지 않는다")
    return [{k: r[k] for k in ("index", "kind", "taken_at", "place", "duration") if k in r} for r in rows]


def _speech(path: Path, info: MediaInfo) -> tuple[list[tuple[float, float]], list[float]]:
    """(말소리 구간들, 무음 경계 시각들). 소리 트랙이 없으면 둘 다 비었다. 받아쓰기 없이 무음 구간의 나머지를 말소리로 본다."""
    if not info.has_audio:
        return [], []
    quiet = silences(path)
    spans, at = [], 0.0
    for a, b in quiet:
        if a > at:
            spans.append((at, a))
        at = max(at, b)
    if at < info.duration:
        spans.append((at, info.duration))
    edges = sorted({t for a, b in quiet for t in (a, b) if 0 < t < info.duration})
    return spans, edges


def _clip_cuts(path: Path, duration: float) -> list[tuple[float, float]]:
    """클립의 후보 컷(최대 PER_CLIP개, 시간에 고르게). SHORT_CLIP초 미만은 통째로 하나, 1.5초 미만이면 없음."""
    if duration < SHORT_CLIP:
        return [(0.0, duration)] if duration >= MIN_SCENE_SECONDS else []
    cuts = scene_cuts(*read_samples(path), short_video=0)
    if not cuts:  # 멈춘 화면 등으로 후보가 없으면 가운데 3초
        mid = duration / 2
        cuts = [(max(0.0, mid - 1.5), min(duration, mid + 1.5))]
    if len(cuts) > PER_CLIP:
        cuts = [cuts[i] for i in np.unique(np.linspace(0, len(cuts) - 1, PER_CLIP).round().astype(int))]
    return cuts


def _thin(per_item: list[list[Candidate]]) -> list[Candidate]:
    """입력마다 첫 후보부터 돌아가며 MAX_CANDIDATES개까지 남기고 시간순으로 둔다."""
    kept: list[Candidate] = []
    for rank in range(max((len(c) for c in per_item), default=0)):
        for cands in per_item:
            if rank < len(cands) and len(kept) < MAX_CANDIDATES:
                kept.append(cands[rank])
    return sorted(kept, key=lambda c: (c.item, c.start))


def _windows(cands: list[Candidate]) -> list[tuple[float, float]]:
    """후보 창(lo, hi)을 겹치면 합친다."""
    out: list[list[float]] = []
    for a, b in sorted((c.lo, c.hi) for c in cands):
        if out and a <= out[-1][1]:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return [(a, b) for a, b in out]


class ClipFaces:
    """클립 하나의 흐림 1층 결과(시각은 클립 기준 초, 상자는 화면 비율)."""

    def __init__(self):
        self.tracks: list = []  # faces.tracks.Track
        self.plates: list[Boxes] = []
        self.keep: list[Boxes] = []  # 주인공 트랙(흐리지 않는다)
        self.blur: list[Boxes] = []  # 흐릴 얼굴·번호판 트랙


def _scan_clip(path: Path, info: MediaInfo, cands: list[Candidate], detect, embed, detect_plates) -> ClipFaces:
    faces = ClipFaces()
    for start, end in _windows(cands):
        plates = PlateTracks(detect_plates)
        tracks = scan(plates.watch(sample_frames(path, info, SAMPLE_FPS, start, end - start)), detect, embed)
        for t in tracks:
            t.boxes = [(b[0] + start, *b[1:]) for b in t.boxes]
        faces.tracks += tracks
        faces.plates += [[[b[0] + start, *b[1:]] for b in tr["boxes"]] for tr in plates.tracks]
    return faces


def _choose_protagonist(clip_faces: dict[int, ClipFaces], photos: dict[int, np.ndarray], detect, embed,
                        detect_plates) -> None:
    """클립 트랙과 사진 얼굴을 함께 묶어 주인공을 정하고, 클립마다 keep·blur 트랙을 채우고 사진을 흐린다.
    또렷한 얼굴이 없어 묶지 못한 트랙·얼굴은 늘 흐린다."""
    refs, vecs, seen = [], [], []  # refs: ("clip", item, 트랙 번호) 또는 ("photo", item, 상자)
    for k in sorted(set(clip_faces) | set(photos)):
        if k in clip_faces:
            for i, track in enumerate(clip_faces[k].tracks):
                if (v := track.embedding()) is not None:
                    refs.append(("clip", k, i))
                    vecs.append(v)
                    seen.append(len(track.boxes) / SAMPLE_FPS)
        if k in photos:
            img = photos[k]
            h, w = img.shape[:2]
            for det in detect(img):
                if is_clear(det, w, h):
                    refs.append(("photo", k, (det.x, det.y, det.w, det.h)))
                    vecs.append(np.asarray(embed(img, det), np.float32))
                    seen.append(1 / SAMPLE_FPS)  # 사진 한 장은 표본 한 장만큼 나온 것으로 센다
    groups = sorted(group(vecs), key=min) if vecs else []
    best = pick_protagonist([({refs[m][1] for m in g}, sum(seen[m] for m in g)) for g in groups])
    mine = {refs[m] for m in groups[best]} if best is not None else set()
    for k, faces in clip_faces.items():
        for i, track in enumerate(faces.tracks):
            if track.boxes:
                (faces.keep if ("clip", k, i) in mine else faces.blur).append(
                    smooth(sorted(list(b) for b in track.boxes)))
        faces.blur += [smooth(sorted(b)) for b in faces.plates if b]
    keep_boxes = {(k, box) for kind, k, box in mine if kind == "photo"}
    items = sorted(photos)
    if items:
        blur_photos([photos[k] for k in items], detect, embed, detect_plates,
                    keep=lambda i, det: (items[i], (det.x, det.y, det.w, det.h)) in keep_boxes)
    log.info("영상 일지 흐림: 묶음 %d개, 주인공 %s", len(groups), "있음" if best is not None else "없음")


def _still_frame(path: Path, info: MediaInfo, t: float, dest: Path) -> np.ndarray:
    sdr = TO_SDR + "," if info.hdr and hdr_to_sdr_supported() else ""
    try:
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{t:.3f}", *SOURCE_INPUT, "-i", str(path),
                        "-frames:v", "1", "-vf", f"{sdr}format=rgb24", str(dest)], check=True, capture_output=True)
    except subprocess.CalledProcessError as e:
        raise _ffmpeg_error(e.returncode, e.stderr) from e
    with Image.open(dest) as img:
        return np.asarray(img.convert("RGB")).copy()


def _blur_still(img: np.ndarray, t: float, faces: ClipFaces, detect, detect_plates) -> None:
    """클립 대표 프레임 흐림: 1층 트랙 상자 + 이 프레임에서 다시 찾은 얼굴 중 주인공 상자와 겹치지 않는 것 + 번호판."""
    h, w = img.shape[:2]
    mine = [b for tr in faces.keep if (b := box_at(tr, t)) is not None]
    boxes = []
    for tr in faces.blur:
        if (b := box_at(tr, t)) is not None:
            x, y, bw, bh = b
            boxes.append((int(x * w), int(y * h), int(np.ceil((x + bw) * w)), int(np.ceil((y + bh) * h))))
    for det in detect(img):
        if not any(iou((det.x / w, det.y / h, det.w / w, det.h / h), m) >= KEEP_IOU for m in mine):
            boxes.append(_pixel_box(det.x, det.y, det.w, det.h))
    boxes += [_pixel_box(x * w, y * h, bw * w, bh * h) for x, y, bw, bh, _ in detect_plates(img)]
    blur_frame(img, boxes)


def _small_jpeg(img: np.ndarray, dest: Path) -> Path:
    """긴 변 FRAME_SIDE 이하의 새 JPEG(메타 없음)."""
    pic = Image.fromarray(img)
    pic.thumbnail((FRAME_SIDE, FRAME_SIDE), Image.Resampling.LANCZOS)
    return save_jpeg(np.asarray(pic), dest, quality=85)


def _run(cmd: list[str]) -> None:
    try:
        subprocess.run(cmd, check=True, capture_output=True)
    except subprocess.CalledProcessError as e:  # 실패 사유에 ffmpeg가 남긴 까닭이 남도록
        raise _ffmpeg_error(e.returncode, e.stderr) from e


def handle_diary_compose(job: Job, ctx: Context, *, run: Runner = subprocess.run, face_loader=load_models,
                         plate_loader=load_plate_detector, places_loader=load_places) -> dict[str, Any]:
    style, items, show_place, blur = _check_items(job.payload)
    memo = job.payload.get("prompt") or ""
    detect = embed = detect_plates = None
    if blur:
        models, detect_plates = face_loader(), plate_loader()
        if models is None or detect_plates is None:  # 흐림을 건너뛰고 얼굴이 드러난 영상을 내지 않는다
            raise RuntimeError("흐림이 켜져 있는데 얼굴·번호판 모델이 없어 작업을 멈춘다(scripts/fetch_models.sh)")
        detect, embed = models
    with tempfile.TemporaryDirectory(prefix="cutpick-diary-") as tmp:
        work = Path(tmp)
        originals = [get_artifact(ctx, it["name"], work / "orig" / f"{n}{Path(it['name']).suffix.lower()}")
                     for n, it in enumerate(items, 1)]
        infos = {n: probe(p) for n, (it, p) in enumerate(zip(items, originals), 1) if it["kind"] == "clip"}
        lengths = [i.duration for i in infos.values()]
        if max(lengths) > MAX_CLIP_SECONDS or sum(lengths) > MAX_CLIPS_SECONDS:
            raise Rejected("clips_too_long", f"클립이 {MAX_CLIP_SECONDS}초나 합계 {MAX_CLIPS_SECONDS}초를 넘는다")
        if any(max(i.width, i.height) > MAX_SIDE for i in infos.values()):
            raise ValueError(f"클립 화면의 긴 변이 {MAX_SIDE}px를 넘는다")

        # 좌표는 이 함수 안에서만 쓴다: 도시 이름·시간대로 바꾸고, 내보내는 값에 섞이지 않았는지 보는 데만 쓴다
        read = [read_clip_meta(p) if it["kind"] == "clip" else read_photo_meta(p) for it, p in zip(items, originals)]
        coords = [gps for _, gps in read if gps is not None]
        meta = _read_meta(ctx, work / "meta-in.json", items)
        if meta is None:
            places = places_loader() if coords else None
            if show_place and coords and places is None:
                # 원본을 덮어쓰면 위치가 사라져 다음에 도시 이름을 붙일 수 없다. 올리기 전에 멈추고 다시 시도한다
                raise Retryable("도시 표가 없어 위치를 쓸 수 없다(worker/scripts/fetch_geonames.sh)")
            if places is not None:  # UTC 시각만 있는 클립은 위치 도시의 시간대로 다시 읽는다
                read = [read_clip_meta(p, places) if it["kind"] == "clip" else r
                        for it, p, r in zip(items, originals, read)]
            meta = []
            for n, (it, (taken, gps)) in enumerate(zip(items, read), 1):
                row = {"index": n, "kind": it["kind"], "taken_at": taken,
                       "place": places.nearest(*gps) if places is not None and gps is not None else None}
                if it["kind"] == "clip":
                    row["duration"] = round(infos[n].duration, 3)
                meta.append(row)
        if not show_place:
            for m in meta:
                m["place"] = None
        assert_no_coords(meta, coords)

        # 이후 처리는 모두 메타를 지운 사본으로 한다(처리 중 만드는 파일에 위치 태그가 옮겨 가지 않게)
        (work / "strip").mkdir()
        stripped, types = [], []
        for n, (it, src) in enumerate(zip(items, originals), 1):
            dest = work / "strip" / f"{n}{src.suffix}"
            if it["kind"] == "clip":
                _run(strip_clip_command(src, dest))
                types.append(CLIP_TYPES[src.suffix])
            else:
                types.append(strip_copy(src, dest))
            stripped.append(dest)

        order = sorted(meta, key=lambda m: (m["taken_at"] is None, m["taken_at"] or "", m["index"]))
        paths = [stripped[m["index"] - 1] for m in order]  # 정렬 뒤 item(1부터) 순서
        kinds = [m["kind"] for m in order]
        clip_info = {k: probe(paths[k - 1]) for k in range(1, len(order) + 1) if kinds[k - 1] == "clip"}
        photos = {k: load_clean(paths[k - 1], CLEAN_MAX_SIDE) for k in range(1, len(order) + 1)
                  if kinds[k - 1] == "photo"}

        per_item = []
        for k in range(1, len(order) + 1):
            if kinds[k - 1] == "photo":
                per_item.append([Candidate(k, "photo", 0.0, PHOTO_SECONDS)])
                continue
            info = clip_info[k]
            speech, edges = _speech(paths[k - 1], info)
            per_item.append([Candidate(k, "clip", a, b, max(0.0, a - WINDOW), min(info.duration, b + WINDOW),
                                       speech, edges) for a, b in _clip_cuts(paths[k - 1], info.duration)])
        cands = _thin(per_item)
        if len(cands) < 3:
            raise ValueError("쓸 수 있는 장면이 3개보다 적다(클립이 너무 짧다)")

        clip_faces = {k: ClipFaces() for k in clip_info}
        if blur:
            for k, info in clip_info.items():
                clip_faces[k] = _scan_clip(paths[k - 1], info, [c for c in cands if c.item == k], detect, embed,
                                           detect_plates)
            _choose_protagonist(clip_faces, photos, detect, embed, detect_plates)

        frames = []
        for n, c in enumerate(cands, 1):
            if c.kind == "photo":
                frames.append(_small_jpeg(photos[c.item], work / f"frame-{n}.jpg"))
                continue
            t = (c.start + c.end) / 2
            img = _still_frame(paths[c.item - 1], clip_info[c.item], t, work / f"still-{n}.png")
            if blur:
                _blur_still(img, t, clip_faces[c.item], detect, detect_plates)
            frames.append(_small_jpeg(img, work / f"frame-{n}.jpg"))

        def about(item: int) -> dict[str, Any]:
            taken = order[item - 1]["taken_at"]
            return {"date": taken[:10] if taken else None, "part_of_day": part_of_day(taken),
                    "place": order[item - 1]["place"]}

        info = [{"candidate": n, "item": c.item, **about(c.item), "seconds": round(c.end - c.start, 1),
                 "speech": c.speech_share(c.start, c.end) >= SPEECH_SHARE} for n, c in enumerate(cands, 1)]
        assert_no_coords({"memo": memo, "candidates": info}, coords)
        guarded = guard_runner(run, coords)
        try:
            answer = compose_diary(style, memo, frames, info, run=guarded)
        except LlmOutputError:
            raise  # 이미 한 번 다시 물었다. 같은 입력이면 같은 결과라 재시도하지 않는다
        except LlmError as e:
            raise Retryable(f"LLM 실행 실패: {e}") from e
        storyboard = assemble(answer, cands, len(items))

        scenes = []
        for k, scene in enumerate(storyboard["scenes"], 1):
            item, length = scene["item"], scene["end"] - scene["start"]
            out = work / f"clean-{k}.mp4"
            if kinds[item - 1] == "clip":
                info_k, faces = clip_info[item], clip_faces[item]
                edl = {"cuts": [{"start": scene["start"], "end": scene["end"]}], "subtitles": [], "stickers": [],
                       "filter": None, "blur_track_ids": [], "reframe": [], "hook_title": None, "end_card": None}
                raw = render_short(paths[item - 1], info_k, edl, work / f"scene-{k}", faces.blur,
                                   detect_each_frame=detect if blur else None, keep=faces.keep)
                _run(clean_scene_command(raw, length, info_k.has_audio, out))
            else:
                still = save_jpeg(photos[item], work / f"photo-{k}.jpg")
                _run(photo_scene_command(scene_frame(still, work / f"photo-{k}.png"), scene["motion"], length, out))
            scenes.append(out)

        meta_file = work / "meta-out.json"
        meta_file.write_text(json.dumps({"version": 1, "items": meta}, ensure_ascii=False), encoding="utf-8")
        put_artifact(ctx, META, meta_file, "application/json")
        for k, path in enumerate(scenes, 1):
            put_artifact(ctx, clean_scene_name(k), path, "video/mp4")
        for it, path, content_type in zip(items, stripped, types):
            put_artifact(ctx, it["name"], path, content_type)
        scene_info = [about(s["item"]) for s in storyboard["scenes"]]
    post = write_diary_post(style, memo, storyboard, scene_info, run=guarded)
    result = {"storyboard": storyboard} if post is None else {"storyboard": storyboard, "post": post}
    assert_no_coords(result, coords)
    return result
