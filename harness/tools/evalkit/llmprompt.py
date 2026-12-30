"""평가 대상 LLM 단계(숏폼 나누기·말 판정)의 프롬프트 sha256. 계획 docs/plans/llm-eval-set.md 4.5.

프롬프트를 한 글자라도 바꾸거나 기본 모델·경로를 바꾸면 해시가 바뀐다. 해시에 넣는 것:
- 시스템 프롬프트 전부와 조건부로 붙는 규칙 글(지시 문장, 주인공 화면 비율, 낯선 얼굴, 클로즈업)
- 사용자 메시지 틀(`_user_prompt`를 고정 표본으로 부른 결과)
- 기본 경로(`ROUTE_DEFAULTS`)와 기본 모델(claude `DEFAULT_MODEL`, 로컬 `DEFAULT_MODEL`)
- 로컬 LLM(Ollama) 요청 본문 코드(`local.run_local`의 `body`: temperature·num_ctx·format 등). 작업자 코드는 읽기만 한다
운영 .env의 CUTPICK_LLM_MODEL 같은 환경 값은 코드에 없어 넣지 않는다(바꾸면 사람이 평가를 돌린다).
"""

import ast
import hashlib
import inspect
import json
import textwrap

from harness.tools.evalkit.metrics import WORKER  # noqa: F401  (worker를 sys.path에 넣는다)
from llm import claude_cli, local, tasks  # noqa: E402

TASKS = ("split", "speech")
_SAMPLE = [tasks.Segment(segment_id="s0", start=0.0, end=2.5, text="표본 문장 <하나>"),
           tasks.Segment(segment_id="s1", start=2.5, end=5.0, text="표본 문장 둘")]
_SHARE = {"s0": 0.5}


def local_body() -> str:
    """`local.run_local`이 Ollama에 보내는 본문(body) 식의 코드 글. 호출하지 않고 소스를 읽는다(GPU 잠금을 잡지 않게)."""
    tree = ast.parse(textwrap.dedent(inspect.getsource(local.run_local)))
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "body" for t in node.targets):
            return ast.unparse(node.value)
    raise ValueError("llm.local.run_local에서 body를 찾지 못했다(해시 정의를 고친다)")


def parts(task: str) -> dict:
    """해시에 넣는 값(이름 -> 글). 테스트와 실패 안내가 같은 목록을 본다."""
    models = {"route": tasks.ROUTE_DEFAULTS[task], "claude_model": claude_cli.DEFAULT_MODEL,
              "local_model": local.DEFAULT_MODEL, "local_body": local_body()}
    if task == "speech":
        return {"SPEECH_SYSTEM": tasks.SPEECH_SYSTEM, "user": tasks._user_prompt(_SAMPLE), **models}
    if task == "split":
        return {"SPLIT_SYSTEM": tasks.SPLIT_SYSTEM, "SPLIT_ONE_SYSTEM": tasks.SPLIT_ONE_SYSTEM,
                "_GUARD": tasks._GUARD, "_REQUEST": tasks._REQUEST, "_REQUEST_ONE": tasks._REQUEST_ONE,
                "_ON_SCREEN": tasks._ON_SCREEN, "_STRANGER_FACE": tasks._STRANGER_FACE,
                "_STRANGER_FACE_BLOCK": tasks._STRANGER_FACE_BLOCK, "_CLOSE_UP": tasks._CLOSE_UP,
                "user": tasks._user_prompt(_SAMPLE, "표본 지시", _SHARE, _SHARE, _SHARE), **models}
    raise ValueError(f"평가 대상 단계가 아니다: {task}")


def prompt_sha256(task: str) -> str:
    text = json.dumps(parts(task), ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def system_texts() -> list[str]:
    """사례 글귀가 프롬프트 예시로 새는지 볼 때 쓰는 글(시스템 프롬프트와 규칙 글)."""
    return [v for t in TASKS for k, v in parts(t).items() if k not in ("user", "route", "claude_model", "local_model", "local_body")]
