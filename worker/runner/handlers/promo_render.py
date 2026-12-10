"""promo_render 처리기: 장면 구성표와 사진으로 홍보 영상 한 편을 만든다(docs/design/promo-video.md 7장).

사진 프로젝트에는 원본 영상이 없다(claim의 원본 URL은 쓰지 않는다). 사진은 payload photos 이름마다 산출물에서 받는다.
배경음악 파일이 없으면 실패시키지 않고 무음 트랙으로 만든다.
"""

import logging
import subprocess
import tempfile
from pathlib import Path

from render.music import track_for
from render.promo import build_promo_command, promo_overlays, scene_frame
from runner.handlers.render import _ffmpeg_error
from runner.io import get_artifact, put_artifact
from runner.jobs import Context, Job

SHORT_ID = "promo-1"
OUTPUT = f"shorts/{SHORT_ID}.mp4"

log = logging.getLogger(__name__)


def handle_promo_render(job: Job, ctx: Context) -> dict:
    storyboard = job.payload["storyboard"]
    with tempfile.TemporaryDirectory(prefix="cutpick-promo-") as tmp:
        work = Path(tmp)
        frames = [scene_frame(get_artifact(ctx, name, work / f"photo-{n}{Path(name).suffix}"), work / f"frame-{n}.png")
                  for n, name in enumerate(job.payload["photos"], 1)]
        overlays = promo_overlays(storyboard, work)
        music = track_for(storyboard["music"])
        if music is None:
            log.warning("배경음악(%s) 파일이 없어 무음으로 만든다", storyboard["music"])
        out = work / "promo.mp4"
        try:
            subprocess.run(build_promo_command(storyboard, frames, overlays, music, out), check=True,
                           capture_output=True)
        except subprocess.CalledProcessError as e:  # 실패 사유에 ffmpeg가 남긴 까닭이 남도록
            raise _ffmpeg_error(e.returncode, e.stderr) from e
        put_artifact(ctx, OUTPUT, out, "video/mp4")
    return {"outputs": [{"short_id": SHORT_ID, "output_name": OUTPUT}]}
