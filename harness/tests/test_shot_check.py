"""shot_check 테스트: 통과하는 정답·결과·행렬과, 컷이 어긋난 결과·없는 결과·권리 없음·중복·고르지 않은 행렬로 실패."""

import json
from datetime import date

import pytest

from harness.checks import shot_check
from studio.matrix import sample

TODAY = date(2026, 12, 15)
GOLD = {"ref-a": [2.0, 5.0, 9.0], "ref-b": [1.5, 4.0], "ref-c": [3.0, 6.0, 7.5, 12.0]}
CANDIDATES = {"character": ["c1", "c2"], "product": ["p1", "p2", "p3"], "background": ["b1", "b2"]}


def records(*ids):
    return [{"id": i, "kind": "reference_video", "source": "시험", "license": "own", "recorded_at": "2026-12-15"}
            for i in ids]


@pytest.fixture
def folders(tmp_path):
    gold, found = tmp_path / "gold", tmp_path / "shots"
    gold.mkdir()
    found.mkdir()
    for ref, cuts in GOLD.items():
        (gold / f"{ref}.gold.json").write_text(json.dumps({"reference_id": ref, "tolerance": 0.2, "cuts": cuts}))
        (found / f"{ref}.json").write_text(json.dumps({"reference_id": ref, "cuts": [c + 0.2 for c in cuts]}))
    return gold, found


def good_matrix():
    return {"candidates": CANDIDATES, "rows": sample(CANDIDATES, 8)}


def run(folders, matrix=None, recs=None):
    return shot_check.check(*folders, matrix or good_matrix(), TODAY,
                            records=records(*GOLD) if recs is None else recs)


def test_passes(folders):
    result = run(folders)
    assert result["passed"], result
    assert result["metrics"]["shot_split_f1"]["value"] == 1.0


def test_match_f1_tolerance_and_one_to_one():
    assert shot_check.match_f1([1.0], [1.2]) == (1.0, 1)
    assert shot_check.match_f1([1.0], [1.3]) == (0.0, 0)
    assert shot_check.match_f1([1.0], [0.9, 1.1]) == (2 / 3, 1)  # 정답 하나에 두 컷이면 하나는 틀린 컷
    assert shot_check.match_f1([], []) == (1.0, 0)


def test_shifted_cuts_fail(folders):
    gold, found = folders
    for ref, cuts in GOLD.items():
        (found / f"{ref}.json").write_text(json.dumps({"reference_id": ref, "cuts": [c + 0.3 for c in cuts]}))
    result = run(folders)
    assert "shot_split_f1" in result["failed"]
    assert result["metrics"]["shot_split_f1"]["value"] == 0.0


def test_extra_and_missing_cuts_lower_f1(folders):
    gold, found = folders
    (found / "ref-a.json").write_text(json.dumps({"reference_id": "ref-a", "cuts": [2.0, 3.0, 4.0, 6.0, 8.0]}))
    (found / "ref-b.json").write_text(json.dumps({"reference_id": "ref-b", "cuts": []}))
    result = run(folders)
    assert "shot_split_f1" in result["failed"]
    assert result["refs"][0]["f1"] == 0.25 and result["refs"][1]["f1"] == 0.0


def test_missing_result_fails(folders):
    (folders[1] / "ref-c.json").unlink()
    result = run(folders)
    assert "shot_split_f1" in result["failed"]
    assert "샷 결과 없음" in result["problems"]["ref-c"]


def test_too_few_refs_fail(folders):
    (folders[0] / "ref-c.gold.json").unlink()
    result = run(folders)
    assert "shot_split_f1" in result["failed"]
    assert result["problems"]["refs"]


def test_rights_missing_or_broken_fail(folders):
    result = run(folders, recs=records("ref-a", "ref-b"))
    assert "rights_manifest" in result["failed"] and result["problems"]["ref-c"] == ["권리 기록 없음"]
    broken = records(*GOLD)
    broken[0] |= {"contains_person": True}
    assert "rights_manifest" in run(folders, recs=broken)["failed"]


def test_duplicate_rows_fail(folders):
    m = good_matrix()
    m["rows"].append(dict(m["rows"][0]))
    result = run(folders, matrix=m)
    assert "matrix_unique" in result["failed"]
    assert result["metrics"]["matrix_unique"]["value"] == round(8 / 9, 4)


def test_uneven_rows_fail(folders):
    rows = [{"character": "c1", "product": p, "background": b} for p in ("p1", "p2", "p3") for b in ("b1", "b2")]
    result = run(folders, matrix={"candidates": CANDIDATES, "rows": rows})
    assert result["failed"] == ["matrix_even"]


def test_too_many_candidates_fail(folders):
    cand = CANDIDATES | {"character": ["c1", "c2", "c3", "c4"]}
    rows = [{"character": c, "product": "p1", "background": "b1"} for c in cand["character"]]
    result = run(folders, matrix={"candidates": cand, "rows": rows})
    assert "matrix_even" in result["failed"]


def test_cli_exit_code(folders, tmp_path, monkeypatch):
    monkeypatch.setattr(shot_check, "load_manifest", lambda: records(*GOLD))
    m = tmp_path / "m.json"
    m.write_text(json.dumps(good_matrix()))
    assert shot_check.main([str(folders[0]), str(folders[1]), str(m)], today=TODAY) == 0
    m.write_text(json.dumps({"candidates": CANDIDATES, "rows": []}))
    assert shot_check.main([str(folders[0]), str(folders[1]), str(m)], today=TODAY) == 1
