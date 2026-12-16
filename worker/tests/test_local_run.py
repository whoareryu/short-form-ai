"""로컬 한 파일 명령 테스트. 가짜 받아쓰기와 가짜 LLM으로 처리기를 끝까지 돌린다."""

import json
import shutil
import subprocess

import pytest

from runner.local import run_local
from stt.whisper import SttSegment, Word

pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg 없음")

SENTENCES = ["안녕하세요 오늘은", "숏츠를 만드는", "방법을 알려드릴게요", "두 번째 이야기는", "자막이 나오는", "마지막입니다"]


def fake_transcribe(wav):
    return [SttSegment(f"x{i}", i * 6.0, i * 6.0 + 5.5, t,
                       [Word(i * 6.0, i * 6.0 + 5.5, t.split()[0])]) for i, t in enumerate(SENTENCES)]


class FakeRun:
    def __init__(self, *answers):
        self.answers = list(answers)

    def __call__(self, command, **kwargs):
        text = json.dumps(self.answers.pop(0), ensure_ascii=False)
        stdout = json.dumps({"type": "result", "subtype": "success", "is_error": False, "result": text})
        return subprocess.CompletedProcess(command, 0, stdout=stdout, stderr="")


def test_run_local_end_to_end_with_fakes(make_video, tmp_path, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    split = {"shorts": [
        {"title": "첫째", "hook_title": "첫 번째 이야기", "segment_ids": ["s0", "s1", "s2"], "emphasis": {}},
        {"title": "둘째", "hook_title": "두 번째 이야기", "segment_ids": ["s3", "s4", "s5"], "emphasis": {}},
    ]}
    out = tmp_path / "out"
    outputs = run_local(make_video(36, size="320x180"), out, transcribe=fake_transcribe,
                        llm_run=FakeRun({"speech": True}, split, {"mood": "serious"}), channel_name="채널", video_url="https://a.b/c")

    assert sorted(p.name for p in (out / "shorts").glob("*.mp4")) == ["short-1.mp4", "short-2.mp4"]
    assert [p.name for p in outputs] == ["short-1.mp4", "short-2.mp4"]
    report = json.loads((out / "report.json").read_text(encoding="utf-8"))
    assert [s["title"] for s in report["shorts"]] == ["첫째", "둘째"]
    assert report["shorts"][0]["hook_title"] == "첫 번째 이야기"
    assert [s["style"] for s in report["shorts"]] == ["full_subtitle", "full_subtitle"]  # 분위기 serious
    assert report["shorts"][0]["subtitle_count"] >= 3
    assert set(report["stage_seconds"]) == {"preprocess", "analyze", "plan", "render"}
    assert (out / "artifacts" / "analysis" / "stt.json").exists()
    # 품질 검토용으로 숏폼마다 EDL을 남긴다
    for short in report["shorts"]:
        edl = json.loads((out / "artifacts" / "edl" / f"{short['short_id']}.json").read_text(encoding="utf-8"))
        assert edl["hook_title"] == short["hook_title"]
        assert len(edl["subtitles"]) == short["subtitle_count"]


def test_run_local_silent_video_without_llm(make_video, tmp_path):
    def no_llm(command, **kwargs):
        raise AssertionError("무음 영상은 LLM을 부르지 않는다")
    out = tmp_path / "out"
    outputs = run_local(make_video(20, audio=None, size="320x180"), out, llm_run=no_llm)

    assert [p.name for p in outputs] == ["short-1.mp4"]
    report = json.loads((out / "report.json").read_text(encoding="utf-8"))
    assert report["media_kind"] == "silent"
    assert report["shorts"][0]["hook_title"] is None
    assert report["shorts"][0]["subtitle_count"] == 0
