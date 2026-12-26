"""claude -p(헤드리스)를 한 번 호출한다. 도구·MCP 없이 프롬프트를 넣고 모델이 낸 JSON을 돌려받는다.

이미지를 함께 보낼 때는 --input-format stream-json으로 사용자 메시지 하나(텍스트·이미지 content block)를 stdin에 넣는다.
이 형식은 --output-format stream-json(--verbose 필수)만 받으므로 출력 줄 중 마지막 result 줄을 봉투로 쓴다.

인증: 기본(CUTPICK_LLM_AUTH 비움 또는 login)은 내 Claude 로그인을 쓴다(API 비용 없음). 자식 환경에서 API 키를 지우고,
--bare는 키 인증을 강제하므로 빼는 대신 --safe-mode·--setting-sources ""·--disable-slash-commands로 훅·플러그인·설정을 막는다.
CUTPICK_LLM_AUTH=api_key는 ANTHROPIC_API_KEY만 쓰고 --bare로 돈다(유료 키가 필요할 때).
작업자 단계(llm.tasks._ask)는 다른 사용자의 요청이라 auth="api_key"로 고정해 부른다. 로그인 기본값은 devlog(내 계정 콘텐츠)만 쓴다.

비용: 봉투의 total_cost_usd를 프로세스 안 합계에 더한다. 작업자 루프가 작업마다 take_llm_cost()로 비우고 complete 결과의
llm_cost_usd로 보낸다(계약 4장). 실패 응답이라도 봉투에 값이 있으면 더한다(그 호출도 청구된다).
"""

import json
import os
import subprocess
import tempfile
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

Content = list[dict[str, Any]]  # 사용자 메시지 content block(text, image)

MCP_CONFIG = Path(__file__).with_name("mcp.empty.json")
DEFAULT_MODEL = "sonnet"
DEFAULT_MAX_BUDGET_USD = "0.25"
TIMEOUT_SECONDS = 180

LOGIN_BLOCKED_ENV = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL",
                     "CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX", "CLAUDE_CODE_USE_FOUNDRY")

# 자식 claude 프로세스에 넘기는 환경 변수. 그 밖(WORKER_TOKEN, R2 키, 인스타 토큰 등)은 넘기지 않는다.
# 로그인 자격 증명은 HOME(또는 CLAUDE_CONFIG_DIR) 아래에 있어 따로 넘길 값이 없다. 키 경로만 ANTHROPIC_API_KEY를 더한다
CHILD_ENV = ("PATH", "HOME", "USER", "LOGNAME", "SHELL", "TMPDIR", "TERM", "TZ", "LANG", "LANGUAGE",
             "XDG_CONFIG_HOME", "XDG_CACHE_HOME", "XDG_DATA_HOME", "XDG_STATE_HOME", "XDG_RUNTIME_DIR",
             "CLAUDE_CONFIG_DIR", "NODE_EXTRA_CA_CERTS", "SSL_CERT_FILE", "SSL_CERT_DIR",
             "HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "no_proxy", "all_proxy")
CHILD_ENV_PREFIXES = ("LC_",)
EXCERPT = 80  # 오류 문구에 싣는 stderr·모델 응답 앞부분 글자 수(사용자 대본이 로그·fail 본문으로 새지 않게)

Runner = Callable[..., subprocess.CompletedProcess]


def child_env(login: bool, environ: dict[str, str] | None = None) -> dict[str, str]:
    """허용 목록에 있는 값만 담은 자식 환경. login이 아니면 ANTHROPIC_API_KEY(앞뒤 공백 뺀 값)를 더한다."""
    environ = dict(os.environ) if environ is None else environ
    env = {k: v for k, v in environ.items() if k in CHILD_ENV or k.startswith(CHILD_ENV_PREFIXES)}
    if not login:
        env["ANTHROPIC_API_KEY"] = environ.get("ANTHROPIC_API_KEY", "").strip()
    return env


def _excerpt(text: Any) -> str:
    text = str(text or "")
    return f"{len(text)}자, 앞부분: {text[:EXCERPT]!r}"


_cost_lock = threading.Lock()
_cost_usd = 0.0  # 마지막 take_llm_cost() 뒤로 claude -p 봉투가 알린 비용 합


def take_llm_cost() -> float:
    """쌓인 claude 비용(USD)을 돌려주고 0으로 비운다. 로컬 Ollama 호출은 더하지 않는다(0)."""
    global _cost_usd
    with _cost_lock:
        spent, _cost_usd = _cost_usd, 0.0
    return spent


def spent_llm_cost() -> float:
    """비우지 않고 지금까지 쌓인 claude 비용(USD). 글 만들기(llm.caption)가 작업 예산을 볼 때 쓴다."""
    with _cost_lock:
        return _cost_usd


def _add_cost(envelope: Any) -> None:
    global _cost_usd
    cost = envelope.get("total_cost_usd") if isinstance(envelope, dict) else None
    if isinstance(cost, (int, float)) and not isinstance(cost, bool) and 0 <= cost < float("inf"):
        with _cost_lock:
            _cost_usd += cost


class LlmError(RuntimeError):
    """claude -p 실행 실패: 키 없음, 시간 초과, 비정상 종료, 오류 응답."""


class LlmOutputError(LlmError):
    """모델 응답이 JSON이 아니거나 형식·규칙을 어겼다."""


def build_command(system_prompt: str, model: str, max_budget_usd: str, login: bool = False,
                  stream: bool = False) -> list[str]:
    # 기본: --bare가 CLAUDE.md·훅·플러그인을 읽지 않고 인증은 ANTHROPIC_API_KEY만 쓴다.
    # login: --bare 대신 설정 출처를 비워 같은 격리를 맞춘다(인증은 로그인).
    isolation = ["--safe-mode", "--setting-sources", "", "--disable-slash-commands"] if login else ["--bare"]
    io = ["--input-format", "stream-json", "--output-format", "stream-json", "--verbose"] if stream else [
        "--output-format", "json"]
    return [
        "claude", "-p",
        *isolation,
        *io,
        "--model", model,
        "--max-turns", "1",
        "--tools", "",  # 내장 도구 전부 끔
        "--strict-mcp-config", "--mcp-config", str(MCP_CONFIG),  # MCP 서버 0개
        "--no-session-persistence",
        "--max-budget-usd", max_budget_usd,
        "--system-prompt", system_prompt,
    ]


def run_claude(prompt: str | Content, system_prompt: str, *, run: Runner = subprocess.run,
               timeout: float = TIMEOUT_SECONDS, auth: str | None = None) -> Any:
    """프롬프트는 stdin으로 넣는다. 모델이 답한 JSON 값을 돌려준다.

    prompt가 content block 목록이면(이미지 포함) stream-json 사용자 메시지 한 줄로 넣는다.
    auth를 주면 CUTPICK_LLM_AUTH 대신 그 값을 쓴다(작업자 단계는 api_key로 고정한다).
    """
    auth = auth or (os.environ.get("CUTPICK_LLM_AUTH") or "").strip() or "login"
    if auth not in ("api_key", "login"):
        raise LlmError(f"CUTPICK_LLM_AUTH는 비우거나 api_key 또는 login이어야 한다(받은 값: {auth})")
    login = auth == "login"
    # 허용 목록만 넘긴다. 로그인이면 키나 다른 유료 제공자 값(LOGIN_BLOCKED_ENV)은 목록에 없어 넘어가지 않는다
    env = child_env(login)
    if not login and not env["ANTHROPIC_API_KEY"]:
        raise LlmError("ANTHROPIC_API_KEY가 없어 claude -p를 실행하지 않는다(구독 로그인으로 넘어가지 않게 막는다)")
    model = os.environ.get("CUTPICK_LLM_MODEL") or DEFAULT_MODEL
    budget = os.environ.get("CUTPICK_LLM_MAX_BUDGET_USD") or DEFAULT_MAX_BUDGET_USD
    stream = not isinstance(prompt, str)
    command = build_command(system_prompt, model, budget, login, stream)
    if stream:
        prompt = json.dumps({"type": "user", "message": {"role": "user", "content": prompt}}, ensure_ascii=False) + "\n"

    with tempfile.TemporaryDirectory(prefix="cutpick-llm-") as cwd:
        try:
            proc = run(command, input=prompt, capture_output=True, text=True, timeout=timeout,
                       cwd=cwd, env=env)
        except subprocess.TimeoutExpired as e:
            raise LlmError(f"claude -p가 {timeout}초 안에 끝나지 않았다") from e
        except FileNotFoundError as e:
            raise LlmError("claude 실행 파일을 PATH에서 찾지 못했다") from e

    try:
        if stream:  # 줄마다 이벤트 하나. 마지막 result 줄이 봉투다
            events = [json.loads(line) for line in proc.stdout.splitlines() if line.strip()]
            envelope = next((e for e in reversed(events) if isinstance(e, dict) and e.get("type") == "result"), None)
        else:
            envelope = json.loads(proc.stdout)
    except json.JSONDecodeError:
        raise LlmError(f"claude -p 출력이 JSON이 아니다(종료 코드 {proc.returncode}, "
                       f"stderr {_excerpt(proc.stderr)})") from None
    _add_cost(envelope)
    if (proc.returncode != 0 or not isinstance(envelope, dict)
            or envelope.get("is_error") or envelope.get("subtype") != "success"):
        detail = envelope.get("result") if isinstance(envelope, dict) else envelope
        raise LlmError(f"claude -p 실패(종료 코드 {proc.returncode}, 응답 {_excerpt(detail)})")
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
        # 응답 원문은 오류 메시지에 싣지 않는다(작업 실패 로그·fail 본문으로 나가고 지시 문장이 섞일 수 있다)
        raise LlmOutputError(f"모델 응답이 JSON이 아니다({len(text)}자)") from None
