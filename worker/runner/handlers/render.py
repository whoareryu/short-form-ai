"""render 처리기: EDL대로 컷을 잇고 9:16 1080×1920 화면(가로 원본은 흐린 배경 위에 통째로, 리프레이밍이면 얼굴을 따라 자른 화면)에 훅 제목·자막·안내 화면을 덧씌워 숏폼을 만든다.

훅 제목은 안내 화면 전까지 내내(리프레이밍이면 처음 3초만), 자막·스티커는 조각마다(안내 화면 전까지), 안내 화면은 마지막 2초. 숏폼 하나가 끝나면 그 PNG와 영상을 지운다.
얼굴 흐림이 켜져 있고 analysis/faces.json에 그 숏폼 구간의 흐릴 얼굴이 있으면 두 단계로 만든다
(ffmpeg로 앞 화면 raw RGB → Python이 프레임마다 흐림 → ffmpeg로 배경·덧씌우기·인코딩, docs/design/worker-face-blur.md 4장).
EDL reframe가 있으면 흐린 배경 대신 주인공을 따라 움직이는 9:16 크롭으로 화면을 채운다(docs/design/worker-reframe.md 4.2).
영상 여행일지(diary_compose)는 detect_each_frame으로 모든 출력 프레임에서 얼굴을 다시 찾아, 주인공 상자와 겹치지 않는
검출을 트랙 흐림에 더해 흐린다(표본 트랙이 놓친 얼굴까지, 2층).
"""

import json
import re
import shutil
import subprocess
import tempfile
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from faces.models import Detect
from faces.timeline import EXPAND, HOLD, Boxes, Timeline, blur_frame, blur_tracks
from faces.tracks import iou
from media.probe import probe
from render.compose import (base_size, build_command, build_decode_command, build_encode_command, crop_xs, rate,
                            to_base_pixels, write_reframe_cmds)
from render.luts import color_filter
from render.overlays import end_card_png, highlight_pngs, hook_title_png, sticker_png, subtitle_png
from runner.handlers.preprocess import FACES_ARTIFACT
from runner.io import download_source, get_artifact, put_artifact
from runner.jobs import Context, Job

END_CARD_SECONDS = 2.0
SHORT_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")  # 작업 폴더·산출물 이름에 쓰므로 경로 문자를 받지 않는다
BLUR_WORKERS = 4  # 얼굴 흐림을 동시에 하는 프레임 수(스레드 2·4·8개에 장당 10.1·5.0·4.0ms, 2026-12-14 측정)
REFRAME_HOOK_SECONDS = 3.0  # 리프레이밍은 얼굴이 크게 차 훅 띠가 눈을 가리므로 처음 몇 초만 보인다


def _ffmpeg_error(code: int, stderr: bytes) -> RuntimeError:
    tail = (stderr or b"").decode("utf-8", "replace")[-2000:].strip()
    return RuntimeError(f"ffmpeg 실패(종료 코드 {code}): {tail}")


KEEP_IOU = 0.3  # 프레임별 검출이 주인공 상자와 이 IoU 이상이면 주인공으로 보고 흐리지 않는다


def _expanded(det) -> tuple[int, int, int, int]:
    """검출 화소 상자를 흐림 상자처럼 사방 EXPAND만큼 키운 (x0, y0, x1, y1)."""
    return (int(det.x - det.w * EXPAND), int(det.y - det.h * EXPAND),
            int(np.ceil(det.x + det.w * (1 + EXPAND))), int(np.ceil(det.y + det.h * (1 + EXPAND))))


class FrameFaces:
    """출력 프레임마다 얼굴을 다시 찾아 주인공 상자와 겹치지 않는 검출을 흐릴 상자로 낸다. 한 번 찾은 상자는 HOLD초 동안
    뒤 프레임에도 흐린다(검출이 한두 장 놓쳐도 얼굴이 드러나지 않게). 프레임 순서대로 불러야 한다."""

    def __init__(self, detect: Detect, keep: Timeline | None, fps: float):
        self.detect, self.keep = detect, keep
        self.hold = max(1, round(HOLD * fps))
        self.recent: list[tuple[int, tuple[int, int, int, int]]] = []  # (마지막 프레임, 상자)

    def boxes(self, n: int, frame: np.ndarray, to_pixels) -> list[tuple[int, int, int, int]]:
        mine = [to_pixels(b) for b in self.keep.boxes(n)] if self.keep else []
        for det in self.detect(frame):
            box = (det.x, det.y, det.w, det.h)
            if any(iou(box, (x0, y0, x1 - x0, y1 - y0)) >= KEEP_IOU for x0, y0, x1, y1 in mine):
                continue
            self.recent.append((n + self.hold, _expanded(det)))
        self.recent = [(last, b) for last, b in self.recent if last >= n]
        return [b for _, b in self.recent]


def render_blurred(src: Path, info, edl: dict, overlays: list, timeline: Timeline, out: Path, work: Path,
                   cmds: Path | None = None, look: str | None = None, detect_each_frame: Detect | None = None,
                   keep: Timeline | None = None) -> None:
    """두 단계 렌더. 프레임은 하나씩 흘려보낸다(전체를 메모리에 두지 않는다). cmds는 리프레이밍 sendcmd 파일, look은 색감 필터.
    detect_each_frame을 주면 모든 프레임에서 얼굴을 다시 찾아 keep(주인공 트랙 시간선) 상자와 IoU KEEP_IOU 이상이 아닌
    얼굴을 트랙 흐림에 더해 흐린다."""
    w, h = base_size(info.width, info.height, bool(cmds))
    size = w * h * 3
    xs = crop_xs(edl, info) if cmds else None  # 출력 프레임별 크롭 x(FFmpeg와 1~2px 어긋나도 EXPAND가 덮는다)
    per_frame = FrameFaces(detect_each_frame, keep, eval_rate(rate(info.fps))) if detect_each_frame else None
    with (work / "decode.log").open("w+b") as dlog, (work / "encode.log").open("w+b") as elog:
        dec = subprocess.Popen(build_decode_command(src, info, edl, cmds), stdout=subprocess.PIPE, stderr=dlog)
        enc = subprocess.Popen(build_encode_command(src, info, edl, overlays, out, bool(cmds), look),
                               stdin=subprocess.PIPE, stderr=elog)
        def blurred(n: int, chunk: bytes, extra: list) -> bytes:
            boxes = timeline.boxes(n)
            if not boxes and not extra:
                return chunk
            frame = np.frombuffer(chunk, np.uint8).reshape(h, w, 3).copy()
            crop_x = xs[min(n, len(xs) - 1)] if xs else None
            blur_frame(frame, [to_base_pixels(b, info.width, info.height, crop_x) for b in boxes] + extra)
            return frame.tobytes()

        def found(n: int, chunk: bytes) -> list:
            """흐리기 전 프레임에서 찾는다(순서대로, 이 스레드에서)."""
            if per_frame is None:
                return []
            crop_x = xs[min(n, len(xs) - 1)] if xs else None
            frame = np.frombuffer(chunk, np.uint8).reshape(h, w, 3)
            return per_frame.boxes(n, frame, lambda b: to_base_pixels(b, info.width, info.height, crop_x))

        try:
            # 프레임 여러 장을 동시에 흐린다(Pillow·numpy가 계산 중 GIL을 놓는다). 인코더에는 받은 순서대로 쓴다
            with ThreadPoolExecutor(BLUR_WORKERS) as pool:
                pending: deque = deque()
                n = 0
                while len(chunk := dec.stdout.read(size)) == size:
                    pending.append(pool.submit(blurred, n, chunk, found(n, chunk)))
                    n += 1
                    if len(pending) >= 2 * BLUR_WORKERS:  # 메모리에는 몇 장만 둔다
                        enc.stdin.write(pending.popleft().result())
                while pending:
                    enc.stdin.write(pending.popleft().result())
        except BrokenPipeError:
            pass  # 인코더가 먼저 끝났다. 아래에서 종료 코드로 알린다
        finally:
            dec.stdout.close()
            if dec.poll() is None:
                dec.kill()
            try:
                enc.stdin.close()
            except BrokenPipeError:
                pass
            dcode, ecode = dec.wait(), enc.wait()
        for code, log in ((dcode, dlog), (ecode, elog)):
            if code != 0:
                log.seek(0)
                raise _ffmpeg_error(code, log.read())


def eval_rate(text: str) -> float:
    num, _, den = text.partition("/")
    return float(num) / float(den or 1)


def render_short(src: Path, info, edl: dict, work: Path, blur: list[Boxes] | None = None,
                 style: str | None = None, detect_each_frame: Detect | None = None,
                 keep: list[Boxes] | None = None) -> Path:
    """숏폼 한 편을 work 안에 만든다. blur는 흐릴 트랙들(원본 시각·화면 비율 상자).
    detect_each_frame을 주면 모든 출력 프레임에서 얼굴을 다시 찾아 keep(주인공 트랙들)과 겹치지 않는 얼굴도 흐린다(render_blurred).

    style이 highlight이고 자막에 word_times가 있으면 말하는 낱말을 칠한 장을 낱말마다 덧씌운다.
    그 밖(full_subtitle, style 없음, word_times 없음)은 조각마다 풀자막 한 장이다(docs/design/worker-style-assets.md 2장).
    """
    work.mkdir(parents=True)
    length = sum(c["end"] - c["start"] for c in edl["cuts"])
    # 안내 화면이 나오는 동안에는 훅 제목과 자막을 내린다
    card_start = max(0.0, length - END_CARD_SECONDS) if edl.get("end_card") else length
    overlays = []
    if edl.get("hook_title") and card_start > 0:
        hook_end = min(card_start, REFRAME_HOOK_SECONDS) if edl.get("reframe") else card_start
        overlays.append((hook_title_png(edl["hook_title"], work / "hook.png"), 0.0, hook_end))
    for i, sub in enumerate(edl.get("subtitles") or []):
        if not (sub["text"].strip() and sub["start"] < card_start):
            continue
        end = min(sub["end"], card_start)
        if style == "highlight" and sub.get("word_times"):
            overlays += highlight_pngs(sub["text"], sub.get("emphasis_words") or [], sub["word_times"],
                                       sub["start"], end, work / f"sub-{i}")
        else:
            png = subtitle_png(sub["text"], sub.get("emphasis_words") or [], work / f"sub-{i}.png")
            overlays.append((png, sub["start"], end))
    stickers: dict[tuple, Path] = {}  # 같은 그림·자리는 숏폼 안에서 한 번만 만든다
    for st in edl.get("stickers") or []:
        if st["start"] >= card_start:
            continue
        key = (st["tag"], st["x"], st["y"], st.get("scale", 1))
        if key not in stickers:
            stickers[key] = sticker_png(*key, work / f"sticker-{len(stickers)}.png")
        overlays.append((stickers[key], st["start"], min(st["end"], card_start)))
    if edl.get("end_card"):
        overlays.append((end_card_png(edl["end_card"], work / "end.png"), card_start, length))
    out = work / "out.mp4"
    cmds = write_reframe_cmds(edl, info, work / "reframe.cmd") if edl.get("reframe") else None
    look = color_filter(edl["filter"]) if edl.get("filter") else None
    fps = eval_rate(rate(info.fps))
    timeline = Timeline(blur or [], edl["cuts"], fps)
    if timeline or detect_each_frame is not None:
        render_blurred(src, info, edl, overlays, timeline, out, work, cmds, look, detect_each_frame,
                       Timeline(keep or [], edl["cuts"], fps) if keep else None)
        return out
    try:
        subprocess.run(build_command(src, info, edl, overlays, out, cmds, look), check=True, capture_output=True)
    except subprocess.CalledProcessError as e:  # 실패 사유에 ffmpeg가 남긴 까닭이 남도록
        raise _ffmpeg_error(e.returncode, e.stderr) from e
    return out


def load_blur_tracks(ctx: Context, payload: dict, work: Path) -> list[Boxes]:
    """흐림이 켜져 있으면 analysis/faces.json에서 주인공이 아닌 트랙을 읽는다. 파일이 없으면(설치 전) 빈 목록."""
    if not payload.get("blur_enabled"):
        return []
    try:
        path = get_artifact(ctx, FACES_ARTIFACT, work / "faces.json")
    except FileNotFoundError:
        return []
    return blur_tracks(json.loads(path.read_text(encoding="utf-8")), payload.get("protagonist_person_ids") or [],
                       payload.get("protagonist_track_ids") or [])  # 예전 payload는 키가 없다(계약 3장)


def short_work_dir(tmp: Path, short_id: object) -> Path:
    """payload의 short_id로 만든 작업 폴더. 경로 문자가 섞이거나 tmp 밖을 가리키면 작업 실패(ValueError)."""
    if not isinstance(short_id, str) or not SHORT_ID.fullmatch(short_id):
        raise ValueError(f"short_id 형식이 틀렸다: {str(short_id)[:80]!r}")
    work = (tmp / short_id).resolve()
    if not work.is_relative_to(tmp.resolve()):
        raise ValueError(f"short_id가 작업 폴더 밖을 가리킨다: {short_id!r}")
    return work


def handle_render(job: Job, ctx: Context) -> dict:
    outputs = []
    with tempfile.TemporaryDirectory(prefix="cutpick-render-") as tmp:
        works = [short_work_dir(Path(tmp), short["short_id"]) for short in job.payload["shorts"]]  # 받기 전에 확인
        src = download_source(ctx, Path(tmp) / "source")
        info = probe(src)
        blur = load_blur_tracks(ctx, job.payload, Path(tmp))
        for short, work in zip(job.payload["shorts"], works):
            short_id = short["short_id"]
            name = f"shorts/{short_id}.mp4"
            out = render_short(src, info, short["edl"], work, blur, short.get("style"))
            put_artifact(ctx, name, out, "video/mp4")
            shutil.rmtree(work)
            outputs.append({"short_id": short_id, "output_name": name})
    return {"outputs": outputs}
