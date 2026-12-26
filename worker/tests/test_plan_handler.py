"""plan 처리기 테스트. 가짜 LLM 실행기를 쓴다(실제 API를 부르지 않는다)."""

import json
import subprocess

import httpx
import pytest

from llm.caption import SHORT_SYSTEM
from media.probe import MediaInfo
from runner.handlers.plan import handle_plan, load_stt, merge_stickers, place_stickers
from runner.jobs import Context, Job, Retryable
from stt.whisper import Word

TRANSCRIPT = [
    {"segment_id": "s0", "start": 10.0, "end": 16.0, "text": "그래서 제가 회사에 사표를 던지고 나왔습니다"},
    {"segment_id": "s1", "start": 16.5, "end": 27.0, "text": "그날 무슨 일이 있었냐면요"},  # 자막 검토에서 고친 문장
    {"segment_id": "gone", "start": 27.0, "end": 28.0, "text": "  "},  # 사용자가 지운 자막
    {"segment_id": "s2", "start": 30.0, "end": 38.0, "text": "첫 달 월급이 들어온 날"},
    {"segment_id": "s3", "start": 38.0, "end": 50.0, "text": "생각지도 못한 일이 생겼어요"},
]


def words(*items):
    return [{"start": s, "end": e, "text": t} for s, e, t in items]


STT = {"segments": [
    {"segment_id": "s0", "start": 10.0, "end": 16.0, "text": "그래서 제가 회사에 사표를 던지고 나왔습니다",
     "words": words((10.0, 10.6, "그래서"), (10.7, 11.2, "제가"), (11.3, 12.0, "회사에"),
                    (12.1, 13.0, "사표를"), (13.1, 14.0, "던지고"), (14.1, 15.8, "나왔습니다"))},
    {"segment_id": "s1", "start": 16.5, "end": 27.0, "text": "그날 무슨 일이 있었냐며",
     "words": words((16.5, 17.0, "그날"), (17.0, 18.0, "무슨"), (18.0, 19.0, "일이"), (19.0, 20.0, "있었냐며"))},
    {"segment_id": "gone", "start": 27.0, "end": 28.0, "text": "음", "words": words((27.0, 28.0, "음"))},
    {"segment_id": "s2", "start": 30.0, "end": 38.0, "text": "첫 달 월급이 들어온 날",
     "words": words((30.2, 30.5, "첫"), (30.5, 31.0, "달"), (31.0, 32.0, "월급이"), (32.0, 33.0, "들어온"),
                    (33.0, 34.0, "날"))},
    {"segment_id": "s3", "start": 38.0, "end": 50.0, "text": "생각지도 못한 일이 생겼어요",
     "words": words((38.0, 40.0, "생각지도"), (40.0, 42.0, "못한"), (42.0, 44.0, "일이"), (44.0, 50.7, "생겼어요"))},
]}


POST = {"title": "사표 던진 날 이야기예요", "caption": "그날 무슨 일이 있었는지 들어 보세요.", "hashtags": ["퇴사", "회사생활"]}


class FakeRun:
    """claude -p 대신 정해진 응답을 차례로 돌려주고 받은 프롬프트를 기록한다.

    글 만들기(llm.caption) 호출은 차례 응답을 쓰지 않고 post로 답하고 post_prompts에 따로 남긴다."""

    def __init__(self, *answers, returncode=0, post=POST):
        self.answers = list(answers)
        self.returncode = returncode
        self.prompts = []
        self.post = post
        self.post_prompts = []

    def __call__(self, command, **kwargs):
        if command[command.index("--system-prompt") + 1] == SHORT_SYSTEM:
            self.post_prompts.append(kwargs["input"])
            text = json.dumps(self.post, ensure_ascii=False)
            failed = self.post is None  # 실행 실패(비정상 종료)
            stdout = json.dumps({"type": "result", "subtype": "success", "is_error": failed, "result": text})
            return subprocess.CompletedProcess(command, int(failed), stdout=stdout, stderr="")
        self.prompts.append(kwargs.get("input", ""))
        text = json.dumps(self.answers.pop(0), ensure_ascii=False)
        stdout = json.dumps({"type": "result", "subtype": "success", "is_error": False, "result": text})
        return subprocess.CompletedProcess(command, self.returncode, stdout=stdout, stderr="")


@pytest.fixture(autouse=True)
def api_key(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")


@pytest.fixture
def store(tmp_path, make_video):
    """산출물 저장소 대신 쓰는 로컬 폴더. get URL은 file://다. 옆에 원본 60초 영상(v1.mp4)을 둔다.

    문장 합(약 39초)이 원본 길이에 비해 충분해 말 영상으로 간다.
    """
    make_video(60, audio=None, size="160x90")
    return tmp_path / "artifacts"


def write_stt(store, data=STT):
    path = store / "analysis" / "stt.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def run_plan(payload, fake, store):
    j = Job("j1", "p1", "plan", 1, payload, source_url=(store.parent / "v1.mp4").as_uri())
    urls = lambda put, get: {"put": {}, "get": {n: (store / n).as_uri() for n in get}}  # noqa: E731
    return handle_plan(j, Context(j, urls), run=fake)


SPEECH = {"speech": True}
SPLIT = {"shorts": [
    {"title": "사표", "hook_title": "사표 던진 그날 무슨 일이?", "segment_ids": ["s0", "s1"],
     "emphasis": {"s0": ["사표를"]}},
    {"title": "월급날", "hook_title": "첫 월급날 생긴 일", "segment_ids": ["s2", "s3"], "emphasis": {}},
]}
NO_STICKERS = [{"stickers": []}] * 2  # fun 숏폼마다 스티커 고르기 응답(숏폼 2개)
PAYLOAD = {"media_kind": "speech", "transcript": TRANSCRIPT,
           "end_card": {"channel_name": "퇴사일기", "video_url": "https://youtu.be/abc"}}


def output_length(edl):
    return sum(c["end"] - c["start"] for c in edl["cuts"])


def assert_subtitles_inside(edl):
    length = output_length(edl)
    for cue in edl["subtitles"]:
        assert 0 <= cue["start"] < cue["end"] <= length + 1e-6
        assert "\n" not in cue["text"]  # 자막은 한 구절 한 줄(SUBTITLE_LINES)
        assert all(w in cue["text"] for w in cue["emphasis_words"])
        times = cue["word_times"]
        assert len(times) == len(cue["text"].split())
        assert all(cue["start"] <= a <= b <= cue["end"] for a, b in times)
        assert all(x[0] <= y[0] for x, y in zip(times, times[1:]))


def test_plan_handler_builds_marketing_edl(store):
    write_stt(store)
    fake = FakeRun(SPEECH, SPLIT, {"mood": "fun"}, *NO_STICKERS)
    first, second = run_plan(PAYLOAD, fake, store)["shorts"]

    assert (first["short_id"], first["title"], first["style"], first["start"], first["end"]) == (
        "short-1", "사표", "highlight", 10.0, 27.0)
    edl = first["edl"]
    assert edl["cuts"] == [{"start": 10.0, "end": 27.0}]
    assert edl["hook_title"] == "사표 던진 그날 무슨 일이?"
    assert edl["end_card"] == "퇴사일기에서 전체 영상 보기"
    assert edl["filter"] == "warm"  # fun은 따뜻한 LUT(docs/design/worker-style-assets.md 5장)
    assert_subtitles_inside(edl)
    subs = edl["subtitles"]
    # 고치지 않은 s0는 단어 시각(출력 기준 초)을 쓰고 강조 단어가 들어간다. 자막 폭(756, 자막 배치 가이드 안전
    # 영역)에 드는 한 줄 구절 세 개로 나뉜다
    assert [s["text"] for s in subs[:3]] == ["그래서 제가 회사에", "사표를 던지고", "나왔습니다"]
    assert (subs[0]["start"], subs[0]["end"]) == (0.0, pytest.approx(2.0))
    assert (subs[1]["start"], subs[1]["end"]) == (pytest.approx(2.1), pytest.approx(4.0))
    assert (subs[2]["start"], subs[2]["end"]) == (pytest.approx(4.1), pytest.approx(5.8))
    assert subs[1]["emphasis_words"] == ["사표를"]
    # 낱말 시각도 출력 기준 초로 옮긴다(하이라이트 자막용)
    flat = [t for s in subs[:3] for pair in s["word_times"] for t in pair]
    assert flat == pytest.approx([0.0, 0.6, 0.7, 1.2, 1.3, 2.0, 2.1, 3.0, 3.1, 4.0, 4.1, 5.8])
    # 고친 s1은 stt 원문과 달라 문장 시간 범위를 글자 비율로 나눈다(한 줄 구절 두 개)
    assert [s["text"] for s in subs[3:]] == ["그날 무슨 일이", "있었냐면요"]
    assert (subs[3]["start"], subs[4]["end"]) == (6.5, 17.0) and subs[3]["end"] == subs[4]["start"]
    assert len(subs) == 5

    edl2 = second["edl"]
    assert_subtitles_inside(edl2)
    assert edl2["subtitles"][0]["start"] == pytest.approx(0.2)  # s2 첫 단어 30.2초
    assert edl2["subtitles"][-1]["end"] == pytest.approx(output_length(edl2))  # 50.7초 단어는 숏폼 끝에서 자른다
    assert all("음" != s["text"] for s in edl2["subtitles"])
    assert all("gone" not in p for p in fake.prompts)  # 지운 자막은 LLM에 넣지 않는다


def test_each_speech_short_gets_post_from_its_transcript_and_hook(store):
    write_stt(store)
    fake = FakeRun(SPEECH, SPLIT, {"mood": "fun"}, *NO_STICKERS)
    first, second = run_plan(PAYLOAD, fake, store)["shorts"]
    assert first["post"] == POST and second["post"] == POST
    assert "body" not in first["post"]  # 숏폼 글에는 body를 쓰지 않는다
    assert len(fake.post_prompts) == 2
    block = json.loads(fake.post_prompts[0].split("<post_json>\n", 1)[1].split("\n</post_json>", 1)[0])
    assert block == {"title": "사표", "hook_title": "사표 던진 그날 무슨 일이?",
                     "transcript": ["그래서 제가 회사에 사표를 던지고 나왔습니다", "그날 무슨 일이 있었냐면요"]}
    assert "첫 달 월급이 들어온 날" in fake.post_prompts[1] and "사표" not in fake.post_prompts[1]


def test_post_failure_keeps_shorts_without_post(store, caplog):
    write_stt(store)
    fake = FakeRun(SPEECH, SPLIT, {"mood": "fun"}, *NO_STICKERS, post={"title": "가격은 9,900원이에요"})
    with caplog.at_level("WARNING"):
        shorts = run_plan(PAYLOAD, fake, store)["shorts"]
    assert len(shorts) == 2 and all("post" not in s for s in shorts)
    assert [s["edl"]["hook_title"] for s in shorts] == ["사표 던진 그날 무슨 일이?", "첫 월급날 생긴 일"]
    assert len(fake.post_prompts) == 4  # 숏폼마다 한 번 다시 묻고 포기한다
    assert "글 만들기 실패" in caplog.text


def test_post_execution_failure_skips_remaining_shorts(store):
    """글 실행 실패(시간 초과 등)가 한 번 나면 남은 숏폼은 묻지 않아 plan 기한을 지킨다."""
    write_stt(store)
    fake = FakeRun(SPEECH, SPLIT, {"mood": "fun"}, *NO_STICKERS, post=None)
    shorts = run_plan(PAYLOAD, fake, store)["shorts"]
    assert len(shorts) == 2 and all("post" not in s for s in shorts)
    assert len(fake.post_prompts) == 1


def test_missing_stt_splits_every_sentence_by_chars(store):
    result = run_plan({"media_kind": "speech", "transcript": TRANSCRIPT}, FakeRun(SPEECH, SPLIT, {"mood": "fun"}, *NO_STICKERS), store)
    edl = result["shorts"][0]["edl"]
    assert_subtitles_inside(edl)
    # 문장 시간 그대로(s0는 한 줄 구절 세 개로 나뉘고 문장 끝 6.0초에서 끝난다, s1은 두 개)
    spans = [(s["start"], s["end"]) for s in edl["subtitles"]]
    assert len(spans) == 5 and spans[0][0] == 0.0 and spans[2][1] == 6.0 and (spans[3][0], spans[4][1]) == (6.5, 17.0)
    assert edl["end_card"] == "전체 영상이 궁금하다면"  # end_card가 없는 옛 payload


def test_load_stt_treats_404_as_missing_and_other_errors_raise():
    j = Job("j1", "p1", "plan", 1, {})
    ctx = Context(j, lambda put, get: {"put": {}, "get": {n: "https://r2.example/" + n for n in get}})
    assert load_stt(ctx, transport=httpx.MockTransport(lambda r: httpx.Response(404))) is None
    body = json.dumps(STT).encode()
    stt = load_stt(ctx, transport=httpx.MockTransport(lambda r: httpx.Response(200, content=body)))
    assert stt["s0"][1][0] == Word(10.0, 10.6, "그래서")
    # 403(서명·권한 문제)은 다시 해도 같으므로 그대로 실패한다
    with pytest.raises(httpx.HTTPStatusError):
        load_stt(ctx, transport=httpx.MockTransport(lambda r: httpx.Response(403)))


def test_load_stt_transient_errors_are_retryable():
    j = Job("j1", "p1", "plan", 1, {})
    ctx = Context(j, lambda put, get: {"put": {}, "get": {n: "https://r2.example/" + n for n in get}})
    with pytest.raises(Retryable):
        load_stt(ctx, transport=httpx.MockTransport(lambda r: httpx.Response(503)))

    def broken(request):
        raise httpx.ConnectError("끊김")
    with pytest.raises(Retryable):
        load_stt(ctx, transport=httpx.MockTransport(broken))


def test_stt_is_loaded_before_spending_on_llm(store, monkeypatch):
    def fail(ctx):
        raise Retryable("저장소 잠깐 안 됨")
    monkeypatch.setattr("runner.handlers.plan.load_stt", fail)
    fake = FakeRun(SPEECH, SPLIT, {"mood": "fun"}, *NO_STICKERS)
    with pytest.raises(Retryable):
        run_plan(PAYLOAD, fake, store)
    assert fake.prompts == []


def test_word_running_past_sentence_end_does_not_overlap_next(store):
    data = json.loads(json.dumps(STT))
    data["segments"][0]["words"][-1]["end"] = 18.5  # s0(끝 16.0)의 마지막 단어가 s1 시작(16.5)을 넘는다
    write_stt(store, data)
    subs = run_plan(PAYLOAD, FakeRun(SPEECH, SPLIT, {"mood": "fun"}, *NO_STICKERS), store)["shorts"][0]["edl"]["subtitles"]
    assert subs[2]["end"] == 6.0  # s0의 마지막 구절(한 줄 자막이라 s0는 세 조각)
    assert all(a["end"] <= b["start"] for a, b in zip(subs, subs[1:]))


def test_one_short_is_cut_to_60_seconds(store):
    transcript = [{"segment_id": "a", "start": 5.0, "end": 95.0, "text": "아주 " * 40 + "긴 말"}]
    result = run_plan({"media_kind": "speech", "transcript": transcript},
                      FakeRun(SPEECH, {"shorts": [{"title": "t", "hook_title": "h", "segment_ids": ["a"]}]},
                              {"mood": "fun"}, *NO_STICKERS), store)
    (short,) = result["shorts"]
    assert (short["start"], short["end"]) == (5.0, 65.0)
    assert short["edl"]["cuts"] == [{"start": 5.0, "end": 65.0}]
    assert_subtitles_inside(short["edl"])


def test_serious_mood_uses_full_subtitles(store):
    result = run_plan(PAYLOAD, FakeRun(SPEECH, SPLIT, {"mood": "serious"}), store)
    assert {s["style"] for s in result["shorts"]} == {"full_subtitle"}
    assert {s["edl"]["filter"] for s in result["shorts"]} == {None}


def test_llm_run_failure_is_retryable(store):
    with pytest.raises(Retryable):
        run_plan(PAYLOAD, FakeRun(SPLIT, returncode=1), store)


def test_lyrics_or_fragments_fall_back_to_silent_plan(store):
    write_stt(store)
    fake = FakeRun({"speech": False}, {"shorts": [{"scenes": [1, 2, 3, 4, 5, 6], "reason": "r"}]})
    shorts = run_plan(PAYLOAD, fake, store)["shorts"]
    # 말 영상 판정 뒤 구간 고르기·분위기는 묻지 않고 무음 방식의 장면 고르기(이미지)만 묻는다
    assert len(fake.prompts) == 2 and '"type": "image"' in fake.prompts[1]
    assert shorts and all(s["title"].startswith("장면 모음") for s in shorts)
    assert all(s["edl"]["subtitles"] == [] and s["edl"]["hook_title"] is None for s in shorts)
    assert shorts[0]["edl"]["end_card"] == "퇴사일기에서 전체 영상 보기"


FACES = {"version": 1, "sample_fps": 5, "tracks": [  # 원본 내내 왼쪽(중심 x 0.3)에 주인공 p1
    {"track_id": "t1", "person_id": "p1", "boxes": [[k / 5, 0.25, 0.2, 0.1, 0.3] for k in range(301)]}]}


def write_faces(store):
    path = store / "analysis" / "faces.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(FACES), encoding="utf-8")


def test_reframe_follows_protagonist_when_enabled(store):
    write_stt(store)
    write_faces(store)
    payload = {**PAYLOAD, "protagonist_person_ids": ["p1"], "reframe_enabled": True}
    shorts = run_plan(payload, FakeRun(SPEECH, SPLIT, {"mood": "fun"}, *NO_STICKERS), store)["shorts"]
    for short in shorts:
        assert short["edl"]["reframe"] == [{"t": 0.0, "cx": 0.3, "cy": 0.5}]


def test_reframe_follows_protagonist_track_ids(store):
    write_stt(store)
    write_faces(store)
    payload = {**PAYLOAD, "protagonist_person_ids": [], "protagonist_track_ids": ["t1"], "reframe_enabled": True}
    shorts = run_plan(payload, FakeRun(SPEECH, SPLIT, {"mood": "fun"}, *NO_STICKERS), store)["shorts"]
    assert all(s["edl"]["reframe"] == [{"t": 0.0, "cx": 0.3, "cy": 0.5}] for s in shorts)


@pytest.mark.parametrize("extra, faces", [
    ({"protagonist_person_ids": ["p1"], "reframe_enabled": False}, True),  # 화면에서 껐다
    ({"protagonist_person_ids": [], "reframe_enabled": True}, True),  # 주인공 없음
    ({"protagonist_person_ids": [], "protagonist_track_ids": [], "reframe_enabled": True}, True),  # 두 목록 다 빔
    ({"protagonist_person_ids": ["p1"], "reframe_enabled": True}, False),  # faces.json 없음(모델 설치 전)
    ({}, True),  # 옛 payload
])
def test_no_reframe_keeps_current_layout(store, extra, faces):
    write_stt(store)
    if faces:
        write_faces(store)
    shorts = run_plan({**PAYLOAD, **extra}, FakeRun(SPEECH, SPLIT, {"mood": "fun"}, *NO_STICKERS), store)["shorts"]
    assert all("reframe" not in s["edl"] for s in shorts)


def test_fun_shorts_get_stickers_at_cue_times(store):
    """fun 숏폼은 LLM이 고른 자막 조각 시각에 고정 자리 스티커를 넣는다(docs/design/worker-style-assets.md 4장)."""
    write_stt(store)
    picks = {"stickers": [{"cue": 2, "tag": "surprise"}, {"cue": 9, "tag": "fire"}, {"cue": 1, "tag": "sparkle"}]}
    fake = FakeRun(SPEECH, SPLIT, {"mood": "fun"}, picks, {"stickers": []})
    first, second = run_plan(PAYLOAD, fake, store)["shorts"]
    cue = first["edl"]["subtitles"][1]
    # 없는 조각 번호(9)와 없는 태그(sparkle)는 버린다
    assert first["edl"]["stickers"] == [{"tag": "surprise", "start": cue["start"], "end": cue["end"],
                                         "x": 0.8, "y": 0.29, "scale": 0.7}]
    assert second["edl"]["stickers"] == []
    assert "<transcript_json>" in fake.prompts[3] and "그날 무슨 일이" in fake.prompts[3] and "있었냐면요" in fake.prompts[3]


def test_serious_shorts_do_not_ask_for_stickers(store):
    fake = FakeRun(SPEECH, SPLIT, {"mood": "serious"})
    result = run_plan(PAYLOAD, fake, store)
    assert [s["edl"]["stickers"] for s in result["shorts"]] == [[], []]
    assert len(fake.prompts) == 3  # 말 영상 판정, 구간, 분위기만


def test_sticker_llm_failure_keeps_plan_without_stickers(store):
    bad = {"stickers": "laugh"}  # 형식 오류: 한 번 다시 묻고도 틀리면 스티커 없이 간다
    result = run_plan(PAYLOAD, FakeRun(SPEECH, SPLIT, {"mood": "fun"}, bad, bad, bad, bad), store)
    assert [s["edl"]["stickers"] for s in result["shorts"]] == [[], []]
    assert {s["style"] for s in result["shorts"]} == {"highlight"}


def test_same_tag_stickers_close_together_merge():
    """같은 태그가 2초 안에 다시 뜨면 깜빡이지 않게 하나로 잇는다. 다른 태그나 먼 것은 따로 둔다."""
    def st(tag, a, b):
        return {"tag": tag, "start": a, "end": b, "x": 0.8, "y": 0.29, "scale": 0.7}
    stickers = [st("laugh", 5.0, 6.0), st("laugh", 1.0, 2.5), st("laugh", 3.5, 4.0), st("fire", 6.5, 7.0),
                st("laugh", 7.5, 8.0), st("laugh", 12.0, 13.0)]
    assert merge_stickers(stickers) == [st("laugh", 1.0, 6.0), st("fire", 6.5, 7.0), st("laugh", 7.5, 8.0),
                                        st("laugh", 12.0, 13.0)]


@pytest.mark.parametrize("width, height, reframe, y", [
    (1920, 1080, None, 0.29),  # 가로 원본, 흐린 배경: 훅 띠 아래 빈 칸
    (1920, 1080, [{"t": 0.0, "cx": 0.5, "cy": 0.5}], 0.453),  # 리프레이밍: 얼굴이 위쪽까지 차므로 자막 띠 바로 위
    (1080, 1920, None, 0.453),  # 세로 원본도 영상이 화면을 채운다
])
def test_stickers_move_down_when_video_fills_screen(width, height, reframe, y):
    edl = {"stickers": [{"tag": "laugh", "start": 0, "end": 1, "x": 0.8, "y": 0.29, "scale": 0.7}]}
    if reframe:
        edl["reframe"] = reframe
    place_stickers([{"edl": edl}], MediaInfo(10.0, width, height, 0, True))
    assert edl["stickers"][0]["y"] == y


# --- 숏폼 지시 문장(prompt, docs/design/prompt-shorts.md 3·5장) ---

import re  # noqa: E402
from pathlib import Path  # noqa: E402

from llm.tasks import ONE_SHORT_NOTE, SHORT_SILENT_NOTE, PromptNote, Segment  # noqa: E402
from llm import LlmOutputError  # noqa: E402
from runner.handlers.plan import close_up_share, on_screen_share, stranger_face_share  # noqa: E402

SPEC = Path(__file__).resolve().parents[2] / "docs" / "spec" / "job-results.schema.json"
PROMPT = "웃긴 장면만 30초로 김철수 나오게"
NOTE = {"status": "followed", "note": "웃음이 터지는 대목 2개를 30초 안팎으로 골랐어요."}
SPLIT_NOTED = {**SPLIT, "request": NOTE}


def _block(text, name):
    found = re.findall(rf"<{name}>\n(.*?)\n</{name}>", text, re.S)
    return json.loads(found[0]) if found else None


def test_plan_passes_prompt_to_split(store):
    write_stt(store)
    fake = FakeRun(SPEECH, SPLIT_NOTED, {"mood": "fun"}, *NO_STICKERS)
    run_plan({**PAYLOAD, "prompt": f"  {PROMPT}\n"}, fake, store)
    speech, split, mood = fake.prompts[:3]
    assert _block(split, "request_json") == {"request": PROMPT}  # 앞뒤 공백을 뗀 값
    # 말 판정·분위기·글 만들기에는 넣지 않는다
    assert all("request_json" not in p and PROMPT not in p for p in (speech, mood, *fake.post_prompts))


def test_plan_result_has_prompt_note(store):
    write_stt(store)
    result = run_plan({**PAYLOAD, "prompt": PROMPT}, FakeRun(SPEECH, SPLIT_NOTED, {"mood": "fun"}, *NO_STICKERS),
                      store)
    assert result["prompt_note"] == NOTE and len(result["shorts"]) == 2


def test_plan_prompt_without_llm_note_has_no_prompt_note(store):
    write_stt(store)
    result = run_plan({**PAYLOAD, "prompt": PROMPT}, FakeRun(SPEECH, SPLIT, {"mood": "fun"}, *NO_STICKERS), store)
    assert "prompt_note" not in result and len(result["shorts"]) == 2


@pytest.mark.parametrize("prompt", [None, "", "   "])
def test_plan_without_prompt_has_no_prompt_note(store, prompt):
    write_stt(store)
    fake = FakeRun(SPEECH, SPLIT, {"mood": "fun"}, *NO_STICKERS)
    result = run_plan({**PAYLOAD, "prompt": prompt}, fake, store)
    assert "prompt_note" not in result
    assert all("request_json" not in p for p in fake.prompts)


def test_plan_old_payload_without_prompt_key(store):
    write_stt(store)
    assert "prompt" not in PAYLOAD
    fake = FakeRun(SPEECH, SPLIT, {"mood": "fun"}, *NO_STICKERS)
    result = run_plan(PAYLOAD, fake, store)
    assert set(result) == {"shorts"} and len(result["shorts"]) == 2
    assert all("request_json" not in p for p in fake.prompts)


def test_plan_one_short_mode_note_partial(store):
    transcript = [{"segment_id": "a", "start": 5.0, "end": 55.0, "text": "아주 " * 40 + "긴 말"}]
    fake = FakeRun(SPEECH, {"shorts": [{"title": "t", "hook_title": "h", "segment_ids": ["a"]}], "request": NOTE},
                   {"mood": "serious"})
    result = run_plan({"media_kind": "speech", "transcript": transcript, "prompt": PROMPT}, fake, store)
    assert result["prompt_note"] == {"status": "partial", "note": ONE_SHORT_NOTE}
    assert len(result["shorts"]) == 1


def test_plan_short_silent_note_unmet(make_video):
    video = make_video(20, audio=None, size="160x90")

    def no_llm(command, **kwargs):
        raise AssertionError("짧은 무음 영상은 LLM을 부르지 않는다")

    j = Job("j1", "p1", "plan", 1, {"media_kind": "silent", "transcript": [], "prompt": PROMPT},
            source_url=video.as_uri())
    result = handle_plan(j, Context(j, lambda put, get: {"put": {}, "get": {}}), run=no_llm)
    assert result["prompt_note"] == {"status": "unmet", "note": SHORT_SILENT_NOTE}
    assert len(result["shorts"]) == 1


def test_plan_silent_fallback_passes_prompt_to_scenes(store):
    write_stt(store)
    fake = FakeRun({"speech": False}, {"shorts": [{"scenes": [1, 2, 3, 4, 5, 6], "reason": "r"}], "request": NOTE})
    result = run_plan({**PAYLOAD, "prompt": PROMPT}, fake, store)
    assert PROMPT in fake.prompts[1] and "<request_json>" in fake.prompts[1]
    assert result["prompt_note"] == NOTE


def _partial_faces(height):
    return {"version": 1, "sample_fps": 5, "tracks": [
        # 주인공 p1은 10~13초에만, 다른 사람 p2는 내내 보인다
        {"track_id": "t1", "person_id": "p1", "boxes": [[10 + k / 5, 0.25, 0.2, 0.1, height] for k in range(16)]},
        {"track_id": "t2", "person_id": "p2", "boxes": [[k / 5, 0.6, 0.2, 0.1, height] for k in range(301)]},
        # 이름 없는 잘린 얼굴(near_person_id)도 주인공으로 친다(계약 3장), 30~34초
        {"track_id": "t3", "person_id": None, "near_person_id": "p1",
         "boxes": [[30 + k / 5, 0.25, 0.2, 0.1, height] for k in range(21)]},
    ]}


# on_screen 테스트용: 얼굴이 작아(높이 0.1) 큰 얼굴 막기·클로즈업에 걸리지 않는다
PARTIAL_FACES = _partial_faces(0.1)
# 같은 시간선에 얼굴이 크다(높이 0.3, 큰 얼굴 기준 0.15·클로즈업 기준 0.25 이상)
BIG_FACES = _partial_faces(0.3)


def test_on_screen_share_from_faces(store):
    segments = [Segment(**s) for s in TRANSCRIPT if s["text"].strip()]
    share = on_screen_share(PARTIAL_FACES, segments, ["p1"])
    # s0 10~16초: 표본 30개 중 10.0~13.0초 16개, s2 30~38초: 40개 중 30.0~34.0초 21개
    assert share == {"s0": 0.53, "s1": 0.0, "s2": 0.53, "s3": 0.0}
    assert on_screen_share(PARTIAL_FACES, segments, [], ["t2"]) == {"s0": 1.0, "s1": 1.0, "s2": 1.0, "s3": 1.0}

    write_stt(store)
    path = store / "analysis" / "faces.json"
    path.write_text(json.dumps(PARTIAL_FACES), encoding="utf-8")
    fake = FakeRun(SPEECH, SPLIT_NOTED, {"mood": "fun"}, *NO_STICKERS)
    run_plan({**PAYLOAD, "prompt": "이 사람 나오는 장면 위주로", "protagonist_person_ids": ["p1"]}, fake, store)
    rows = _block(fake.prompts[1], "transcript_json")
    assert [(r["segment_id"], r["on_screen"]) for r in rows] == [("s0", 0.53), ("s1", 0.0), ("s2", 0.53), ("s3", 0.0)]
    # 얼굴 데이터는 비율 숫자만 간다(상자 좌표 없음)
    assert "0.25" not in fake.prompts[1] and "boxes" not in fake.prompts[1]


def test_stranger_face_share_from_faces():
    segments = [Segment(**s) for s in TRANSCRIPT if s["text"].strip()]
    # 주인공 p1을 정하면 내내 크게(높이 0.3) 보이는 p2가 낯선 얼굴이고, p1의 잘린 얼굴 t3은 빼고 센다
    assert stranger_face_share(BIG_FACES, segments, ["p1"]) == {"s0": 1.0, "s1": 1.0, "s2": 1.0, "s3": 1.0}
    # 주인공을 정하지 않으면 가장 오래 나온 p2를 주인공으로 친다. p1(10~13초)과 이름 없는 t3(30~34초)이 낯선 얼굴
    assert stranger_face_share(BIG_FACES, segments, []) == {"s0": 0.53, "s1": 0.0, "s2": 0.53, "s3": 0.0}
    # 작은 얼굴(높이 0.15 미만)은 세지 않는다
    assert set(stranger_face_share(PARTIAL_FACES, segments, []).values()) == {0.0}


def test_close_up_share_counts_anyone_with_big_face():
    segments = [Segment(**s) for s in TRANSCRIPT if s["text"].strip()]
    # 주인공이든 아니든 높이 0.25 이상이면 센다(p2가 내내 높이 0.3)
    assert close_up_share(BIG_FACES, segments) == {"s0": 1.0, "s1": 1.0, "s2": 1.0, "s3": 1.0}
    assert set(close_up_share(PARTIAL_FACES, segments).values()) == {0.0}
    # 높이 0.2는 큰 얼굴(0.15)이지만 클로즈업(0.25)은 아니다
    assert set(close_up_share(_partial_faces(0.2), segments).values()) == {0.0}


# 원작자로 추정되는 p2는 내내 작게, 모르는 사람 p1은 10~13초(s0)에만 크게 나온다
ONE_STRANGER = {"version": 1, "sample_fps": 5, "tracks": [
    {"track_id": "t1", "person_id": "p1", "boxes": [[10 + k / 5, 0.25, 0.2, 0.1, 0.3] for k in range(16)]},
    {"track_id": "t2", "person_id": "p2", "boxes": [[k / 5, 0.6, 0.2, 0.1, 0.1] for k in range(301)]},
]}


def test_plan_drops_short_with_stranger_face_without_prompt(store, block_stranger_faces):
    """지시가 없어도 모르는 사람 얼굴이 크게 나온 문장(s0 0.53)을 알리고, 그 문장이 든 숏폼은 결과에서 빠진다."""
    write_stt(store)
    (store / "analysis" / "faces.json").write_text(json.dumps(ONE_STRANGER), encoding="utf-8")
    fake = FakeRun(SPEECH, SPLIT, {"mood": "fun"}, *NO_STICKERS)
    shorts = run_plan(PAYLOAD, fake, store)["shorts"]
    rows = _block(fake.prompts[1], "transcript_json")
    assert [(r["segment_id"], r.get("stranger_face")) for r in rows] == [
        ("s0", 0.53), ("s1", None), ("s2", None), ("s3", None)]
    assert "boxes" not in fake.prompts[1] and "on_screen" not in fake.prompts[1]
    assert [s["title"] for s in shorts] == ["월급날"] and shorts[0]["short_id"] == "short-1"
    assert shorts[0]["start"] == 30.0
    # faces.json이 없으면 예전 프롬프트 그대로다
    (store / "analysis" / "faces.json").unlink()
    fake = FakeRun(SPEECH, SPLIT, {"mood": "fun"}, *NO_STICKERS)
    run_plan(PAYLOAD, fake, store)
    assert "stranger_face" not in fake.prompts[1]


def test_plan_fails_when_every_short_has_stranger_face(store, block_stranger_faces):
    """모든 숏폼에 모르는 사람 얼굴이 크게 나오면 한 번 다시 묻고, 그래도 같으면 plan이 LlmOutputError로 실패한다
    (작업은 재시도 없는 실패, 숏폼을 내지 않는다)."""
    write_stt(store)
    (store / "analysis" / "faces.json").write_text(json.dumps(BIG_FACES), encoding="utf-8")
    fake = FakeRun(SPEECH, SPLIT, SPLIT)
    with pytest.raises(LlmOutputError, match="주인공이 아닌 얼굴"):
        run_plan({**PAYLOAD, "protagonist_person_ids": ["p1"]}, fake, store)
    assert len(fake.prompts) == 3 and fake.answers == []


def test_plan_keeps_every_short_when_block_is_off(store):
    """서비스 작업(막기 꺼짐)은 모든 숏폼에 모르는 사람 얼굴이 크게 나와도 실패하지 않고 숏폼을 그대로 낸다."""
    write_stt(store)
    (store / "analysis" / "faces.json").write_text(json.dumps(BIG_FACES), encoding="utf-8")
    fake = FakeRun(SPEECH, SPLIT, {"mood": "fun"}, *NO_STICKERS)
    shorts = run_plan({**PAYLOAD, "protagonist_person_ids": ["p1"]}, fake, store)["shorts"]
    assert [s["title"] for s in shorts] == ["사표", "월급날"]
    assert "stranger_face" in fake.prompts[1]


def test_plan_passes_close_up_for_first_scene(store):
    write_stt(store)
    (store / "analysis" / "faces.json").write_text(json.dumps(ONE_STRANGER), encoding="utf-8")
    fake = FakeRun(SPEECH, SPLIT, {"mood": "fun"}, *NO_STICKERS)
    run_plan(PAYLOAD, fake, store)
    rows = _block(fake.prompts[1], "transcript_json")
    assert [r.get("close_up") for r in rows] == [0.53, None, None, None]


@pytest.mark.parametrize("extra, faces", [
    ({"protagonist_person_ids": ["p1"]}, True),  # 지시 없음
    ({"prompt": PROMPT, "protagonist_person_ids": [], "protagonist_track_ids": []}, True),  # 주인공 없음
    ({"prompt": PROMPT}, True),  # 옛 payload(주인공 키 없음)
    ({"prompt": PROMPT, "protagonist_person_ids": ["p1"]}, False),  # faces.json 없음
])
def test_on_screen_omitted_without_prompt_or_protagonist(store, extra, faces):
    write_stt(store)
    if faces:
        path = store / "analysis" / "faces.json"
        path.write_text(json.dumps(PARTIAL_FACES), encoding="utf-8")
    fake = FakeRun(SPEECH, SPLIT_NOTED if "prompt" in extra else SPLIT, {"mood": "fun"}, *NO_STICKERS)
    run_plan({**PAYLOAD, **extra}, fake, store)
    assert all("on_screen" not in p for p in fake.prompts)


def conforms_to_prompt_note_schema(note: dict, root: dict) -> list[str]:
    """jsonschema 없이 $defs/prompt_note의 키·enum·길이를 직접 본다(작업자 venv에 jsonschema가 없다)."""
    spec = root["$defs"]["prompt_note"]
    out = [f"없는 키 {k}" for k in spec["required"] if k not in note]
    out += [f"정의되지 않은 키 {k}" for k in note if k not in spec["properties"]]
    if note.get("status") not in spec["properties"]["status"]["enum"]:
        out.append("status")
    node, value = spec["properties"]["note"], note.get("note", "")
    if not (isinstance(value, str) and node["minLength"] <= len(value) <= node["maxLength"] and value.strip()):
        out.append("note 길이·공백")
    return out


def test_prompt_note_matches_schema(store):
    root = json.loads(SPEC.read_text(encoding="utf-8"))
    assert root["$defs"]["plan"]["properties"]["prompt_note"] == {"$ref": "#/$defs/prompt_note"}
    spec = root["$defs"]["prompt_note"]
    generated = PromptNote.model_json_schema()
    assert set(generated["properties"]) == set(spec["properties"]) and set(generated["required"]) == set(
        spec["required"])
    assert set(generated["properties"]["status"]["enum"]) == set(spec["properties"]["status"]["enum"])
    for bound in ("minLength", "maxLength"):
        assert generated["properties"]["note"][bound] == spec["properties"]["note"][bound]
    # 코드가 쓰는 노트와 LLM 노트 모두 스키마를 지킨다
    for note in (ONE_SHORT_NOTE, SHORT_SILENT_NOTE):
        assert conforms_to_prompt_note_schema({"status": "partial", "note": note}, root) == []
    write_stt(store)
    result = run_plan({**PAYLOAD, "prompt": PROMPT},
                      FakeRun(SPEECH, {**SPLIT, "request": {"status": "partial", "note": f"  {'가' * 200}  "}},
                              {"mood": "serious"}), store)
    assert result["prompt_note"]["note"] == "가" * 200  # 앞뒤 공백을 떼고 200자
    assert conforms_to_prompt_note_schema(result["prompt_note"], root) == []


def test_plan_does_not_log_prompt_text(store, caplog):
    write_stt(store)
    secret = "김철수 010-1234-5678 나오는 장면만"
    fake = FakeRun(SPEECH, {**SPLIT, "request": {"status": "bogus", "note": secret}}, {"mood": "fun"}, *NO_STICKERS)
    with caplog.at_level("DEBUG"):
        result = run_plan({**PAYLOAD, "prompt": secret}, fake, store)
    assert "prompt_note" not in result
    assert "김철수" not in caplog.text and "010-1234" not in caplog.text
    assert f"숏폼 지시 {len(secret)}자, 노트 없음" in caplog.text
    caplog.clear()
    with caplog.at_level("DEBUG"):
        run_plan({**PAYLOAD, "prompt": secret}, FakeRun(SPEECH, SPLIT_NOTED, {"mood": "fun"}, *NO_STICKERS), store)
    assert "김철수" not in caplog.text and NOTE["note"] not in caplog.text
    assert f"숏폼 지시 {len(secret)}자, 노트 followed" in caplog.text


def test_silent_reason_not_logged_with_prompt(store, caplog):
    """지시가 있으면 장면 고르기 이유(지시를 옮겨 적을 수 있다)를 로그에 남기지 않는다. 지시가 없으면 남긴다."""
    write_stt(store)
    reason = "김철수가 웃는 장면으로 열었다"
    picks = {"shorts": [{"scenes": [1, 2, 3, 4, 5, 6], "reason": reason}]}
    with caplog.at_level("INFO"):
        run_plan({**PAYLOAD, "prompt": PROMPT}, FakeRun({"speech": False}, {**picks, "request": NOTE}), store)
    assert reason not in caplog.text and "무음 숏폼 1 장면" in caplog.text
    caplog.clear()
    with caplog.at_level("INFO"):
        run_plan(PAYLOAD, FakeRun({"speech": False}, picks), store)
    assert reason in caplog.text


def test_broken_faces_keeps_plan_without_on_screen(store, caplog):
    """지시·주인공이 있어도 faces.json이 깨져 있으면 경고만 남기고 on_screen 없이 plan을 마친다."""
    write_stt(store)
    (store / "analysis" / "faces.json").write_text("{깨진", encoding="utf-8")
    fake = FakeRun(SPEECH, SPLIT_NOTED, {"mood": "fun"}, *NO_STICKERS)
    with caplog.at_level("WARNING"):
        result = run_plan({**PAYLOAD, "prompt": PROMPT, "protagonist_person_ids": ["p1"]}, fake, store)
    assert len(result["shorts"]) == 2 and result["prompt_note"] == NOTE
    assert all("on_screen" not in p for p in fake.prompts)
    assert "faces.json을 읽지 못해" in caplog.text


def test_faces_loaded_once_for_on_screen_and_reframe(store, monkeypatch):
    import runner.handlers.plan as plan_module

    write_stt(store)
    write_faces(store)
    names = []
    real = plan_module.get_artifact

    def counting(ctx, name, dest, **kw):
        names.append(name)
        return real(ctx, name, dest, **kw)

    monkeypatch.setattr(plan_module, "get_artifact", counting)
    fake = FakeRun(SPEECH, SPLIT_NOTED, {"mood": "fun"}, *NO_STICKERS)
    payload = {**PAYLOAD, "prompt": PROMPT, "protagonist_person_ids": ["p1"], "reframe_enabled": True}
    shorts = run_plan(payload, fake, store)["shorts"]
    assert names.count("analysis/faces.json") == 1
    assert all(s["edl"]["reframe"] == [{"t": 0.0, "cx": 0.3, "cy": 0.5}] for s in shorts)
    assert "on_screen" in fake.prompts[1]
