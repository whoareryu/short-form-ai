"""무음 영상 plan 테스트(docs/design/worker-silent-plan.md 3장). 실제 ffmpeg로 만든 합성 영상과 가짜 Claude를 쓴다."""

import base64
import json
import re
import shutil
import subprocess

import numpy as np
import pytest

from plan.silent import MAX_CANDIDATES, SAMPLE_FPS, candidates
from runner.handlers.plan import handle_plan
from runner.jobs import Context, Job, Retryable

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
    raise AssertionError("짧은 무음 영상은 LLM을 부르지 않는다")


class FakeClaude:
    """stream-json으로 받은 장면 번호 글귀·이미지를 기록하고, pick(장면 수)이 정한 번호를 답한다."""

    def __init__(self, pick, returncode=0):
        self.pick = pick
        self.returncode = returncode
        self.labels = []  # [(번호, 원본 초, 길이)]
        self.images = []

    def __call__(self, command, **kwargs):
        assert command[command.index("--tools") + 1] == ""
        blocks = json.loads(kwargs["input"])["message"]["content"]
        for b in blocks:
            if b["type"] == "text" and (m := re.fullmatch(r"장면 (\d+): 원본 (\d+):(\d\d), ([\d.]+)초", b["text"])):
                self.labels.append((int(m[1]), int(m[2]) * 60 + int(m[3]), float(m[4])))
            elif b["type"] == "image":
                self.images.append(base64.b64decode(b["source"]["data"]))
        answer = json.dumps(self.pick(len(self.labels)))
        stdout = json.dumps({"type": "result", "subtype": "success", "is_error": False, "result": answer})
        return subprocess.CompletedProcess(command, self.returncode, stdout=stdout + "\n", stderr="")


def run_plan(payload, video, run=no_llm):
    j = Job("j1", "p1", "plan", 1, payload, source_url=video.as_uri())
    urls = lambda put, get: {"put": {}, "get": {n: (video.parent / "none" / n).as_uri() for n in get}}  # noqa: E731
    return handle_plan(j, Context(j, urls), run=run)


def output_length(short):
    return sum(c["end"] - c["start"] for c in short["edl"]["cuts"])


def assert_valid(short):
    cuts = short["edl"]["cuts"]
    assert output_length(short) <= 60
    assert cuts[0]["start"] == short["start"] and cuts[-1]["end"] == short["end"]
    assert all(c["start"] < c["end"] for c in cuts)
    assert all(a["end"] <= b["start"] for a, b in zip(cuts, cuts[1:]))  # 시간순, 겹치지 않음
    assert short["edl"]["subtitles"] == []
    assert short["edl"].get("hook_title") is None


def test_claude_sees_scene_frames_and_picked_scenes_become_cuts(mixed_video):
    # 숏폼 1: 마지막·둘째·넷째·…(순서 섞음), 숏폼 2: 홀수 번호 일부
    def pick(n):
        return {"shorts": [{"scenes": [n, 2, 4, 6, 8, 10, 12], "reason": "강한 장면으로 연다"},
                           {"scenes": [1, 3, 5, 7, 9, 11, 13], "reason": "다른 대목"}]}
    claude = FakeClaude(pick)
    payload = {"media_kind": "silent", "transcript": [],
               "end_card": {"channel_name": "여행일기", "video_url": None}}
    shorts = run_plan(payload, mixed_video, claude)["shorts"]

    # 후보: 움직이는 구간 안의 장면만, 번호마다 JPEG 대표 프레임 하나
    n = len(claude.labels)
    assert 13 < n <= MAX_CANDIDATES
    assert [label[0] for label in claude.labels] == list(range(1, n + 1))
    assert len(claude.images) == n and all(img[:2] == b"\xff\xd8" for img in claude.images)
    assert all(MOVING[0] <= at and at + sec <= MOVING[1] for _, at, sec in claude.labels)
    assert all(2 <= sec <= 3 for _, _, sec in claude.labels)

    assert [s["short_id"] for s in shorts] == ["short-1", "short-2"]
    assert [s["title"] for s in shorts] == ["장면 모음 1", "장면 모음 2"]
    for short in shorts:
        assert_valid(short)
        assert short["style"] == "highlight"
        assert short["edl"]["end_card"] == "여행일기에서 전체 영상 보기"
    # 고른 번호가 그 장면의 컷이 되고, 숏폼 안에서는 시간순이다
    first = shorts[0]["edl"]["cuts"]
    want = sorted([n, 2, 4, 6, 8, 10, 12])
    assert [int(c["start"]) for c in first] == [claude.labels[i - 1][1] for i in want]
    assert [round(c["end"] - c["start"], 1) for c in first] == [claude.labels[i - 1][2] for i in want]
    assert 15 <= output_length(shorts[0]) <= 40


def test_claude_run_failure_is_retryable(mixed_video):
    claude = FakeClaude(lambda n: {"shorts": []}, returncode=1)
    with pytest.raises(Retryable):
        run_plan({"media_kind": "silent", "transcript": []}, mixed_video, claude)


def samples(parts):
    """[(초, 밝기, 움직임)] 구간을 이어 표본 배열로. 구간 사이는 장면 바뀜(차이 100)이다."""
    bright, motion = [], []
    for seconds, b, m in parts:
        k = int(seconds * SAMPLE_FPS)
        bright += [b] * k
        motion += [100.0 if motion else 0.0] + [m] * (k - 1)
    return np.array(bright, float), np.array(motion)


def test_candidates_skip_dark_still_and_short_scenes():
    # 어두운 장면, 멈춘 장면, 1.5초 장면은 빠진다
    bright, motion = samples([(3, 100, 5), (10, 100, 5), (10, 30, 5), (10, 100, 0.05), (1.5, 100, 5),
                              (10, 100, 0.3), (55.5, 100, 5)])
    cuts = candidates(bright, motion)
    assert cuts
    for start, end in cuts:
        assert 2 <= end - start <= 3
        assert not 13 <= start < 34.5  # 어두운·멈춘·짧은 장면에 걸치지 않음
    assert any(34.5 <= s < 44.5 for s, _ in cuts)  # 삼각대 풍경처럼 움직임이 적은(0.3) 장면은 남는다


def test_candidates_keep_opening_and_ending_scenes():
    # 처음·끝을 일률로 빼지 않는다: 영상 끝 절정(일출 같은) 장면도 후보다. 제목·아웃트로 카드는 Claude가 뺀다
    bright, motion = samples([(3, 100, 5)] + [(10, 100, 5)] * 9 + [(4, 100, 5)])
    cuts = candidates(bright, motion)
    assert cuts[0][0] < 3
    assert cuts[-1][1] > 93


def test_candidates_keep_dark_scene_with_bright_spot_after_fade():
    # 밝은 장면이 검은 화면으로 사라졌다가 모닥불(어둡지만 밝은 곳이 있는 화면)로 이어진다. 어두운 화면 사이 차이가 작아
    # 장면 바뀜으로 잡히지 않아도 검은 화면에서 장면을 나눠 모닥불이 따로 후보 컷이 된다
    bright = np.array([200.0] * 6 + [0.0] + [150.0] * 5 + [100.0] * 68)  # 표본마다 밝은 곳(상위 1%) 밝기
    motion = np.array([0.0] + [5.0] * 5 + [20.0] + [8.0] * 5 + [100.0] + [5.0] * 67)
    cuts = candidates(bright, motion)
    assert (0.0, 2.5) in cuts  # 사라지기 전 장면
    assert (3.5, 5.5) in cuts  # 모닥불


def test_candidates_cut_avoids_fade_out():
    # 삼각대 풍경(움직임 0.5)이 끝 2초에 검게 사라진다. 페이드는 화면 전체 밝기가 바뀌어 움직임이 커 보이지만
    # 그 차이는 거의 다 밝기 변화다. 컷은 페이드에 걸치지 않는다
    bright, motion = samples([(3, 100, 5), (10, 100, 0.5), (87, 100, 5)])
    shift = np.zeros_like(motion)
    fade = slice(22, 26)  # 11~12.5초
    motion[fade] = shift[fade] = 15.0
    cuts = [c for c in candidates(bright, motion, shift) if 3 <= c[0] < 13]
    assert cuts
    assert all(end <= 11 for _, end in cuts)


def test_candidates_flicker_is_not_fade():
    # 모닥불 일렁임처럼 밝기 변화가 움직임의 일부(0.8)면 페이드가 아니라 컷에 쓸 수 있다
    bright, motion = samples([(3, 100, 5), (10, 100, 0.5), (87, 100, 5)])
    shift = np.zeros_like(motion)
    flicker = slice(16, 26)  # 8~12.5초
    motion[flicker], shift[flicker] = 10.0, 8.0
    cuts = [c for c in candidates(bright, motion, shift) if 3 <= c[0] < 13]
    assert any(8 <= start and end <= 12.5 for start, end in cuts)  # 페이드로 보면 이 구간에는 컷이 없다


def test_candidates_split_long_scenes_and_cap_count():
    # 긴 장면 하나뿐이면 나눠서 여러 후보를 만든다
    bright, motion = samples([(120, 100, 5)])
    assert 10 <= len(candidates(bright, motion)) <= MAX_CANDIDATES
    # 장면이 많으면 시간에 고르게 MAX_CANDIDATES개
    bright, motion = samples([(4, 100, 5)] * 100)
    cuts = candidates(bright, motion)
    assert len(cuts) == MAX_CANDIDATES
    assert cuts[0][0] < 30 and cuts[-1][0] > 360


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
    # 60초 영상에 문장 합 6초(10%): 음악·주변 소리에서 남은 조각으로 보고 말 판정 없이 무음 방식(장면 고르기만 묻는다)
    transcript = [{"segment_id": "s0", "start": 20.0, "end": 23.0, "text": "1.0"},
                  {"segment_id": "s1", "start": 40.0, "end": 43.0, "text": "아멘"}]
    claude = FakeClaude(lambda n: {"shorts": [{"scenes": list(range(1, n + 1))[:6], "reason": "r"}]})
    shorts = run_plan({"media_kind": "speech", "transcript": transcript}, make_video(60, size="160x90"),
                      claude)["shorts"]
    assert claude.images
    assert len(shorts) == 1 and shorts[0]["title"] == "장면 모음 1"
    for short in shorts:
        assert_valid(short)
