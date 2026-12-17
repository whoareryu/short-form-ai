"""평가 하네스(harness/tools/evalkit) 테스트. 답을 아는 작은 합성 입력으로 지표를 확인한다."""

import json
from pathlib import Path

import pytest

from harness.tools.evalkit import candidates as cand
from harness.tools.evalkit import evaluate as ev
from harness.tools.evalkit import metrics as m
from harness.tools.evalkit.review import mark_reviewed


def track(tid, pid, box, t0, t1, fps=5, near=None):
    n = int(round((t1 - t0) * fps)) + 1
    doc = {"track_id": tid, "person_id": pid, "boxes": [[round(t0 + k / fps, 4), *box] for k in range(n)]}
    if near:
        doc["near_person_id"] = near
    return doc


def faces_doc(*tracks):
    return {"version": 1, "sample_fps": 5, "tracks": list(tracks)}


A_BOX = [0.1, 0.1, 0.1, 0.2]  # 1920x1080에서 192x216px
B_BOX = [0.6, 0.1, 0.1, 0.2]
SMALL = [0.4, 0.6, 0.01, 0.02]  # 19x21px: 40px 미만


# --- 문자 오류율 ---

def test_cer_known_answers():
    assert m.cer_counts("안녕하세요", "안녕하세요") == (0, 5)
    assert m.cer_counts("안녕하세요", "안녕하세오") == (1, 5)  # 바꿈 1
    assert m.cer_counts("안녕 하세요.", "안녕하세요") == (0, 5)  # 공백·문장부호는 빼고 센다
    assert m.cer_counts("가나다라", "가다라마") == (2, 4)  # 지움 1 + 더함 1
    assert m.cer_counts("가나", "") == (2, 2)


def test_invented_sentence_in_silence():
    segs = [{"start": 0.0, "end": 2.0, "text": "말"}, {"start": 10.0, "end": 12.0, "text": "구독 눌러 주세요"},
            {"start": 19.0, "end": 21.0, "text": "반쯤 무음"}]
    silences = [[5.0, 13.0], [20.0, 25.0]]
    assert [s["text"] for s in m.invented(segs, silences)] == ["구독 눌러 주세요"]  # 반쯤(50%)은 넘지 않는다


def test_sync_offsets():
    ref = [{"start": 1.0, "end": 3.0}, {"start": 5.0, "end": 6.0}, {"start": 30.0, "end": 31.0}]
    hyp = [{"start": 1.1, "end": 2.75}, {"start": 4.9, "end": 6.0}]
    out = m.sync_offsets(ref, hyp)
    assert out[0] == pytest.approx(0.25) and out[1] == pytest.approx(0.1) and out[2] is None


def test_sync_exactly_200ms_passes():
    # 1.2 - 1.0 = 0.20000000000000018: 밀리초로 반올림해 딱 200ms는 기준 안이다
    off = m.sync_offsets([{"start": 1.0, "end": 2.0}], [{"start": 1.2, "end": 2.2}])
    assert off == [0.2] and off[0] <= m.THRESHOLDS["sync_seconds"]
    assert m.sync_offsets([{"start": 1.0, "end": 2.0}], [{"start": 1.201, "end": 2.0}])[0] > m.THRESHOLDS["sync_seconds"]


# --- 얼굴 블러 ---

def blur_label(frames, protagonists=("A",), pids=("p1",)):
    return {"protagonists": list(protagonists), "protagonist_person_ids": list(pids), "frames": frames}


def test_blur_counts_with_render_timeline():
    # A(주인공 p1)는 흐리지 않고, B(p2)는 0~3초에만 트랙이 있다. 4~8초 B는 검출기가 놓쳐 노출된다.
    doc = faces_doc(track("t1", "p1", A_BOX, 0, 8), track("t2", "p2", B_BOX, 0, 3))
    frames = [{"t": float(t), "faces": [{"id": "A", "box": A_BOX}, {"id": "B", "box": B_BOX},
                                        {"id": "C", "box": SMALL}]} for t in range(9)]
    s = m.blur_stats(blur_label(frames), doc, 1920, 1080)
    assert s["faces"] == 9  # 40px 미만 C는 세지 않는다
    assert s["blurred"] == 4  # 0,1,2,3초(3.3초까지 HOLD)
    assert s["prot_frames"] == 9 and s["prot_overblur"] == 0
    assert s["max_exposed_run"] == 5  # 4~8초


def test_protagonist_overblur_when_not_picked():
    doc = faces_doc(track("t1", "p1", A_BOX, 0, 4))
    frames = [{"t": float(t), "faces": [{"id": "A", "box": A_BOX}]} for t in range(5)]
    s = m.blur_stats(blur_label(frames, pids=()), doc, 1920, 1080)  # 사용자가 주인공을 고르지 않음
    assert s["prot_overblur"] == 5 and s["prot_frames"] == 5


def test_exposed_run_breaks_on_frame_gap():
    frames = [{"t": float(t), "faces": [{"id": "B", "box": B_BOX}]} for t in (0, 1, 2, 5, 6)]
    assert m.blur_stats(blur_label(frames, (), ()), faces_doc(), 1920, 1080)["max_exposed_run"] == 3


# --- 인물 군집 ---

def test_cluster_purity_and_protagonist_split():
    # p1에 A 4장 + B 1장(잘못 묶임), A의 다른 트랙이 p3로 따로 묶였다
    doc = faces_doc(track("t1", "p1", A_BOX, 0, 3), track("t2", "p1", B_BOX, 4, 4),
                    track("t3", "p2", B_BOX, 0, 3), track("t4", "p3", A_BOX, 5, 5), track("t5", None, SMALL, 0, 5))
    frames = [{"t": float(t), "faces": [{"id": "A", "box": A_BOX}, {"id": "B", "box": B_BOX}]} for t in range(4)]
    frames += [{"t": 4.0, "faces": [{"id": "B", "box": B_BOX}]}, {"t": 5.0, "faces": [{"id": "A", "box": A_BOX}]}]
    c = m.cluster_stats(blur_label(frames), doc)
    assert c["matched"] == 10
    assert c["pure"] == 9  # p1: A4 B1 → 4, p2: B4 → 4, p3: A1 → 1
    assert c["protagonist_one"] is False  # A가 p1·p3 두 군집
    assert (c["persons"], c["people"]) == (3, 2)


def test_iou_and_cover():
    assert m.iou((0, 0, 1, 1), (0, 0, 1, 1)) == 1.0
    assert m.iou((0, 0, 1, 1), (0.5, 0, 1, 1)) == pytest.approx(1 / 3)
    assert m.covered((0, 0, 1, 1), [(0.5, 0, 1, 1)])  # 절반 덮음
    assert not m.covered((0, 0, 1, 1), [(0.6, 0, 1, 1)])


# --- 분위기·분할·성능 ---

def test_report_mood():
    assert m.report_mood({"shorts": [{"style": "full_subtitle", "subtitle_count": 3}]}) == "serious"
    assert m.report_mood({"shorts": [{"style": "highlight", "subtitle_count": 3}]}) == "fun"
    assert m.report_mood({"shorts": [{"style": "highlight", "subtitle_count": 0}]}) is None


def test_cut_on_sentence():
    segs = [{"start": 0.0, "end": 2.5}, {"start": 3.0, "end": 6.0}]
    cuts = [{"start": 0.0, "end": 6.0}, {"start": 3.0, "end": 5.0}, {"start": 3.0004, "end": 2.5}]
    assert m.cut_on_sentence(cuts, segs) == [True, False, True]


def test_perf_target_is_ten_minute_1080p():
    assert m.perf_target({"duration": 600.0, "width": 1920, "height": 1080})
    assert m.perf_target({"duration": 545.0, "width": 1080, "height": 1920})  # 세로 1080p
    assert not m.perf_target({"duration": 30.0, "width": 1920, "height": 1080})  # 30초 클립
    assert not m.perf_target({"duration": 600.0, "width": 1280, "height": 720})
    assert not m.perf_target({"duration": None, "width": None, "height": None})


def test_max_vram():
    assert m.max_vram("1261\n3811\n2000 MiB\n") == 3811
    assert m.max_vram("") is None


# --- 명령 전체 ---

def write(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def make_outputs(root: Path, clip: str, *, style="full_subtitle", stage=(10, 5, 3, 20)) -> Path:
    out = root / clip
    segs = [{"segment_id": "s0", "start": 0.0, "end": 3.0, "text": "안녕하세요", "words": []},
            {"segment_id": "s1", "start": 3.5, "end": 6.0, "text": "반갑습니다", "words": []}]
    write(out / "artifacts" / "analysis" / "stt.json", {"segments": segs})
    write(out / "artifacts" / "analysis" / "faces.json",
          faces_doc(track("t1", "p1", A_BOX, 0, 6), track("t2", "p2", B_BOX, 0, 6)))
    write(out / "artifacts" / "edl" / "short-1.json", {"version": 1, "cuts": [{"start": 0.0, "end": 6.0}]})
    write(out / "report.json", {"video": str(root / "없음.mp4"), "media_kind": "speech",
                                "shorts": [{"short_id": "short-1", "style": style, "subtitle_count": 2}],
                                "stage_seconds": dict(zip(ev.STAGES, stage))})
    return out


def confirm(label: dict) -> dict:
    label.update(width=1920, height=1080)
    label["faces"].update(confirmed=True, protagonists=["p1"], protagonist_person_ids=["p1"])
    label["stt"].update(confirmed=True, audio="clean")
    label["mood"].update(confirmed=True, value="serious")
    label["split"].update(confirmed=True, scores={"short-1": 4})
    return mark_reviewed(label, list(ev.SECTIONS))  # 사람이 검수 화면에서 저장한 것과 같다


def test_candidates_then_evaluate(tmp_path, capsys):
    outputs, labels = tmp_path / "outputs", tmp_path / "labels"
    make_outputs(outputs, "c01")
    (outputs / "c01" / "vram.log").write_text("1200\n3500\n", encoding="utf-8")
    assert cand.main([str(outputs), str(labels)]) == 0
    label = json.loads((labels / "c01.json").read_text(encoding="utf-8"))
    assert label["width"] is None  # 원본 파일이 없으면 사람이 채운다
    assert len(label["faces"]["frames"]) == 7  # 0~6초(원본 길이를 모르면 마지막 표본까지)
    assert label["faces"]["frames"][0]["faces"] == [{"id": "p1", "box": A_BOX}, {"id": "p2", "box": B_BOX}]
    assert label["stt"]["silences"] == []
    assert label["mood"]["value"] is None and label["split"]["scores"] == {"short-1": None}

    # 확정 전에는 평가에 쓰지 않는다. 판정된 기준이 하나도 없으면 빈 평가라 끝 코드 2
    assert ev.main([str(labels), str(outputs)]) == 2
    text = capsys.readouterr().out
    assert "c01.faces: 확정 안 됨" in text and "판정된 기준 없음" in text and "통과" not in text

    # 사람이 확인하고 확정하면 모두 통과
    write(labels / "c01.json", confirm(label))
    assert cand.main([str(outputs), str(labels)]) == 0  # 있는 라벨은 덮지 않는다
    assert json.loads((labels / "c01.json").read_text(encoding="utf-8"))["faces"]["confirmed"] is True
    capsys.readouterr()
    assert ev.main([str(labels), str(outputs)]) == 0
    text = capsys.readouterr().out
    assert "실패" not in text
    assert "| 분위기 | 일치율(판정 없음은 불일치) | 100.0% | ≥ 80% | 통과 | 영상 1 |" in text
    assert "| c01 | 10.0 | 5.0 | 3.0 | 20.0 | 38.0 | 3500 | 아니오 |" in text
    # 30초 클립뿐이면 성능 기준(10분 1080p)은 판정하지 않는다
    assert "| 성능 | 10분 1080p 영상 전체 처리 시간(단계 합, 가장 긴 클립) | - | ≤ 900초 | 자료 없음 | 0 |" in text
    assert "판정된 기준 없음" not in text


def test_evaluate_reports_failures(tmp_path, capsys):
    outputs, labels = tmp_path / "outputs", tmp_path / "labels"
    make_outputs(outputs, "c01", style="highlight", stage=(500, 200, 100, 200))
    cand.main([str(outputs), str(labels)])
    label = confirm(json.loads((labels / "c01.json").read_text(encoding="utf-8")))
    label["stt"]["sentences"][0]["text"] = "안녕하십니까"  # 정답과 다르게 받아씀
    label["faces"]["protagonist_person_ids"] = []  # 주인공을 고르지 않아 주인공도 흐려진다
    label["duration"] = 600.0  # 10분 1080p 영상(성능 판정 대상)
    write(labels / "c01.json", label)
    capsys.readouterr()
    assert ev.main([str(labels), str(outputs)]) == 1
    rows = {line.split(" | ")[1]: line for line in capsys.readouterr().out.splitlines() if line.startswith("| ")}
    assert "실패" in rows["CER(깨끗한 클립)"]
    assert "실패" in rows["주인공 오블러 프레임 비율"]
    assert "실패" in rows["일치율(판정 없음은 불일치)"]
    assert "실패" in rows["10분 1080p 영상 전체 처리 시간(단계 합, 가장 긴 클립)"]


def test_unfilled_confirmed_section_is_an_error(tmp_path):
    outputs, labels = tmp_path / "outputs", tmp_path / "labels"
    make_outputs(outputs, "c01")
    cand.main([str(outputs), str(labels)])
    label = json.loads((labels / "c01.json").read_text(encoding="utf-8"))
    label["mood"].update(confirmed=True, reviewed=True)  # 값을 비운 채 확정
    write(labels / "c01.json", label)
    with pytest.raises(ValueError, match="mood.value"):
        ev.load(labels, outputs)
