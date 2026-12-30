"""게시 전 두 번째 검토자: Google Gemini API 무료 등급(2026-12-31 사용자 결정).

- codex 판정과 같은 질문(codexgate.prompt_for, 같은 기준·같은 JSON 형식)을 같은 접촉 시트 한 장과 함께 묻는다.
  codex·OCR이 통과한 판에만 묻고(codexgate.review), 결과는 out/codex.jsonl의 gemini 칸에 함께 남는다.
- 합치기: codex 통과 + Gemini 통과면 통과, codex 통과 + Gemini 불합격이면 "사람 확인 필요"(자동 게시 막음, 고치지
  않음). 키가 없거나, 오류·한도 초과(429)·모델 사용 불가(404)·응답 형식 오류면 건너뜀으로 기록하고 codex 판정대로 간다.
  codex 기준은 그대로다(Gemini는 막을 수만 있고 통과시킬 수는 없다).
- 개인정보: 무료 등급 입력은 구글이 학습·사람 검토에 쓴다. 그래서 우리가 공개할 콘텐츠(게시할 릴스의 접촉 시트 한
  장, 캡션·대본·자막 글, 소리 측정값)만 보낸다. 손님 영상·자막·개인정보는 절대 보내지 않는다. 이미지는 codexgate가
  만든 접촉 시트 임시 폴더(SHEET_DIR_PREFIX)나 devlog/out 안의 그림만, 작업자 작업 폴더(손님 미디어)는 거절하고,
  글은 공개 문구 칸(PUBLIC_TEXT_KEYS)만 받는다. 거절도 건너뜀이다.
- 키는 devlog/.env의 GEMINI_API_KEY(runner.config.load_env_file, 이미 있는 환경 변수가 이긴다). 키는 헤더
  x-goog-api-key로만 보내고 주소·기록·오류 글에 남기지 않는다(오류 글에서 키 값을 가린다).
- 새 의존성 없이 urllib로 REST generateContent를 부른다. 이미지는 inline_data(base64).
"""

import base64
import json
import os
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path

from devlog import ROOT, codexgate

MODEL = "gemini-3-flash-preview"  # 무료 등급 Flash(2026-12-31 실제 키로 무료 호출 확인, gemini-2.5-flash는 새 사용자 404)
ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
ENV_FILE = ROOT / "devlog" / ".env"
TIMEOUT = 120  # 초
# 손님 미디어가 놓이는 작업자 작업 폴더 접두어(worker/runner/handlers). 이 안의 파일은 보내지 않는다
CUSTOMER_DIR_PREFIXES = ("cutpick-pre-", "cutpick-plan-", "cutpick-scenes-", "cutpick-render-", "cutpick-compose-",
                         "cutpick-travel-", "cutpick-diary-")
IMAGE_TYPES = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png"}
# codexgate.texts_for(+ ocr_check)가 만드는 공개 문구 칸. 다른 칸(받아쓰기·손님 자막 등)이 끼면 보내지 않는다
PUBLIC_TEXT_KEYS = {"hook", "scenes", "narration", "sfx", "caption", "timeline", "hook_title", "scene_captions",
                    "end_card", "label", "ocr_check"}

Post = Callable[[str, dict, bytes, float], tuple[int, bytes]]  # (주소, 헤더, 본문, 시간 제한) -> (상태 코드, 본문)


class GeminiSkip(codexgate.SecondSkip):
    """Gemini 검토를 하지 못했다(건너뜀으로 기록)."""


def _post(url: str, headers: dict, body: bytes, timeout: float) -> tuple[int, bytes]:
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def mask(text: str, key: str) -> str:
    """글에서 키 값을 가린다(키 형식은 바뀔 수 있어 접두어가 아니라 값 자체로 찾는다)."""
    return text.replace(key, "***") if key else text


def check_sendable(sheet: Path, texts: dict) -> None:
    """공개할 콘텐츠만 보낸다. 아니면 GeminiSkip."""
    real = Path(sheet).resolve()
    if any(part.startswith(CUSTOMER_DIR_PREFIXES) for part in real.parts):
        raise GeminiSkip(f"손님 작업 폴더의 파일은 보내지 않는다: {real.parent.name}")
    if real.suffix.lower() not in IMAGE_TYPES:
        raise GeminiSkip(f"접촉 시트 그림만 보낸다(받은 것: {real.suffix or '확장자 없음'})")
    if not (real.parent.name.startswith(codexgate.SHEET_DIR_PREFIX)
            or real.is_relative_to((ROOT / "devlog" / "out").resolve())):
        raise GeminiSkip("접촉 시트 임시 폴더나 devlog/out 밖의 그림은 보내지 않는다")
    extra = set(texts) - PUBLIC_TEXT_KEYS
    if extra:
        raise GeminiSkip(f"공개 문구가 아닌 칸은 보내지 않는다: {sorted(extra)}")


class GeminiJudge:
    """codexgate.Judge와 같은 꼴: (sheet, texts, audio, kind, note=()) -> Verdict. 못 하면 GeminiSkip."""

    def __init__(self, key: str, model: str = MODEL, post: Post = _post):
        self.key, self.model, self.post = key, model, post

    def __call__(self, sheet: Path, texts: dict, audio: dict, kind: str, note=()) -> codexgate.Verdict:
        check_sendable(sheet, texts)
        image = Path(sheet).read_bytes()
        body = {"contents": [{"role": "user", "parts": [
                    {"inline_data": {"mime_type": IMAGE_TYPES[Path(sheet).suffix.lower()],
                                     "data": base64.b64encode(image).decode("ascii")}},
                    {"text": codexgate.prompt_for(texts, audio, kind, list(note))}]}],
                "generationConfig": {"responseMimeType": "application/json", "temperature": 0}}
        headers = {"Content-Type": "application/json", "x-goog-api-key": self.key}
        try:
            status, raw = self.post(ENDPOINT.format(model=self.model), headers, json.dumps(body).encode("utf-8"),
                                    TIMEOUT)
        except Exception as e:  # 연결·시간 초과 등
            raise GeminiSkip(mask(f"Gemini 호출 실패: {type(e).__name__}: {e}", self.key)) from None
        text = raw.decode("utf-8", "replace") if isinstance(raw, bytes) else str(raw)
        if status == 429:
            raise GeminiSkip("Gemini 무료 한도 초과(429)")
        if status == 404:
            raise GeminiSkip(mask(f"Gemini 모델 사용 불가(404, {self.model}): {text[:200]}", self.key))
        if status != 200:
            raise GeminiSkip(mask(f"Gemini 오류 {status}: {text[:200]}", self.key))
        try:
            parts = json.loads(text)["candidates"][0]["content"]["parts"]
            answer = "".join(p.get("text", "") for p in parts if not p.get("thought")).strip()
            if answer.startswith("```"):
                answer = answer.strip("`").removeprefix("json").strip()
            data = json.loads(answer)
        except (ValueError, KeyError, IndexError, TypeError, AttributeError):
            raise GeminiSkip(mask(f"Gemini 응답을 읽지 못했다: {text[:200]}", self.key)) from None
        if not codexgate.valid_answer(data):
            raise GeminiSkip(mask(f"Gemini 응답 형식이 틀렸다: {str(data)[:200]}", self.key))
        return codexgate.verdict_of(data)


def judge_from_env(env_file: Path = ENV_FILE, post: Post = _post) -> GeminiJudge | None:
    """devlog/.env(이미 있는 환경 변수가 이긴다)의 GEMINI_API_KEY로 검토자를 만든다. 키가 없으면 None(건너뜀)."""
    from runner.config import load_env_file

    load_env_file(env_file)
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    return GeminiJudge(key, post=post) if key else None
