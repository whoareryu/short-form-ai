"""프롬프트 해시 검사: 지금 저장소 기록으로 통과하고, 프롬프트를 한 글자라도 바꾸면 실패하는지."""

import json

import pytest

from harness.checks import llm_prompt_check as check
from harness.tools.evalkit import llm_eval, llmprompt
from llm import claude_cli, local, tasks


def test_current_repo_records_pass(capsys):
    assert check.main([]) == 0
    assert "통과" in capsys.readouterr().out


@pytest.mark.parametrize("target, name", [
    (tasks, "SPLIT_SYSTEM"), (tasks, "SPLIT_ONE_SYSTEM"), (tasks, "_STRANGER_FACE"), (tasks, "_CLOSE_UP"),
    (tasks, "_REQUEST"), (tasks, "SPEECH_SYSTEM"), (claude_cli, "DEFAULT_MODEL"), (local, "DEFAULT_MODEL"),
])
def test_one_character_change_fails(monkeypatch, capsys, target, name):
    monkeypatch.setattr(target, name, getattr(target, name) + ".")
    assert check.main([]) == 1
    err = capsys.readouterr().err
    assert "평가 기록이 없다" in err and "harness.tools.evalkit.llm_eval run" in err


def test_route_and_user_template_changes_fail(monkeypatch):
    monkeypatch.setitem(tasks.ROUTE_DEFAULTS, "speech", "claude")
    assert check.problems(llm_eval.read_records()) != []
    monkeypatch.undo()
    original = tasks._user_prompt
    monkeypatch.setattr(tasks, "_user_prompt", lambda *a, **k: original(*a, **k) + " ")
    assert len(check.problems(llm_eval.read_records())) == 2


def test_hash_ignores_environment(monkeypatch):
    before = {t: llmprompt.prompt_sha256(t) for t in llmprompt.TASKS}
    monkeypatch.setenv("CUTPICK_LLM_ROUTE", "claude")
    monkeypatch.setenv("CUTPICK_LLM_MODEL", "opus")
    assert {t: llmprompt.prompt_sha256(t) for t in llmprompt.TASKS} == before


def rec(task, status, sha=None):
    return {"task": task, "status": status, "prompt_sha256": sha or llmprompt.prompt_sha256(task)}


def test_record_rules(tmp_path):
    ok = [rec("split", "pass"), rec("speech", "baseline")]
    assert check.problems(ok) == []
    assert len(check.problems([rec("split", "fail"), rec("speech", "pass")])) == 1  # 실패한 평가는 기록으로 안 친다
    assert check.problems([rec("split", "pending_baseline"), rec("speech", "pending_baseline")]) == []
    # 기준선이 생긴 단계에서는 평가 대기 기록을 받지 않는다
    after = [rec("split", "baseline", "old"), rec("split", "pending_baseline"), rec("speech", "pass")]
    found = check.problems(after)
    assert len(found) == 1 and "record-pending" not in found[0]
    path = tmp_path / "r.jsonl"
    path.write_text("\n".join(json.dumps(r) for r in after) + "\n", encoding="utf-8")
    assert check.main(["--records", str(path)]) == 1
    assert "record-pending" in check.problems([])[0]  # 기준선 전에는 평가 대기 방법도 안내한다


def test_record_pending_refused_after_baseline(tmp_path):
    path = tmp_path / "r.jsonl"
    with pytest.raises(ValueError, match="reason"):
        llm_eval.record_pending(path, " ")
    llm_eval.record_pending(path, "승인: 테스트")
    assert check.main(["--records", str(path)]) == 0
    llm_eval.append_record(path, rec("split", "baseline", "old"))
    with pytest.raises(ValueError, match="기준선이 이미 있어"):
        llm_eval.record_pending(path, "승인: 테스트")
