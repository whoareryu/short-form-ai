"""평가 라벨 초안(draft)·검수 화면(review)·검수 안 된 라벨 제외(evaluate) 테스트. 분석은 가짜, 영상은 실제 FFmpeg로 만든다."""

import json
import subprocess
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from harness.tests.test_evalkit import confirm, make_outputs, write
from harness.tools.evalkit import candidates as cand
from harness.tools.evalkit import draft
from harness.tools.evalkit import evaluate as ev
from harness.tools.evalkit import review


def all_reviewed_flags(label: dict) -> list:
    flags = [label[n]["reviewed"] for n in ev.SECTIONS if n in label]
    flags += [f["reviewed"] for f in label["faces"]["frames"]] + [s["reviewed"] for s in label["stt"]["sentences"]]
    return flags


def test_candidate_marks_every_item_unreviewed(tmp_path):
    label = cand.candidate(make_outputs(tmp_path, "c01"))
    flags = all_reviewed_flags(label)
    assert len(flags) == 4 + 7 + 2 and not any(flags)
    assert label["split"]["shorts"] == [{"short_id": "short-1", "title": None, "start": None, "end": None}]


def labels_and_outputs(tmp_path):
    outputs, labels = tmp_path / "outputs", tmp_path / "labels"
    make_outputs(outputs, "c01")
    cand.main([str(outputs), str(labels)])
    return outputs, labels, json.loads((labels / "c01.json").read_text(encoding="utf-8"))


def test_confirmed_but_unreviewed_draft_is_excluded_with_warning(tmp_path, capsys):
    outputs, labels, label = labels_and_outputs(tmp_path)
    label = confirm(label)
    for name in ev.SECTIONS:  # confirmed만 바꾸고 검수 화면을 거치지 않은 AI 초안
        label[name]["reviewed"] = False
    write(labels / "c01.json", label)
    capsys.readouterr()
    assert ev.main([str(labels), str(outputs)]) == 2  # 초안은 정답이 아니라 판정할 기준이 없다
    out = capsys.readouterr()
    assert "경고: 검수하지 않은 AI 초안 라벨이 섞여 있어 정답에서 뺐다: c01.faces, c01.stt, c01.mood, c01.split" in out.err
    assert "c01.stt: 검수 안 됨(AI 초안)" in out.out and "통과" not in out.out


def test_one_unreviewed_item_excludes_its_section(tmp_path, capsys):
    outputs, labels, label = labels_and_outputs(tmp_path)
    label = confirm(label)
    label["stt"]["sentences"][1]["reviewed"] = False  # 문장 하나라도 검수 안 됨
    del label["faces"]["frames"][0]["reviewed"]  # 표시가 없어도 검수 안 된 것
    write(labels / "c01.json", label)
    labels_ok, skipped = ev.load(labels, outputs)
    assert set(labels_ok["c01"]) & set(ev.SECTIONS) == {"mood", "split"}
    assert "c01.faces: 검수 안 됨(AI 초안)" in skipped and "c01.stt: 검수 안 됨(AI 초안)" in skipped
    assert "c01.faces, c01.stt" in capsys.readouterr().err


def test_reviewed_mood_and_split_without_report_fail(tmp_path, capsys):
    outputs, labels, label = labels_and_outputs(tmp_path)
    (outputs / "c01" / "report.json").unlink()  # draft만 돌린 분석 폴더(runner.local 산출물 없음)
    write(labels / "c01.json", confirm(label))
    capsys.readouterr()
    assert ev.main([str(labels), str(outputs)]) == 1  # 빼지 않고 실패로 센다(실패를 숨기지 않는다)
    rows = {line.split(" | ")[1]: line for line in capsys.readouterr().out.splitlines() if line.startswith("| ")}
    assert "| 0.0% |" in rows["일치율(판정 없음은 불일치)"] and "실패 | 영상 1, 산출물 없음 c01 |" in rows["일치율(판정 없음은 불일치)"]
    assert "실패 | 컷 1, 산출물 없음 c01 |" in rows["문장 경계에 맞는 컷 비율"]
    assert "통과" in rows["\"혼자 봐도 이해된다\" 3/5점 이상 비율(사람 점수)"]  # 사람 점수는 산출물 없이도 쓴다


# --- 초안 생성기 ---

def make_video(path: Path, seconds: int = 3) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc=size=320x240:rate=10:duration={seconds}",
                    "-pix_fmt", "yuv420p", str(path)], check=True)
    return path


def fake_analysis(calls):
    def run(video: Path, out: Path, sha: str) -> None:
        calls.append(video.name)
        write(out / "artifacts" / "analysis" / "faces.json",
              {"version": 1, "sample_fps": 5, "tracks": [{"track_id": "t1", "person_id": "p1",
                                                         "boxes": [[0.0, -0.05, -0.1, 0.2, 0.3],  # 화면 밖으로 나감
                                                                   [1.0, 0.1, 0.1, 0.2, 0.3]]}]})
        write(out / "artifacts" / "analysis" / "stt.json",
              {"segments": [{"segment_id": "s0", "start": 0.2, "end": 1.5, "text": "안녕하세요", "words": []}]})
        write(out / draft.DRAFT, {"video": str(video), "sha256": sha, "media_kind": "speech"})
    return run


def test_draft_from_video_folder(tmp_path):
    videos, outputs, labels = tmp_path / "videos", tmp_path / "outputs", tmp_path / "labels"
    make_video(videos / "c01.mp4")
    (videos / "notes.txt").write_text("영상 아님", encoding="utf-8")
    calls = []
    assert draft.main([str(videos), str(outputs), str(labels)], run=fake_analysis(calls)) == 0
    label = json.loads((labels / "c01.json").read_text(encoding="utf-8"))
    assert calls == ["c01.mp4"]
    assert label["video"] == "c01.mp4" and (label["width"], label["height"]) == (320, 240)
    assert label["duration"] == pytest.approx(3.0, abs=0.1)
    assert label["faces"]["frames"][1]["faces"] == [{"id": "p1", "box": [0.1, 0.1, 0.2, 0.3]}]
    assert label["faces"]["frames"][0]["faces"] == [{"id": "p1", "box": [0.0, 0.0, 0.15, 0.2]}]  # 화면 안으로 자름
    assert label["stt"]["sentences"][0]["text"] == "안녕하세요" and not any(all_reviewed_flags(label))
    assert label["split"]["scores"] == {}  # plan(LLM)은 돌리지 않는다

    # 라벨이 있으면 건너뛰고, --force여도 같은 원본의 분석 기록이 있으면 분석은 다시 돌리지 않는다
    assert draft.main([str(videos), str(outputs), str(labels), "--force"], run=fake_analysis(calls)) == 0
    assert calls == ["c01.mp4"]
    # 같은 이름의 다른 영상이면 다시 분석한다
    make_video(videos / "c01.mp4", seconds=2)
    assert draft.main([str(videos), str(outputs), str(labels), "--force"], run=fake_analysis(calls)) == 0
    assert calls == ["c01.mp4", "c01.mp4"]


def test_draft_reuses_runner_local_output_only_for_same_source(tmp_path, capsys):
    videos, outputs, labels = tmp_path / "videos", tmp_path / "outputs", tmp_path / "labels"
    video = make_video(videos / "c01.mp4")
    make_outputs(outputs, "c01")
    report = json.loads((outputs / "c01" / "report.json").read_text(encoding="utf-8"))
    write(outputs / "c01" / "report.json", {**report, "video": str(video)})
    calls = []
    assert draft.main([str(videos), str(outputs), str(labels)], run=fake_analysis(calls)) == 0
    assert calls == [] and json.loads((labels / "c01.json").read_text(encoding="utf-8"))["split"]["scores"] == {"short-1": None}

    other = make_video(tmp_path / "other.mp4", seconds=2)  # 산출물이 다른 영상의 것
    write(outputs / "c01" / "report.json", {**report, "video": str(other)})
    capsys.readouterr()
    assert draft.main([str(videos), str(outputs), str(labels), "--force"], run=fake_analysis(calls)) == 2
    assert calls == [] and "지금 영상과 다르다" in capsys.readouterr().err


def test_draft_rejects_same_clip_name(tmp_path, capsys):
    videos = tmp_path / "videos"
    make_video(videos / "c01.mp4")
    make_video(videos / "c01.mov")
    calls = []
    assert draft.main([str(videos), str(tmp_path / "o"), str(tmp_path / "l")], run=fake_analysis(calls)) == 2
    assert calls == [] and "c01" in capsys.readouterr().err


def test_draft_needs_videos(tmp_path):
    (tmp_path / "videos").mkdir()
    assert draft.main([str(tmp_path / "videos"), str(tmp_path / "o"), str(tmp_path / "l")], run=fake_analysis([])) == 2


# --- 검수 화면 ---

@pytest.fixture
def served(tmp_path):
    videos, outputs, labels = tmp_path / "videos", tmp_path / "outputs", tmp_path / "labels"
    make_video(videos / "c01.mp4")
    draft.main([str(videos), str(outputs), str(labels)], run=fake_analysis([]))
    server = review.make_server(labels, videos, 0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}", labels, outputs, videos
    server.shutdown()
    server.server_close()


def call(url, body=None, headers=None, raw=None):
    data = raw if raw is not None else json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json", **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=10) as res:
            return res.status, dict(res.headers), res.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read()


def test_review_server_pages_and_video_range(served):
    base, labels, _, videos = served
    code, headers, body = call(base + "/")
    assert code == 200 and "평가 라벨 검수" in body.decode() and "<script src" not in body.decode()  # 의존성 없는 한 파일
    assert json.loads(call(base + "/api/clips")[2]) == [
        {"clip": "c01", "sections": {"faces": False, "stt": False, "mood": False, "split": False}}]
    assert json.loads(call(base + "/api/label/c01")[2])["video"] == "c01.mp4"
    size = (videos / "c01.mp4").stat().st_size
    code, headers, body = call(base + "/video/c01", headers={"Range": "bytes=10-19"})
    assert code == 206 and headers["Content-Range"] == f"bytes 10-19/{size}" and len(body) == 10
    assert body == (videos / "c01.mp4").read_bytes()[10:20]
    assert call(base + "/video/c01")[0] == 200
    assert call(base + "/api/label/..%2Fsecret")[0] == 404
    assert call(base + "/video/%EC%97%86%EC%9D%8C")[0] == 404  # "없음"


def test_review_save_marks_only_done_sections(served, capsys):
    base, labels, outputs, _ = served
    label = json.loads(call(base + "/api/label/c01")[2])
    label["stt"]["sentences"][0]["text"] = "안녕하세요!"  # 사람이 고침
    label["faces"]["frames"][0]["faces"].append({"id": "B", "box": [0.6, 0.1, 0.1, 0.2]})  # 놓친 얼굴 추가

    # 확정할 절에 사람이 채울 값이 비면 저장하지 않는다
    code, _, body = call(base + "/api/label/c01", {"label": label, "done": ["stt"]})
    assert code == 400 and "stt.audio" in json.loads(body)["error"]
    assert not json.loads((labels / "c01.json").read_text(encoding="utf-8"))["stt"]["reviewed"]
    bad = json.loads(json.dumps(label))
    bad["faces"]["frames"][0]["faces"][0]["box"] = [0.1, 0.1, 0, 0.2]
    assert call(base + "/api/label/c01", {"label": bad, "done": []})[0] == 400

    label["stt"]["audio"] = "clean"
    code, _, body = call(base + "/api/label/c01", {"label": label, "done": ["faces", "stt"]})
    assert code == 200
    saved = json.loads((labels / "c01.json").read_text(encoding="utf-8"))
    assert saved == json.loads(body)["label"]
    assert saved["stt"]["sentences"][0]["text"] == "안녕하세요!" and saved["faces"]["frames"][0]["faces"][-1]["id"] == "B"
    assert saved["faces"]["confirmed"] and saved["stt"]["confirmed"]
    assert all(f["reviewed"] for f in saved["faces"]["frames"]) and all(s["reviewed"] for s in saved["stt"]["sentences"])
    assert not saved["mood"]["reviewed"] and not saved["mood"]["confirmed"]  # 고르지 않은 절은 그대로
    assert json.loads(call(base + "/api/clips")[2])[0]["sections"] == {"faces": True, "stt": True, "mood": False,
                                                                       "split": False}

    # 저장한 절만 평가에 쓰인다
    got, skipped = ev.load(labels, outputs)
    assert {"faces", "stt"} <= set(got["c01"]) and "mood" not in got["c01"]
    assert "c01.mood: 확정 안 됨" in skipped


def test_review_save_resets_flags_of_sections_not_done(served):
    base, labels, _, _ = served
    label = json.loads(call(base + "/api/label/c01")[2])
    for name in ev.SECTIONS:  # 클라이언트가 검수 표시를 직접 넣어 보내도
        label[name].update(confirmed=True, reviewed=True)
    label["stt"]["sentences"][0]["reviewed"] = True
    label["faces"]["frames"][0]["reviewed"] = True
    assert call(base + "/api/label/c01", {"label": label, "done": []})[0] == 200
    saved = json.loads((labels / "c01.json").read_text(encoding="utf-8"))
    assert not any(saved[n]["confirmed"] or saved[n]["reviewed"] for n in ev.SECTIONS)
    assert not saved["stt"]["sentences"][0]["reviewed"] and not saved["faces"]["frames"][0]["reviewed"]


def test_review_rejects_cross_site_and_rebinding(served):
    base, labels, _, _ = served
    port = base.rsplit(":", 1)[1]
    before = (labels / "c01.json").read_bytes()
    label = json.loads(call(base + "/api/label/c01")[2])
    body = {"label": label, "done": []}
    assert call(base + "/api/label/c01", body, {"Origin": "http://evil.example"})[0] == 403
    assert call(base + "/api/label/c01", body, {"Host": f"evil.example:{port}"})[0] == 403  # DNS 리바인딩
    assert call(base + "/api/label/c01", body, {"Host": "127.0.0.1:1"})[0] == 403
    assert call(base + "/api/label/c01", body, {"Content-Type": "text/plain"})[0] == 415  # 단순 요청(폼) 위조
    assert call(base + "/api/label/c01", headers={"Host": f"evil.example:{port}"})[0] == 403  # GET도
    assert call(base + "/video/c01", headers={"Origin": "http://evil.example"})[0] == 403
    assert (labels / "c01.json").read_bytes() == before
    # 같은 출처와 localhost는 받는다
    assert call(base + "/api/label/c01", body, {"Origin": base})[0] == 200
    assert call(base + "/api/clips", headers={"Host": f"localhost:{port}"})[0] == 200


def test_review_rejects_bad_values_and_lengths(served):
    base, labels, _, _ = served
    label = json.loads(call(base + "/api/label/c01")[2])
    for box in ([-0.01, 0.1, 0.1, 0.1], [0.95, 0.1, 0.1, 0.1], [0.1, 0.5, 0.1, 0.6]):
        bad = json.loads(json.dumps(label))
        bad["faces"]["frames"][0]["faces"][0]["box"] = box
        code, _, body = call(base + "/api/label/c01", {"label": bad, "done": []})
        assert code == 400 and "화면 안" in json.loads(body)["error"]
    bad = json.loads(json.dumps(label))
    bad["stt"]["sentences"][0]["text"] = "  "
    code, _, body = call(base + "/api/label/c01", {"label": bad, "done": []})
    assert code == 400 and "빈 문장" in json.loads(body)["error"]
    for length in ("-1", "abc"):
        assert call(base + "/api/label/c01", raw=b"{}", headers={"Content-Length": length})[0] == 400
    assert not review.CLIP.match("c01\n") and review.CLIP.match("c01")
