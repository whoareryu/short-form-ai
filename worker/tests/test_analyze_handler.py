"""analyze 처리기 테스트. 가짜 받아쓰기로 흐름과 무음 문장 거르기를 확인한다."""

import json
import shutil

import pytest

from runner.handlers import HANDLERS
from runner.handlers.analyze import handle_analyze
from runner.jobs import Context, Job
from stt.whisper import SttSegment, Word, drop_hallucinations, drop_non_speech

pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg 없음")


def run(video, out, transcribe, media_kind="speech"):
    job = Job(job_id="j1", project_id="p1", kind="analyze", attempt=1,
              payload={"media_kind": media_kind}, source_url=video.as_uri())
    urls = lambda put, get: {"put": {n: (out / n).as_uri() for n in put}, "get": {}}  # noqa: E731
    return handle_analyze(job, Context(job=job, artifact_urls=urls), transcribe=transcribe)


def fake(path):
    assert path.suffix == ".wav" and path.exists()
    return [
        SttSegment("x", 0.5, 2.0, "안녕하세요", [Word(0.5, 1.0, "안녕"), Word(1.0, 2.0, "하세요")]),
        SttSegment("y", 2.5, 4.0, "반갑습니다", [Word(2.5, 4.0, "반갑습니다")]),
    ]


def test_speech_returns_transcript_and_uploads_stt_json(make_video, tmp_path):
    out = tmp_path / "out"
    result = run(make_video(4), out, fake)
    assert result == {"transcript": [
        {"segment_id": "s0", "start": 0.5, "end": 2.0, "text": "안녕하세요"},
        {"segment_id": "s1", "start": 2.5, "end": 4.0, "text": "반갑습니다"},
    ]}
    stt = json.loads((out / "analysis/stt.json").read_text(encoding="utf-8"))
    assert stt["segments"][0]["words"] == [
        {"start": 0.5, "end": 1.0, "text": "안녕"}, {"start": 1.0, "end": 2.0, "text": "하세요"}]
    assert stt["segments"][1]["segment_id"] == "s1"


def test_silent_payload_skips_transcribe(make_video, tmp_path):
    def boom(path):
        raise AssertionError("불리면 안 된다")

    assert run(make_video(2), tmp_path / "out", boom, media_kind="silent") == {"transcript": []}


def test_drops_sentence_inside_silence():
    segs = [SttSegment("a", 0.5, 2.5, "환각", []), SttSegment("b", 3.2, 5.0, "진짜", [])]
    assert [s.text for s in drop_hallucinations(segs, [(0.0, 3.0)])] == ["진짜"]


def test_drops_empty_text_and_zero_length_sentences():
    segs = [SttSegment("a", 73.3, 73.3, "", []), SttSegment("b", 80.0, 82.0, "  ", []),
            SttSegment("c", 86.0, 86.0, "슬픔", []), SttSegment("d", 90.0, 92.0, "진짜", [])]
    assert [s.text for s in drop_hallucinations(segs, [])] == ["진짜"]


def test_drop_non_speech_uses_whisper_confidence():
    raw = [
        {"text": "슬픔", "no_speech_prob": 0.9, "avg_logprob": -1.5, "compression_ratio": 1.0},
        {"text": "조용한 진짜 말", "no_speech_prob": 0.9, "avg_logprob": -0.4, "compression_ratio": 1.0},
        {"text": "또렷한 말", "no_speech_prob": 0.1, "avg_logprob": -1.5, "compression_ratio": 1.0},
        {"text": "반복 반복", "no_speech_prob": 0.0, "avg_logprob": -0.3, "compression_ratio": 3.0},
        {"text": "값 없음"},
    ]
    assert [r["text"] for r in drop_non_speech(raw)] == ["조용한 진짜 말", "또렷한 말", "값 없음"]


def test_drop_non_speech_drops_very_low_logprob_alone_but_not_nan():
    raw = [
        {"text": "아주 낮음", "no_speech_prob": 0.0, "avg_logprob": -4.06, "compression_ratio": 0.9},
        {"text": "조금 낮음", "no_speech_prob": 0.0, "avg_logprob": -1.5, "compression_ratio": 0.9},
        {"text": "값 nan", "no_speech_prob": 0.0, "avg_logprob": float("nan"), "compression_ratio": 0.9},
    ]
    assert [r["text"] for r in drop_non_speech(raw)] == ["조금 낮음", "값 nan"]


def test_registered():
    assert "analyze" in HANDLERS


def test_handler_drops_sentence_in_leading_silence_keeps_later(lead_silence_video, tmp_path):
    def transcribe(path):
        return [SttSegment("a", 0.5, 2.5, "환각", [Word(0.5, 2.5, "환각")]),
                SttSegment("b", 3.5, 5.5, "진짜", [Word(3.5, 5.5, "진짜")])]

    result = run(lead_silence_video, tmp_path / "out", transcribe)
    assert [t["text"] for t in result["transcript"]] == ["진짜"]


def test_drops_sentences_that_are_only_a_known_made_up_phrase():
    # 무음·음악에서 받아쓰기가 실제로 지어낸 문구(worker/samples 무음 영상 두 개)와 널리 알려진 것
    segs = [SttSegment("a", 15.4, 18.3, "다음 영상에서 만나요!", []),
            SttSegment("b", 14.8, 15.0, "이 시각 세계였습니다.", []),
            SttSegment("c", 291.5, 292.9, "한글자막 by 한효정", []),
            SttSegment("d", 1.0, 3.0, "시청해 주셔서 감사합니다", []),
            SttSegment("e", 4.0, 6.0, "구독과 좋아요 부탁드립니다~", []),
            SttSegment("f", 7.0, 9.0, "다음 영상에서 만나요 오늘 얘기는 여기까지", []),  # 문장 일부면 남긴다
            SttSegment("g", 10.0, 12.0, "진짜", [])]
    assert [s.segment_id for s in drop_hallucinations(segs, [])] == ["f", "g"]
