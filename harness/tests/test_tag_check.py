"""태깅 검사 테스트: 기준 경계값과 위반 사례(분류 체계 밖 값, 빠진 영상, 비어 있는 정답)에서 실제로 실패하는지 본다."""

import csv
import json

import pytest

from harness.checks import tag_check as tc

HOOKS = ["question", "reversal", "pain_point", "result_first"]
FORMATS = ["unboxing", "how_to", "skit", "haul"]


def gold(n: int = 60) -> list[dict]:
    return [{"id": f"v{k}", "hook": HOOKS[k % 4], "format": FORMATS[k % 4], "cta": "comment" if k % 2 else ""}
            for k in range(n)]


def tagged_from(rows: list[dict], wrong_hook: int = 0, wrong_format: int = 0) -> list[dict]:
    """정답을 베끼고 앞에서부터 hook·format을 일부 틀리게 바꾼다."""
    out = []
    for k, g in enumerate(rows):
        hook = HOOKS[(HOOKS.index(g["hook"]) + 1) % 4] if k < wrong_hook else g["hook"]
        fmt = FORMATS[(FORMATS.index(g["format"]) + 1) % 4] if k < wrong_format else g["format"]
        out.append({"id": g["id"], "tags": {"hook": hook, "format": fmt, "cta": "comment"}})
    return out


def test_perfect_tagging_passes_with_kappa():
    r = tc.evaluate(gold(), tagged_from(gold()))
    assert r["passed"], r["failed"]
    assert r["recorded"]["kappa_hook"] == 1.0 and r["recorded"]["kappa_format"] == 1.0
    assert r["recorded"]["agreement_cta"] == 1.0  # cta 정답이 있는 30편만 비교


def test_hook_agreement_boundary():
    # 60편 중 18편 틀림 = 0.70(통과), 19편 = 0.6833(실패)
    assert tc.evaluate(gold(), tagged_from(gold(), wrong_hook=18))["metrics"]["tag_agreement_hook"]["passed"]
    r = tc.evaluate(gold(), tagged_from(gold(), wrong_hook=19))
    assert not r["passed"] and r["failed"] == ["tag_agreement_hook"]
    assert r["recorded"]["kappa_hook"] < 0.7


def test_format_agreement_boundary():
    # 12편 틀림 = 0.80(통과), 13편 = 0.7833(실패)
    assert tc.evaluate(gold(), tagged_from(gold(), wrong_format=12))["passed"]
    assert tc.evaluate(gold(), tagged_from(gold(), wrong_format=13))["failed"] == ["tag_agreement_format"]


def test_one_value_outside_taxonomy_fails_schema_valid():
    rows = tagged_from(gold())
    rows[5]["tags"]["hook"] = "clickbait"
    r = tc.evaluate(gold(), rows)
    assert r["metrics"]["tag_schema_valid"]["value"] == round(59 / 60, 4)
    assert "tag_schema_valid" in r["failed"]


def test_missing_tagged_video_counts_against_schema_and_agreement():
    r = tc.evaluate(gold(), tagged_from(gold())[1:])
    assert r["metrics"]["tag_schema_valid"]["value"] == round(59 / 60, 4)
    assert r["recorded"]["missing_in_tagged"] == ["v0"]
    assert not r["passed"]


def test_fewer_than_60_gold_fails_samples():
    r = tc.evaluate(gold(59), tagged_from(gold(59)))
    assert r["failed"] == ["tag_samples"]


@pytest.mark.parametrize("bad", [{"hook": ""}, {"format": "vlog"}, {"cta": "subscribe"}])
def test_incomplete_or_invalid_gold_fails(bad):
    rows = gold()
    rows[0] = rows[0] | bad
    r = tc.evaluate(rows, tagged_from(gold()))
    assert "gold_labels" in r["failed"] and r["gold_errors"]


def test_kappa_values():
    assert tc.kappa(["a", "b", "a", "b"], ["a", "b", "b", "a"]) == 0.0
    assert tc.kappa(["a", "a"], ["a", "a"]) == 1.0
    assert tc.kappa([], []) is None


def test_cli_reads_label_csv(tmp_path):
    g = tmp_path / "gold.csv"
    with g.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, ["id", "title", "url", "duration_s", "category", "hook", "format", "cta", "note"])
        w.writeheader()
        for row in gold():
            w.writerow(row)
    t = tmp_path / "tagged.jsonl"
    t.write_text("".join(json.dumps(r) + "\n" for r in tagged_from(gold())))
    assert tc.main([str(g), str(t), "--json", str(tmp_path / "r.json")]) == 0
    t.write_text("".join(json.dumps(r) + "\n" for r in tagged_from(gold(), wrong_hook=30)))
    assert tc.main([str(g), str(t), "--json", str(tmp_path / "r.json")]) == 1
