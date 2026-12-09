"""render 처리기: EDL대로 컷을 잇고 9:16 1080×1920 화면(가로 원본은 흐린 배경 위에 통째로)에 훅 제목·자막·안내 화면을 덧씌워 숏폼을 만든다.

훅 제목은 안내 화면 전까지 내내, 자막은 조각마다(안내 화면 전까지), 안내 화면은 마지막 2초. 숏폼 하나가 끝나면 그 PNG와 영상을 지운다.
"""

import shutil
import subprocess
import tempfile
from pathlib import Path

from media.probe import probe
from render.compose import build_command
from render.overlays import end_card_png, hook_title_png, subtitle_png
from runner.io import download_source, put_artifact
from runner.jobs import Context, Job

END_CARD_SECONDS = 2.0


def render_short(src: Path, info, edl: dict, work: Path) -> Path:
    """숏폼 한 편을 work 안에 만든다."""
    work.mkdir(parents=True)
    length = sum(c["end"] - c["start"] for c in edl["cuts"])
    # 안내 화면이 나오는 동안에는 훅 제목과 자막을 내린다
    card_start = max(0.0, length - END_CARD_SECONDS) if edl.get("end_card") else length
    overlays = []
    if edl.get("hook_title") and card_start > 0:
        overlays.append((hook_title_png(edl["hook_title"], work / "hook.png"), 0.0, card_start))
    for i, sub in enumerate(edl.get("subtitles") or []):
        if sub["text"].strip() and sub["start"] < card_start:
            png = subtitle_png(sub["text"], sub.get("emphasis_words") or [], work / f"sub-{i}.png")
            overlays.append((png, sub["start"], min(sub["end"], card_start)))
    if edl.get("end_card"):
        overlays.append((end_card_png(edl["end_card"], work / "end.png"), card_start, length))
    out = work / "out.mp4"
    try:
        subprocess.run(build_command(src, info, edl, overlays, out), check=True, capture_output=True)
    except subprocess.CalledProcessError as e:  # 실패 사유에 ffmpeg가 남긴 까닭이 남도록
        tail = (e.stderr or b"").decode("utf-8", "replace")[-2000:].strip()
        raise RuntimeError(f"ffmpeg 실패(종료 코드 {e.returncode}): {tail}") from e
    return out


def handle_render(job: Job, ctx: Context) -> dict:
    outputs = []
    with tempfile.TemporaryDirectory(prefix="cutpick-render-") as tmp:
        src = download_source(ctx, Path(tmp) / "source")
        info = probe(src)
        for short in job.payload["shorts"]:
            short_id = short["short_id"]
            work = Path(tmp) / short_id
            name = f"shorts/{short_id}.mp4"
            put_artifact(ctx, name, render_short(src, info, short["edl"], work), "video/mp4")
            shutil.rmtree(work)
            outputs.append({"short_id": short_id, "output_name": name})
    return {"outputs": outputs}
