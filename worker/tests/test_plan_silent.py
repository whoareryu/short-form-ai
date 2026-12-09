"""무음 영상 plan 테스트(docs/design/worker-silent-plan.md 3장). 실제 ffmpeg로 만든 합성 영상을 쓰고 LLM은 부르지 않는다."""

import shutil
import subprocess

import pytest

from runner.handlers.plan import handle_plan
from runner.jobs import Context, Job

pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg 없음")

MOVING = (15.0, 115.0)  # 합성 영상에서 움직이는 구간(3초마다 화면이 뒤집혀 장면이 바뀐다)


@pytest.fixture
def mixed_video(tmp_path):
    """정지 화면 15초 + 움직이는 화면 100초 + 검은 화면 15초 + 정지 화면 10초(총 140초, 160x90, 소리 없음)."""
    out = tmp_path / "mixed.mp4"
    parts = ["smptebars=size=160x90:rate=10:duration=15", "testsrc2=size=160x90:rate=10:duration=100",
             "color=c=black:size=160x90:rate=10:duration=15", "smptebars=size=160x90:rate=10:duration=10"]
    cmd = ["ffmpeg", "-v", "error", "-y"]
    for p in parts:
        cmd += ["-f", "lavfi", "-i", p]
    graph = ("[1]negate=enable='lt(mod(t,6),3)'[m];[0]format=yuv420p,setsar=1[a];[m]format=yuv420p,setsar=1[b];"
             "[2]format=yuv420p,setsar=1[c];[3]format=yuv420p,setsar=1[d];[a][b][c][d]concat=n=4:v=1:a=0[v]")
    cmd += ["-filter_complex", graph, "-map", "[v]", "-c:v", "libx264", "-preset", "ultrafast", "-threads", "2",
            str(out)]
    subprocess.run(cmd, check=True, capture_output=True)
    return out


def no_llm(command, **kwargs):
    raise AssertionError("무음 plan은 LLM을 부르지 않는다")


def run_plan(payload, video):
    j = Job("j1", "p1", "plan", 1, payload, source_url=video.as_uri())
    urls = lambda put, get: {"put": {}, "get": {n: (video.parent / "none" / n).as_uri() for n in get}}  # noqa: E731
    return handle_plan(j, Context(j, urls), run=no_llm)


def assert_valid(short):
    cuts = short["edl"]["cuts"]
    assert short["end"] - short["start"] <= 60
    assert cuts[0]["start"] == short["start"] and cuts[-1]["end"] == short["end"]
    assert all(c["start"] < c["end"] for c in cuts)
    assert all(a["end"] <= b["start"] for a, b in zip(cuts, cuts[1:]))  # 시간순, 겹치지 않음
    assert short["edl"]["subtitles"] == []
    assert short["edl"].get("hook_title") is None


def test_silent_video_picks_moving_scenes(mixed_video):
    payload = {"media_kind": "silent", "transcript": [],
               "end_card": {"channel_name": "여행일기", "video_url": None}}
    shorts = run_plan(payload, mixed_video)["shorts"]

    assert [s["short_id"] for s in shorts] == ["short-1", "short-2"]
    assert [s["title"] for s in shorts] == ["장면 모음 1", "장면 모음 2"]
    for short in shorts:
        assert_valid(short)
        assert short["style"] == "highlight"
        assert short["edl"]["end_card"] == "여행일기에서 전체 영상 보기"
        cuts = short["edl"]["cuts"]
        assert len(cuts) > 1
        assert sum(c["end"] - c["start"] for c in cuts) >= 15
        # 정지 화면·검은 화면은 빠지고 움직이는 구간만 쓴다
        assert all(MOVING[0] <= c["start"] and c["end"] <= MOVING[1] for c in cuts)
    first, second = (s["edl"]["cuts"] for s in shorts)
    assert first[-1]["end"] <= second[0]["start"] or second[-1]["end"] <= first[0]["start"]  # 두 숏폼이 겹치지 않음


def test_short_silent_video_makes_one_short(make_video):
    (short,) = run_plan({"media_kind": "silent", "transcript": []}, make_video(20, audio=None, size="160x90"))["shorts"]
    assert_valid(short)
    assert short["end"] <= 20


@pytest.mark.parametrize("transcript", [[], [{"segment_id": "s0", "start": 0, "end": 1, "text": "  "}]])
def test_speech_without_sentences_falls_back_to_silent_plan(make_video, transcript):
    result = run_plan({"media_kind": "speech", "transcript": transcript}, make_video(20, size="160x90"))
    (short,) = result["shorts"]
    assert_valid(short)
    assert short["title"] == "장면 모음 1"


def test_sparse_sentences_fall_back_to_silent_plan(make_video):
    # 60초 영상에 문장 합 6초(10%): 음악·주변 소리에서 남은 조각으로 보고 LLM 없이 무음 방식
    transcript = [{"segment_id": "s0", "start": 20.0, "end": 23.0, "text": "1.0"},
                  {"segment_id": "s1", "start": 40.0, "end": 43.0, "text": "아멘"}]
    shorts = run_plan({"media_kind": "speech", "transcript": transcript}, make_video(60, size="160x90"))["shorts"]
    assert shorts and all(s["title"].startswith("장면 모음") for s in shorts)
    for short in shorts:
        assert_valid(short)
