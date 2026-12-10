"""compose 처리기: 사진 홍보 영상의 장면 구성표를 Claude로 쓴다(docs/design/promo-video.md 7장).

사진 프로젝트에는 원본 영상이 없다. 사진은 payload photos 이름마다 산출물에서 받는다.
"""

import subprocess
import tempfile
from pathlib import Path
from typing import Any

from llm import LlmError, LlmOutputError
from llm.claude_cli import Runner
from llm.compose import compose_storyboard
from runner.io import get_artifact
from runner.jobs import Context, Job, Retryable


def handle_compose(job: Job, ctx: Context, *, run: Runner = subprocess.run) -> dict[str, Any]:
    payload = job.payload
    with tempfile.TemporaryDirectory(prefix="cutpick-compose-") as tmp:
        photos = [get_artifact(ctx, name, Path(tmp) / f"{n}{Path(name).suffix}")
                  for n, name in enumerate(payload["photos"], 1)]
        try:
            storyboard = compose_storyboard(payload["prompt"], photos, run=run)
        except LlmOutputError:
            raise  # 이미 한 번 다시 물었다. 같은 입력이면 같은 결과라 재시도하지 않는다
        except LlmError as e:
            raise Retryable(f"LLM 실행 실패: {e}") from e
    return {"storyboard": storyboard}
