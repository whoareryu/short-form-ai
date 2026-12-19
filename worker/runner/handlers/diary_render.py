"""diary_render 처리기: clean 장면을 하드컷으로 이어 영상 여행일지·브이로그 한 편을 만든다(계약 3장).

payload `{storyboard: DiaryStoryboard, scenes: ["clean/scenes/1.mp4", …]}`(장면마다 하나, 같은 순서). 첫 장면 위
min(2초, 길이) 훅 띠, 장면 문구, 끝 카드(마지막 프레임을 늘려 흐린 위). 장면 sound가 original이면 원래 소리를 켜고 배경음악을
줄이며, music이면 원래 소리를 끈다. 곡은 분위기 안에서 프로젝트마다 돌려 쓰고(render.music), CC BY 곡이면 끝 카드
아래 줄에 출처를 적는다. 배경음악은 늘 깔고 곡 파일이 없으면 무음 영상을 내지 않고 실패한다(fail closed).
출력 mp4에는 메타데이터·챕터를 옮기지 않는다(render.diary). 훅 제목을 고쳐 다시 만들 때도 같은 처리기다.
"""

import subprocess
import tempfile
from pathlib import Path

from llm.diary import check_storyboard
from render.diary import diary_command, diary_overlays, total_seconds
from render.music import credit_for, track_for
from runner.handlers.render import _ffmpeg_error
from runner.io import get_artifact, put_artifact
from runner.jobs import Context, Job

SHORT_ID = "diary-1"
OUTPUT = f"shorts/{SHORT_ID}.mp4"


def handle_diary_render(job: Job, ctx: Context) -> dict:
    storyboard = job.payload["storyboard"]
    names = job.payload["scenes"]
    check_storyboard(storyboard, max(s["item"] for s in storyboard["scenes"]))
    if len(names) != len(storyboard["scenes"]):
        raise ValueError("clean 장면 수가 구성표 장면 수와 다르다")
    music = track_for(storyboard["music"], key=job.project_id)  # 프로젝트마다 돌려 쓰고, 다시 렌더하면 같은 곡
    if music is None:
        raise RuntimeError(f"배경음악({storyboard['music']}) 파일이 없어 영상을 만들지 않는다(scripts/fetch_music.sh)")
    with tempfile.TemporaryDirectory(prefix="cutpick-diary-render-") as tmp:
        work = Path(tmp)
        scenes = [get_artifact(ctx, name, work / f"scene-{k}.mp4") for k, name in enumerate(names, 1)]
        out = work / "diary.mp4"
        try:
            subprocess.run(diary_command(storyboard, scenes, diary_overlays(storyboard, work, credit_for(music[0])), music, out),
                           check=True, capture_output=True)
        except subprocess.CalledProcessError as e:  # 실패 사유에 ffmpeg가 남긴 까닭이 남도록
            raise _ffmpeg_error(e.returncode, e.stderr) from e
        put_artifact(ctx, OUTPUT, out, "video/mp4")
    return {"outputs": [{"short_id": SHORT_ID, "output_name": OUTPUT, "duration": round(total_seconds(storyboard), 1)}]}
