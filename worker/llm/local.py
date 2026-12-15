"""로컬 LLM(Ollama)을 한 번 부른다. claude -p와 같은 입력(프롬프트, 시스템 프롬프트)을 받아 모델이 낸 JSON을 돌려준다.

POST {CUTPICK_LLM_LOCAL_URL}/api/chat 하나만 쓴다. 도구는 넣지 않는다. 이미지는 content block의 base64를
사용자 메시지 images로 넣는다. 연결·HTTP 오류는 LlmError, 답이 JSON이 아니면 LlmOutputError다.
GPU를 쓰므로 항상 GPU 잠금 안에서 부른다(작업자 안에서는 이미 잡은 잠금이라 바로 지나간다).
설계는 docs/design/worker-local-llm.md.
"""

import os
from collections.abc import Callable
from typing import Any

import httpx

from llm.claude_cli import TIMEOUT_SECONDS, Content, LlmError, parse_model_json
from runner.gpu_lock import gpu_lock

DEFAULT_URL = "http://127.0.0.1:11434"
DEFAULT_MODEL = "qwen3.5:9b"

Post = Callable[..., httpx.Response]


def run_local(prompt: str | Content, system_prompt: str, *, post: Post = httpx.post,
              timeout: float = TIMEOUT_SECONDS) -> Any:
    if isinstance(prompt, str):
        user: dict[str, Any] = {"role": "user", "content": prompt}
    else:
        user = {"role": "user", "content": "\n".join(b["text"] for b in prompt if b["type"] == "text")}
        images = [b["source"]["data"] for b in prompt if b["type"] == "image"]
        if images:
            user["images"] = images
    body = {
        "model": os.environ.get("CUTPICK_LLM_LOCAL_MODEL") or DEFAULT_MODEL,
        "messages": [{"role": "system", "content": system_prompt}, user],
        "format": "json",
        "think": False,
        "stream": False,
        "keep_alive": 0,  # 답한 뒤 바로 GPU에서 내린다. 잠금을 놓으면 GPU가 비어 있다
        "options": {"temperature": 0.2, "num_ctx": 16384},
    }
    url = (os.environ.get("CUTPICK_LLM_LOCAL_URL") or DEFAULT_URL).rstrip("/") + "/api/chat"
    with gpu_lock():
        try:
            res = post(url, json=body, timeout=timeout)
            res.raise_for_status()
            data = res.json()
        except httpx.HTTPStatusError as e:
            raise LlmError(f"로컬 LLM이 HTTP {e.response.status_code}로 답했다: {e.response.text[:300]}") from e
        except httpx.HTTPError as e:
            raise LlmError(f"로컬 LLM 호출 실패({url}): {type(e).__name__}: {e}") from e
        except ValueError as e:
            raise LlmError(f"로컬 LLM 응답 봉투가 JSON이 아니다: {e}") from e
    message = data.get("message") if isinstance(data, dict) else None
    if not isinstance(message, dict):
        raise LlmError(f"로컬 LLM 응답에 message가 없다: {str(data)[:200]}")
    return parse_model_json(message.get("content"))
