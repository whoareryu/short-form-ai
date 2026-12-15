"""기획 검사 테스트: 첫 시도 통과율 경계, 생성 실패, 스키마 위반, 근거 위반에서 실제로 실패하는지 본다."""

import copy
import json
from pathlib import Path

from harness.checks import plan_check as pc

POOL = ["yt:a1", "yt:a2", "yt:a3", "naver:50000004:말차"]


def plan(pid: str, attempts: int = 1, **concept) -> dict:
    return {
        "concept": {
            "id": pid, "taxonomy_version": 4, "brand": {"kind": "virtual", "name": "소소말차"},
            "product": {"name": "말차 라떼 스틱", "category": "차", "asset_ids": []},
            "target": "직장인", "angle": "아침이 덜 쓰다", "hook": "question", "format": "comparison_test",
            "cta": "search", "evidence": ["yt:a1", "yt:a2", "naver:50000004:말차"],
            "disclosure": {"ai": True, "ad": False, "affiliate": False}} | concept,
        "script": {"concept_id": pid, "prompt_ref": "plan@v1",
                   "lines": [{"beat": "hook", "text": "진짜 말차야?", "seconds": 2.0},
                             {"beat": "cta", "text": "검색해 보세요", "seconds": 2.0}]},
        "storyboard": {"concept_id": pid, "reference_id": None,
                       "shots": [{"n": 1, "beat": "hook", "seconds": 2.0, "camera": "static",
                                  "subject": {"character": None, "product": "p-001", "background": "bg-desk"},
                                  "render": "still_motion", "prompt_ref": None},
                                 {"n": 2, "beat": "cta", "seconds": 2.0, "camera": "push_in",
                                  "subject": {"character": None, "product": "p-001", "background": "bg-desk"},
                                  "render": "still_motion", "prompt_ref": None}]},
        "meta": {"prompt_ref": "plan@v1", "attempts": attempts, "created_at": "2026-12-17T10:00:00+09:00",
                 "inputs": POOL},
    }


def folder(tmp_path: Path, n: int = 20, retried: int = 0, failed: int = 0) -> Path:
    """n건 중 앞 retried건은 두 번째에 통과, 뒤 failed건은 생성 실패(파일 없음)."""
    out = tmp_path / "plans"
    out.mkdir(parents=True)
    runs = []
    for k in range(n):
        pid = f"c-20261217-50000004-{k + 1:02d}"
        if k >= n - failed:
            runs.append({"id": pid, "attempts": 2, "passed": False})
            continue
        attempts = 2 if k < retried else 1
        (out / f"{pid}.json").write_text(json.dumps(plan(pid, attempts), ensure_ascii=False))
        runs.append({"id": pid, "attempts": attempts, "passed": True})
    (out / "runs.jsonl").write_text("".join(json.dumps(r) + "\n" for r in runs))
    return out


def rewrite(out: Path, pid: str, change) -> None:
    path = out / f"{pid}.json"
    data = json.loads(path.read_text())
    change(data)
    path.write_text(json.dumps(data, ensure_ascii=False))


def test_all_first_try_passes(tmp_path):
    r = pc.evaluate(folder(tmp_path))
    assert r["passed"], r
    assert r["metrics"]["plan_schema_pass_first"]["value"] == 1.0


def test_first_pass_boundary(tmp_path):
    # 20건 중 2건 다시 묻기 = 0.90(통과), 3건 = 0.85(실패). 다시 묻기 뒤에는 모두 통과
    assert pc.evaluate(folder(tmp_path / "a", retried=2))["passed"]
    r = pc.evaluate(folder(tmp_path / "b", retried=3))
    assert r["failed"] == ["plan_schema_pass_first"]
    assert r["metrics"]["plan_schema_pass"]["value"] == 1.0


def test_generation_failure_fails_schema_pass(tmp_path):
    r = pc.evaluate(folder(tmp_path, failed=1))
    assert "plan_schema_pass" in r["failed"] and "plan_grounded" in r["failed"]
    assert r["metrics"]["plan_schema_pass"]["value"] == 0.95


def test_schema_break_in_file_fails(tmp_path):
    out = folder(tmp_path)
    rewrite(out, "c-20261217-50000004-05", lambda d: d["concept"].update(hook="clickbait"))
    r = pc.evaluate(out)
    assert r["failed"] == ["plan_schema_pass", "plan_grounded"]  # 첫 시도 통과율은 19/20 = 0.95라 통과
    assert r["metrics"]["plan_schema_pass_first"]["value"] == 0.95
    assert "c-20261217-50000004-05" in r["recorded"]["schema_problems"]


def test_evidence_outside_inputs_fails_grounded_only(tmp_path):
    out = folder(tmp_path)
    rewrite(out, "c-20261217-50000004-03", lambda d: d["concept"].update(evidence=["yt:a1", "yt:a2", "yt:zz"]))
    r = pc.evaluate(out)
    assert r["failed"] == ["plan_grounded"]
    assert r["metrics"]["plan_grounded"]["value"] == 0.95


def test_missing_meta_is_not_grounded(tmp_path):
    out = folder(tmp_path)
    rewrite(out, "c-20261217-50000004-01", lambda d: d.pop("meta"))
    assert pc.evaluate(out)["failed"] == ["plan_grounded"]


def test_trends_file_must_contain_youtube_evidence(tmp_path):
    out = folder(tmp_path)
    trends = tmp_path / "youtube_trends.jsonl"
    trends.write_text("".join(json.dumps({"source": "youtube", "id": i}) + "\n" for i in ("a1", "a2")))
    assert pc.evaluate(out, pc.trend_ids([trends]))["passed"]
    trends.write_text(json.dumps({"source": "youtube", "id": "a1"}) + "\n")
    assert pc.evaluate(out, pc.trend_ids([trends]))["failed"] == ["plan_grounded"]


def test_no_runs_log_cannot_measure_first_pass(tmp_path):
    out = folder(tmp_path)
    (out / "runs.jsonl").unlink()
    r = pc.evaluate(out)
    assert r["failed"] == ["plan_schema_pass_first"]


def test_fewer_than_20_samples_fails(tmp_path):
    assert pc.evaluate(folder(tmp_path, n=19))["failed"] == ["plan_samples"]


def test_cli_exit_codes(tmp_path):
    out = folder(tmp_path)
    assert pc.main([str(out), "--json", str(tmp_path / "r.json")]) == 0
    rewrite(out, "c-20261217-50000004-02", lambda d: d["concept"]["disclosure"].update(ai=False))
    assert pc.main([str(out), "--json", str(tmp_path / "r.json")]) == 1


def test_file_name_must_match_concept_id(tmp_path):
    out = folder(tmp_path)
    data = copy.deepcopy(plan("c-20261217-50000004-99"))
    (out / "c-20261217-50000004-01.json").write_text(json.dumps(data, ensure_ascii=False))
    assert "plan_schema_pass" in pc.evaluate(out)["failed"]
