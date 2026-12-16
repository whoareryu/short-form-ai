"""게시 전 검사 테스트: 싼 것부터 차례로 돌고, 하나라도 실패하면 뒤 검사는 건너뛰며, 결과를 하나로 묶는다.
하위 검사(disclosure·rights·promo·variant)는 가짜 실행기로 바꾼다(실제 검사는 각 검사 테스트가 본다)."""

import hashlib
import json

import pytest

from harness.checks import prepost_check as pc

TAGS = {"hook": "question", "format": "comparison_test", "cta": "search"}
CAPTION = "※ AI 생성 영상 · 가상 상품 예시예요.\n설명\n#가상상품 #AI생성 #CutPick #개발일지\n"
PROMO_OK = {k: {"value": 0.1, "passed": True} for k in pc.PROMO_METRICS}
PROMO_OK |= {"cta_brand": {"value": False, "passed": False}, "cut_beat_offset": {"value": 0.3, "passed": False}}
RESULTS = {
    "disclosure_check": {"passed": True, "metrics": {"disclosure_present": {"value": 1.0, "passed": True}}},
    "rights_check": {"passed": True, "metrics": {"rights_manifest": {"value": 1.0, "passed": True}}},
    "promo_check": {"passed": False, "metrics": PROMO_OK},
    "variant_check": {"passed": True, "metrics": {"product_fidelity": {"value": 0.95, "passed": True},
                                                  "face_consistency": {"value": None, "passed": True},
                                                  "unknown_faces": {"value": 0, "passed": True}}},
}


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


@pytest.fixture
def piece(tmp_path):
    folder = tmp_path / "batch" / "r01"
    write(folder / "meta.json", {
        "plan_id": "c-a", "tags": TAGS, "product": {"virtual": True},
        "disclosure": {"ai": True, "ad": False, "virtual": True},
        "rights": [{"path": "a.png", "real_brand": False}, {"path": "b.png", "real_brand": False}]})
    (folder / "caption.txt").write_text(CAPTION, encoding="utf-8")
    (folder / "video.mp4").write_bytes(b"video")
    write(folder / "variant.json", {})
    write(tmp_path / "plans" / "c-a.json", {})
    return folder


class Runner:
    def __init__(self, results=RESULTS):
        self.results, self.calls = results, []

    def __call__(self, module, args):
        self.calls.append((module, args))
        return self.results[module]


def run(piece, runner=None, **kw):
    runner = runner or Runner()
    return pc.check(piece, piece.parents[1] / "plans", runner=runner, **kw), runner


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def test_all_steps_pass_in_cheap_first_order(piece):
    result, runner = run(piece)
    assert result["pass"] is True and result["failed"] == [] and result["skipped"] == []
    assert [m for m, _ in runner.calls] == ["disclosure_check", "rights_check", "promo_check", "variant_check"]
    assert runner.calls[0][1] == [str(piece)] and runner.calls[1][1] == [str(piece)]
    assert runner.calls[2][1] == [str(piece / "video.mp4"), str(piece / "meta.json")]
    assert runner.calls[3][1] == [str(piece / "variant.json")]
    assert result["video_sha256"] == sha(b"video") and result["caption_sha256"] == sha(CAPTION.encode())
    # promo_check는 로드맵 2주차 공통 줄의 다섯 지표만 판정한다(cta_brand·cut_beat_offset은 넣지 않는다)
    assert set(result["metrics"]) == {"no_payment", "plan_link", "caption_core", "disclosure_present",
                                      "rights_manifest", *pc.PROMO_METRICS, "product_fidelity", "face_consistency",
                                      "unknown_faces"}


@pytest.mark.parametrize("change, metric", [
    (lambda m: m["disclosure"].update(ad=True), "no_payment"),
    (lambda m: m["disclosure"].update(virtual=False), "no_payment"),
    (lambda m: m["rights"][1].update(real_brand=True), "no_payment"),
    (lambda m: m.update(rights=[]), "no_payment"),
    (lambda m: m.pop("plan_id"), "plan_link"),
    (lambda m: m.update(plan_id="c-없음"), "plan_link"),
    (lambda m: m.update(tags={**TAGS, "hook": "unknown_hook"}), "plan_link"),
    (lambda m: m.pop("tags"), "plan_link"),
])
def test_cheap_meta_failures_stop_before_subchecks(piece, change, metric):
    meta = json.loads((piece / "meta.json").read_text(encoding="utf-8"))
    change(meta)
    write(piece / "meta.json", meta)
    result, runner = run(piece)
    assert result["pass"] is False and result["failed"] == [metric]
    assert runner.calls == []
    assert result["skipped"][-4:] == ["disclosure_check", "rights_check", "promo_check", "variant_check"]


def test_plan_link_uses_loop_check_rule(piece):
    from harness.checks import loop_check

    assert pc.plan_link_problem is loop_check.plan_link_problem


def test_caption_without_core_hashtags_fails_before_disclosure(piece):
    (piece / "caption.txt").write_text("※ AI 생성\n#가상상품 #AI생성 #CutPick\n", encoding="utf-8")
    result, runner = run(piece)
    assert result["failed"] == ["caption_core"] and runner.calls == []
    assert result["skipped"] == ["disclosure_check", "rights_check", "promo_check", "variant_check"]


def test_missing_meta_fails_first_step(piece):
    (piece / "meta.json").unlink()
    result, runner = run(piece)
    assert result["failed"] == ["no_payment"] and runner.calls == []


def test_disclosure_failure_skips_the_rest(piece):
    results = RESULTS | {"disclosure_check": {"metrics": {"disclosure_present": {"value": 0.0, "passed": False}}}}
    result, runner = run(piece, Runner(results))
    assert result["failed"] == ["disclosure_present"]
    assert [m for m, _ in runner.calls] == ["disclosure_check"]
    assert result["skipped"] == ["rights_check", "promo_check", "variant_check"]


def test_promo_too_long_fails_and_skips_variant(piece):
    promo = PROMO_OK | {"total_seconds": {"value": 24.5, "passed": False}}
    result, runner = run(piece, Runner(RESULTS | {"promo_check": {"metrics": promo}}))
    assert result["failed"] == ["total_seconds"] and result["skipped"] == ["variant_check"]
    assert result["metrics"]["total_seconds"]["value"] == 24.5


def test_unknown_face_fails_last_step(piece):
    variant = {"metrics": RESULTS["variant_check"]["metrics"] | {"unknown_faces": {"value": 2, "passed": False}}}
    result, _ = run(piece, Runner(RESULTS | {"variant_check": variant}))
    assert result["pass"] is False and result["failed"] == ["unknown_faces"] and result["skipped"] == []


def test_subcheck_without_result_fails_its_metrics(piece):
    result, _ = run(piece, Runner(RESULTS | {"rights_check": {"error": "죽음"}}))
    assert result["failed"] == ["rights_manifest"]
    assert result["metrics"]["rights_manifest"]["passed"] is False


def test_run_check_calls_module_with_json_and_reads_it(tmp_path):
    seen = {}

    def fake_run(cmd, **kw):
        seen["cmd"], seen["kw"] = cmd, kw
        out = cmd[cmd.index("--json") + 1]
        with open(out, "w", encoding="utf-8") as f:
            json.dump({"passed": False, "metrics": {"x": {"passed": False}}}, f)

        class Done:
            returncode, stderr = 1, ""
        return Done()

    got = pc.run_check("rights_check", ["편"], run=fake_run)
    assert got["metrics"] == {"x": {"passed": False}}
    assert seen["cmd"][1:4] == ["-m", "harness.checks.rights_check", "편"]
    assert seen["kw"]["cwd"] == pc.ROOT


def test_run_check_without_json_reports_error(tmp_path):
    class Done:
        returncode, stderr = 2, "모델 없음"
    got = pc.run_check("variant_check", ["v.json"], run=lambda cmd, **kw: Done())
    assert "metrics" not in got and "모델 없음" in got["error"]


def test_main_writes_json_and_exit_code(piece, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(pc, "run_check", Runner())
    out = tmp_path / "out.json"
    assert pc.main([str(piece), "--plans", str(tmp_path / "plans"), "--json", str(out)]) == 0
    data = json.loads(out.read_text(encoding="utf-8"))
    assert set(data) == {"pass", "failed", "metrics", "skipped", "video_sha256", "caption_sha256"}
    assert "통과" in capsys.readouterr().out
    (piece / "caption.txt").write_text("태그 없음\n", encoding="utf-8")
    assert pc.main([str(piece), "--plans", str(tmp_path / "plans")]) == 1
    printed = json.loads(capsys.readouterr().out)
    assert printed["pass"] is False and printed["failed"] == ["caption_core"]
