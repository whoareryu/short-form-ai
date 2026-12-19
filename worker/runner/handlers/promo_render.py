"""promo_render 처리기: 장면 구성표와 사진으로 홍보 영상 한 편을 만든다(docs/design/promo-video.md 7장).

사진 프로젝트에는 원본 영상이 없다(claim의 원본 URL은 쓰지 않는다). 사진은 payload photos 이름마다 산출물에서 받는다.
배경음악 파일이 없으면 실패시키지 않고 무음 트랙으로 만든다. 음성 모델이 있으면 장면 길이를 음성에 맞추고 문장마다
AI 음성을 넣는다(docs/design/promo-narration.md). 모델이 없으면 음성 없이 만든다.
payload voice가 거짓이면(여행일지) 음성 모델을 부르지 않고 배경음악만 넣는다. 이때는 무음 영상을 내지 않도록 곡 파일이
없으면 실패한다(fail closed). 곡은 분위기 안에서 프로젝트마다 돌려 쓰고(render.music), CC BY 곡이면 끝 카드 아래
줄에 출처를 적는다. 출력 mp4에는 입력의 메타데이터(곡 태그 등)를 옮기지 않는다(-map_metadata -1).
"""

import logging
import subprocess
import tempfile
from pathlib import Path

from render.music import credit_for, track_for
from render.promo import build_promo_command, narration_plan, promo_overlays, scene_frame, total_seconds
from runner.handlers.render import _ffmpeg_error
from runner.io import get_artifact, put_artifact
from runner.jobs import Context, Job
from tts.fit import fit_storyboard
from tts.voice import load_voice

SHORT_ID = "promo-1"
OUTPUT = f"shorts/{SHORT_ID}.mp4"
MAX_RENDER_SECONDS = 60  # 백엔드가 받는 duration 상한

log = logging.getLogger(__name__)


def handle_promo_render(job: Job, ctx: Context, *, voice_loader=load_voice, voice_track: Path | None = None) -> dict:
    """voice_track을 주면 섞기 전 AI 음성만 모은 wav를 거기에 남긴다(로컬 측정용, 결과·계약과 무관)."""
    storyboard = job.payload["storyboard"]
    with_voice = job.payload.get("voice", True) is not False
    music = track_for(storyboard["music"], key=job.project_id)  # 프로젝트마다 돌려 쓰고, 다시 렌더하면 같은 곡
    if music is None and not with_voice:
        raise RuntimeError(f"배경음악({storyboard['music']}) 파일이 없어 음성 없는 영상을 만들지 않는다(scripts/fetch_music.sh)")
    voice = voice_loader() if with_voice else None
    if voice is None:
        if with_voice:
            log.warning("음성 모델이 없어 AI 음성 없이 만든다")
    else:
        fitted = fit_storyboard(storyboard, voice.seconds)
        seconds = total_seconds(fitted)
        if seconds > MAX_RENDER_SECONDS:  # 옛 구성표나 모델 없이 쓴 구성표. 백엔드가 거부하지 않게 음성을 뺀다
            log.warning("맞춘 길이 %.1f초가 %d초를 넘어 AI 음성 없이 만든다", seconds, MAX_RENDER_SECONDS)
            voice = None
        else:
            storyboard = fitted
    with tempfile.TemporaryDirectory(prefix="cutpick-promo-") as tmp:
        work = Path(tmp)
        frames = [scene_frame(get_artifact(ctx, name, work / f"photo-{n}{Path(name).suffix}"), work / f"frame-{n}.png")
                  for n, name in enumerate(job.payload["photos"], 1)]
        first = frames[storyboard["scenes"][0]["photo"] - 1]
        overlays = promo_overlays(storyboard, work, voice.seconds if voice else None, first,
                                  credit_for(music[0]) if music else "")
        narration = [(voice.synth(text, work / f"voice-{k}.wav"), voice_start)
                     for k, (text, _, voice_start, _) in enumerate(narration_plan(storyboard))] if voice else []
        if music is None:
            log.warning("배경음악(%s) 파일이 없어 무음으로 만든다", storyboard["music"])
        out = work / "promo.mp4"
        try:
            subprocess.run(build_promo_command(storyboard, frames, overlays, music, out, narration, voice_track),
                           check=True, capture_output=True)
        except subprocess.CalledProcessError as e:  # 실패 사유에 ffmpeg가 남긴 까닭이 남도록
            raise _ffmpeg_error(e.returncode, e.stderr) from e
        put_artifact(ctx, OUTPUT, out, "video/mp4")
    return {"outputs": [{"short_id": SHORT_ID, "output_name": OUTPUT,
                         "duration": round(total_seconds(storyboard), 1)}]}
