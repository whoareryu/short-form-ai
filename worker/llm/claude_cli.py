"""claude -p(헤드리스)를 한 번 호출한다. 도구·MCP 없이 프롬프트를 넣고 모델이 낸 JSON을 돌려받는다.

인증: 기본(CUTPICK_LLM_AUTH 비움 또는 login)은 내 Claude 로그인을 쓴다(API 비용 없음). 자식 환경에서 API 키를 지우고,
--bare는 키 인증을 강제하므로 빼는 대신 --safe-mode·--setting-sources ""·--disable-slash-commands로 훅·플러그인·설정을 막는다.
CUTPICK_LLM_AUTH=api_key는 ANTHROPIC_API_KEY만 쓰고 --bare로 돈다(유료 키가 필요할 때).
"""

import json
import os
import subprocess
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

MCP_CONFIG = Path(__file__).with_name("mcp.empty.json")
DEFAULT_MODEL = "sonnet"
DEFAULT_MAX_BUDGET_USD = "0.25"
TIMEOUT_SECONDS = 180

LOGIN_BLOCKED_ENV = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL",
                     "CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX", "CLAUDE_CODE_USE_FOUNDRY")

Runner = Callable[..., subprocess.CompletedProcess]


class LlmError(RuntimeError):
    """claude -p 실행 실패: 키 없음, 시간 초과, 비정상 종료, 오류 응답."""


class LlmOutputError(LlmError):
    """모델 응답이 JSON이 아니거나 형식·규칙을 어겼다."""


def build_command(system_prompt: str, model: str, max_budget_usd: str, login: bool = False) -> list[str]:
    # 기본: --bare가 CLAUDE.md·훅·플러그인을 읽지 않고 인증은 ANTHROPIC_API_KEY만 쓴다.
    # login: --bare 대신 설정 출처를 비워 같은 격리를 맞춘다(인증은 로그인).
    isolation = ["--safe-mode", "--setting-sources", "", "--disable-slash-commands"] if login else ["--bare"]
    return [
        "claude", "-p",
        *isolation,
        "--output-format", "json",
        "--model", model,
        "--max-turns", "1",
        "--tools", "",  # 내장 도구 전부 끔
        "--strict-mcp-config", "--mcp-config", str(MCP_CONFIG),  # MCP 서버 0개
        "--no-session-persistence",
        "--max-budget-usd", max_budget_usd,
        "--system-prompt", system_prompt,
    ]


def run_claude(prompt: str, system_prompt: str, *, run: Runner = subprocess.run,
               timeout: float = TIMEOUT_SECONDS) -> Any:
    """프롬프트는 stdin으로 넣는다. 모델이 답한 JSON 값을 돌려준다."""
    auth = (os.environ.get("CUTPICK_LLM_AUTH") or "").strip() or "login"
    if auth not in ("api_key", "login"):
        raise LlmError(f"CUTPICK_LLM_AUTH는 비우거나 api_key 또는 login이어야 한다(받은 값: {auth})")
    login = auth == "login"
    env = dict(os.environ)
    if login:  # 키나 다른 유료 제공자로 몰래 넘어가지 않게 자식 프로세스에서 지운다
        for name in LOGIN_BLOCKED_ENV:
            env.pop(name, None)
    else:
        api_key = env.get("ANTHROPIC_API_KEY", "").strip()
        if not api_key:
            raise LlmError("ANTHROPIC_API_KEY가 없어 claude -p를 실행하지 않는다(구독 로그인으로 넘어가지 않게 막는다)")
        env["ANTHROPIC_API_KEY"] = api_key
    model = os.environ.get("CUTPICK_LLM_MODEL") or DEFAULT_MODEL
    budget = os.environ.get("CUTPICK_LLM_MAX_BUDGET_USD") or DEFAULT_MAX_BUDGET_USD
    command = build_command(system_prompt, model, budget, login)

    with tempfile.TemporaryDirectory(prefix="cutpick-llm-") as cwd:
        try:
            proc = run(command, input=prompt, capture_output=True, text=True, timeout=timeout,
                       cwd=cwd, env=env)
        except subprocess.TimeoutExpired as e:
            raise LlmError(f"claude -p가 {timeout}초 안에 끝나지 않았다") from e
        except FileNotFoundError as e:
            raise LlmError("claude 실행 파일을 PATH에서 찾지 못했다") from e

    try:
        envelope = json.loads(proc.stdout)
    except json.JSONDecodeError:
        raise LlmError(f"claude -p 출력이 JSON이 아니다(종료 코드 {proc.returncode}): {proc.stderr[-500:]}") from None
    if (proc.returncode != 0 or not isinstance(envelope, dict)
            or envelope.get("is_error") or envelope.get("subtype") != "success"):
        detail = envelope.get("result") if isinstance(envelope, dict) else envelope
        raise LlmError(f"claude -p 실패(종료 코드 {proc.returncode}): {str(detail)[:500]}")
    return parse_model_json(envelope.get("result"))


def parse_model_json(text: Any) -> Any:
    if not isinstance(text, str):
        raise LlmOutputError("모델 응답이 문자열이 아니다")
    text = text.strip()
    if text.startswith("```"):  # 코드 블록으로 감싼 답은 벗긴다
        text = text.split("\n", 1)[-1].rsplit("```", 1)[0]
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        raise LlmOutputError(f"모델 응답이 JSON이 아니다: {text[:200]}") from None
