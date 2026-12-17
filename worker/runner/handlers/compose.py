"""compose 처리기: 사진 홍보 영상의 장면 구성표를 Claude로 쓴다(docs/design/promo-video.md 7장).

사진 프로젝트에는 원본 영상이 없다. 사진은 payload photos 이름마다 산출물에서 받는다.
구성표를 만든 뒤 글(post)을 따로 묻는다. 실패하면 글 없이 구성표만 낸다(docs/design/worker-llm.md 6장).
"""

import logging
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from llm import LlmError, LlmOutputError
from llm.caption import write_promo_post
from llm.claude_cli import Runner
from llm.compose import compose_storyboard
from runner.io import get_artifact
from runner.jobs import Context, Job, Retryable
from tts.voice import load_voice

log = logging.getLogger(__name__)


def handle_compose(job: Job, ctx: Context, *, run: Runner = subprocess.run,
                   voice_loader=load_voice) -> dict[str, Any]:
    payload = job.payload
    voice = voice_loader()
    if voice is None:
        log.warning("음성 모델이 없어 장면 길이를 맞추지 않는다")
    with tempfile.TemporaryDirectory(prefix="cutpick-compose-") as tmp:
        photos = [get_artifact(ctx, name, Path(tmp) / f"{n}{Path(name).suffix}")
                  for n, name in enumerate(payload["photos"], 1)]
        try:
            storyboard = compose_storyboard(payload["prompt"], photos, run=run,
                                         voice_seconds=voice.seconds if voice else None)
        except LlmOutputError:
            raise  # 이미 한 번 다시 물었다. 같은 입력이면 같은 결과라 재시도하지 않는다
        except LlmError as e:
            raise Retryable(f"LLM 실행 실패: {e}") from e
    post = write_promo_post(payload["prompt"], storyboard, run=run)
    return {"storyboard": storyboard} if post is None else {"storyboard": storyboard, "post": post}
