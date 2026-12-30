"""두 번째 검토자 Gemini: 가짜 HTTP로 돈다(실제 Gemini API를 부르지 않는다)."""

import base64
import json
import os

import pytest

from devlog import codexgate, geminigate

KEY = "test-key-NotARealKey-1234567890abcdef"
TEXTS = {"caption": "캡션이에요", "timeline": [{"from": 0, "to": 2, "text": "첫 장면이에요"}]}
AUDIO = {"integrated": -14.0, "music": "없음(효과음과 음성만)"}


def answer(data) -> bytes:
    return json.dumps({"candidates": [{"content": {"parts": [{"text": "생각", "thought": True},
                                                             {"text": json.dumps(data, ensure_ascii=False)}]}}]}
                      ).encode("utf-8")


class FakePost:
    def __init__(self, *replies):
        self.replies, self.calls = list(replies), []

    def __call__(self, url, headers, body, timeout):
        self.calls.append((url, headers, json.loads(body)))
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


@pytest.fixture
def sheet(tmp_path):
    folder = tmp_path / (codexgate.SHEET_DIR_PREFIX + "abc")
    folder.mkdir()
    path = folder / "sheet.jpg"
    path.write_bytes(b"\xff\xd8jpeg")
    return path


def test_no_key_means_no_reviewer(tmp_path, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    assert geminigate.judge_from_env(tmp_path / "없는.env") is None


def test_only_gemini_key_is_read_from_env_file_and_environ_is_untouched(tmp_path, monkeypatch):
    for name in ("GEMINI_API_KEY", "R2_SECRET_ACCESS_KEY", "IG_ACCESS_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    env = tmp_path / ".env"
    env.write_text(f"# 설명\nR2_SECRET_ACCESS_KEY=r2-secret\nGEMINI_API_KEY=\"{KEY}\"\nIG_ACCESS_TOKEN=ig\n", encoding="utf-8")
    before = dict(os.environ)
    judge = geminigate.judge_from_env(env)
    assert judge.key == KEY and judge.model == geminigate.MODEL
    assert dict(os.environ) == before  # 다른 비밀 값도 Gemini 키도 환경에 싣지 않는다(하위 프로세스가 물려받지 않게)


def test_existing_environment_key_wins(tmp_path, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "from-env")
    env = tmp_path / ".env"
    env.write_text("GEMINI_API_KEY=from-file\n", encoding="utf-8")
    assert geminigate.judge_from_env(env).key == "from-env"


def test_same_question_image_inline_and_key_only_in_header(sheet):
    post = FakePost((200, answer({"pass": True, "issues": []})))
    v = geminigate.GeminiJudge(KEY, post=post)(sheet, TEXTS, AUDIO, "promo")
    assert v.passed and v.issues == []
    url, headers, body = post.calls[0]
    assert url == geminigate.ENDPOINT.format(model=geminigate.MODEL) and KEY not in url
    assert headers["x-goog-api-key"] == KEY
    image, prompt = body["contents"][0]["parts"]
    assert image["inline_data"] == {"mime_type": "image/jpeg", "data": base64.b64encode(b"\xff\xd8jpeg").decode()}
    assert prompt["text"] == codexgate.prompt_for(TEXTS, AUDIO, "promo")  # codex와 같은 질문
    assert KEY not in json.dumps(body)


def test_failing_answer_becomes_verdict_with_issues(sheet):
    issue = {"criterion": "문장", "blocking": True, "text": "번역투예요", "expected": "", "seen": ""}
    v = geminigate.GeminiJudge(KEY, post=FakePost((200, answer({"pass": False, "issues": [issue]}))))(
        sheet, TEXTS, AUDIO, "promo")
    assert not v.passed and v.issues == ["[문장] 번역투예요"]


@pytest.mark.parametrize("reply, words", [
    ((429, b'{"error": {"code": 429}}'), "429"),
    ((404, b'{"error": {"message": "no longer available to new users"}}'), "모델 사용 불가"),
    ((500, b"oops"), "오류 500"),
    ((200, b"not json"), "읽지 못했다"),
    ((200, answer({"pass": "yes"})), "형식"),
    (TimeoutError("시간 초과"), "호출 실패"),
])
def test_errors_and_limits_are_skips(sheet, reply, words):
    with pytest.raises(geminigate.GeminiSkip, match=words):
        geminigate.GeminiJudge(KEY, post=FakePost(reply))(sheet, TEXTS, AUDIO, "promo")


@pytest.mark.parametrize("reply", [(400, f'{{"error": "API key {KEY} not valid"}}'.encode()),
                                   OSError(f"연결 실패 key={KEY}")])
def test_key_is_masked_in_error_messages(sheet, reply):
    with pytest.raises(geminigate.GeminiSkip) as e:
        geminigate.GeminiJudge(KEY, post=FakePost(reply))(sheet, TEXTS, AUDIO, "promo")
    assert KEY not in str(e.value) and "***" in str(e.value)


def test_key_is_masked_before_truncation(sheet):
    with pytest.raises(geminigate.GeminiSkip) as e:  # 자르는 자리에 키가 걸쳐도 앞부분이 새지 않는다
        geminigate.GeminiJudge(KEY, post=FakePost((500, ("x" * 190 + KEY).encode())))(sheet, TEXTS, AUDIO, "promo")
    assert KEY[:8] not in str(e.value)


def test_unexpected_error_like_missing_sheet_is_skip(sheet):
    sheet.unlink()
    with pytest.raises(geminigate.GeminiSkip, match="FileNotFoundError"):
        geminigate.GeminiJudge(KEY, post=FakePost())(sheet, TEXTS, AUDIO, "promo")


def test_customer_prefixes_cover_every_worker_temp_folder():
    import re

    from devlog import ROOT

    found = set()
    for path in (ROOT / "worker").rglob("*.py"):
        if ".venv" in path.parts or "tests" in path.parts:
            continue
        found |= set(re.findall(r'prefix="(cutpick-[a-z-]+-)"', path.read_text(encoding="utf-8")))
    assert found and all(name.startswith(geminigate.CUSTOMER_DIR_PREFIXES) for name in found)


@pytest.mark.parametrize("prefix", geminigate.CUSTOMER_DIR_PREFIXES)
def test_customer_work_folder_is_refused_without_sending(tmp_path, prefix):
    folder = tmp_path / f"{prefix}job1" / (codexgate.SHEET_DIR_PREFIX + "x")
    folder.mkdir(parents=True)
    (folder / "sheet.jpg").write_bytes(b"jpeg")
    post = FakePost()
    with pytest.raises(geminigate.GeminiSkip, match="손님"):
        geminigate.GeminiJudge(KEY, post=post)(folder / "sheet.jpg", TEXTS, AUDIO, "promo")
    assert post.calls == []


def test_only_contact_sheet_images_and_public_texts_are_sent(tmp_path, sheet):
    post = FakePost()
    judge = geminigate.GeminiJudge(KEY, post=post)
    video = sheet.parent / "reel.mp4"
    video.write_bytes(b"mp4")
    with pytest.raises(geminigate.GeminiSkip, match="그림만"):
        judge(video, TEXTS, AUDIO, "promo")
    other = tmp_path / "elsewhere" / "sheet.jpg"
    other.parent.mkdir()
    other.write_bytes(b"jpeg")
    with pytest.raises(geminigate.GeminiSkip, match="밖의 그림"):
        judge(other, TEXTS, AUDIO, "promo")
    with pytest.raises(geminigate.GeminiSkip, match="transcript"):
        judge(sheet, {**TEXTS, "transcript": "손님 말"}, AUDIO, "promo")
    assert post.calls == []
