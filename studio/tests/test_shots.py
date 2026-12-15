"""샷 분해 테스트: 컷 찾기(하드 컷·페이드·디졸브), 다수결, 가짜 claude 라벨, 권리 기록 확인, 실제 FFmpeg 짧은 영상."""

import hashlib
import json
import subprocess
from datetime import date

import numpy as np
import pytest

from llm.claude_cli import LlmOutputError
from studio import shots

TODAY = date(2026, 12, 15)


class FakeRun:
    def __init__(self, *answers):
        self.answers, self.calls = list(answers), []

    def __call__(self, command, **kwargs):
        self.calls.append((command, kwargs))
        text = json.dumps(self.answers.pop(0), ensure_ascii=False)
        out = json.dumps({"type": "result", "subtype": "success", "is_error": False, "result": text})
        return subprocess.CompletedProcess(command, 0, stdout=out, stderr="")


@pytest.fixture(autouse=True)
def login(monkeypatch):
    monkeypatch.delenv("CUTPICK_LLM_AUTH", raising=False)


def arrays(n=100):
    return np.full(n, 200.0), np.full(n, 2.0), np.zeros(n)  # 밝기, 화소 차이, 히스토그램 차이


def test_hard_cut_is_single_spike():
    bright, motion, span = arrays()
    motion[30] = 60.0
    assert shots.detect(bright, motion, span) == [3.0]


def test_camera_move_is_not_cut():
    bright, motion, span = arrays()
    motion[20:40] = 25.0  # 이어지는 큰 차이(빠른 이동)는 앞뒤보다 튀지 않는다
    motion[30] = 40.0
    assert shots.detect(bright, motion, span) == []


def test_fade_through_black_cuts_after_darkest():
    bright, motion, span = arrays()
    bright[40:46] = [30, 15, 0, 0, 10, 25]
    span[38:50] = 0.9  # 페이드 동안 히스토그램도 바뀌지만 디졸브로 세지 않는다
    assert shots.detect(bright, motion, span) == [4.4]


def test_fade_at_start_or_end_is_not_cut():
    bright, motion, span = arrays()
    bright[:5] = 0
    bright[95:] = 0
    assert shots.detect(bright, motion, span) == []


def test_dissolve_cut_at_middle():
    bright, motion, span = arrays()
    span[50:57] = 0.6
    assert shots.detect(bright, motion, span) == [5.3]
    span[50:57] = 0.29
    assert shots.detect(bright, motion, span) == []


def test_close_cuts_keep_hard_cut():
    bright, motion, span = arrays()
    motion[30] = 60.0
    span[28:34] = 0.6
    assert shots.detect(bright, motion, span) == [3.0]


def test_split():
    assert shots.split([2.0, 5.5], 8.0) == [{"n": 1, "start": 0.0, "end": 2.0, "seconds": 2.0},
                                            {"n": 2, "start": 2.0, "end": 5.5, "seconds": 3.5},
                                            {"n": 3, "start": 5.5, "end": 8.0, "seconds": 2.5}]


def test_vote_majority_and_minority():
    gold, judge = shots.vote({"A": [1.0, 5.0, 9.0], "B": [1.1, 5.2], "C": [0.9, 7.0]})
    assert gold == [1.0, 5.1]  # 7.0(1명)과 9.0(1명)은 버린다
    assert judge == []


def test_vote_all_different_goes_to_judge():
    gold, judge = shots.vote({"A": [3.0], "B": [3.3], "C": [2.7]}, event=0.7)
    assert gold == [] and judge == [[2.7, 3.0, 3.3]]


def answer(n, **kw):
    return {"shots": [{"n": k, "camera": "static", "beat": "hook" if k == 1 else "demo",
                       "slots": {"character": False, "product": True, "background": False}} | kw for k in range(1, n + 1)]}


SHOTS = shots.split([2.0], 4.0)


def fake_grab(src, t):
    return b"jpeg"


def test_label_sends_three_frames_per_shot(tmp_path):
    run = FakeRun(answer(2))
    labels = shots.label(tmp_path / "v.mp4", SHOTS, run=run, grab=fake_grab)
    assert [x.camera for x in labels] == ["static", "static"]
    message = json.loads(run.calls[0][1]["input"])
    images = [c for c in message["message"]["content"] if c["type"] == "image"]
    assert len(images) == 6


def test_label_retries_once_then_fails(tmp_path):
    run = FakeRun(answer(1), answer(2, camera="zoom"))  # 샷 수가 다르고, 다시 물어도 없는 카메라 값
    with pytest.raises(LlmOutputError):
        shots.label(tmp_path / "v.mp4", SHOTS, run=run, grab=fake_grab)
    assert len(run.calls) == 2


def test_label_rejects_unknown_beat(tmp_path):
    with pytest.raises(LlmOutputError):
        shots.label(tmp_path / "v.mp4", SHOTS, run=FakeRun(answer(2, beat="ending"), answer(2, beat="ending")),
                    grab=fake_grab)


def record(path, **kw):
    sha = hashlib.sha256(path.read_bytes()).hexdigest()
    return {"id": "ref-x", "kind": "reference_video", "source": "시험", "license": "own", "recorded_at": "2026-12-15",
            "sha256": sha} | kw


def test_rights_record_required(tmp_path):
    video = tmp_path / "v.mp4"
    video.write_bytes(b"video")
    assert shots.rights_record("ref-x", video, TODAY, [record(video)])["id"] == "ref-x"
    with pytest.raises(SystemExit, match="기록이 없다"):
        shots.rights_record("ref-y", video, TODAY, [record(video)])
    with pytest.raises(SystemExit, match="동의"):
        shots.rights_record("ref-x", video, TODAY, [record(video, contains_person=True)])
    with pytest.raises(SystemExit, match="sha256"):
        shots.rights_record("ref-x", video, TODAY, [record(video, sha256="0" * 64)])


def test_real_video_hard_cut_and_dissolve(tmp_path):
    """빨강 2초 → 하드 컷 → 노랑 2초 → 1초 디졸브 → 하늘색 2초(파랑·초록은 회색 밝기가 낮아 검은 화면으로 본다). 디졸브 가운데는 4.5초 부근."""
    video = tmp_path / "v.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=red:s=64x36:r=25:d=2", "-f", "lavfi",
                    "-i", "color=yellow:s=64x36:r=25:d=3", "-f", "lavfi", "-i", "color=cyan:s=64x36:r=25:d=3",
                    "-filter_complex", "[1][2]xfade=transition=fade:duration=1:offset=2[bg];[0][bg]concat=n=2:v=1[v]",
                    "-map", "[v]", "-pix_fmt", "yuv420p", str(video)], check=True)
    result = shots.analyze(video, "ref-x", labels=False)
    assert len(result["cuts"]) == 2
    assert abs(result["cuts"][0] - 2.0) <= 0.1
    assert abs(result["cuts"][1] - 4.5) <= 0.3
    assert [s["n"] for s in result["shots"]] == [1, 2, 3]
