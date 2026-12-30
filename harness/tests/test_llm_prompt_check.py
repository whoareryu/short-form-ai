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


SET = {"set_sha256": "세트해시", "cases": [{"id": f"a{i:02}", "reviewed": ["speech", "split"]} for i in range(40)]}


def rec(task, status, sha=None, set_sha="세트해시", cases=40):
    return {"task": task, "status": status, "prompt_sha256": sha or llmprompt.prompt_sha256(task),
            "set_sha256": set_sha, "cases": cases}


def test_record_rules(tmp_path):
    ok = [rec("split", "pass"), rec("speech", "baseline")]
    assert check.problems(ok, SET) == []
    assert len(check.problems([rec("split", "fail"), rec("speech", "pass")], SET)) == 1  # 실패한 평가는 안 친다
    assert check.problems([rec("split", "pending_baseline"), rec("speech", "pending_baseline")], SET) == []
    # 기준선이 생긴 단계에서는 평가 대기 기록을 받지 않는다
    after = [rec("split", "baseline", "old"), rec("split", "pending_baseline"), rec("speech", "pass")]
    found = check.problems(after, SET)
    assert len(found) == 1 and "record-pending" not in found[0]
    path, cases = tmp_path / "r.jsonl", tmp_path / "cases.json"
    path.write_text("\n".join(json.dumps(r) for r in after) + "\n", encoding="utf-8")
    cases.write_text(json.dumps(SET), encoding="utf-8")
    assert check.main(["--records", str(path), "--cases", str(cases)]) == 1
    assert "record-pending" in check.problems([], SET)[0]  # 기준선 전에는 평가 대기 방법도 안내한다


def test_hand_written_pass_lines_do_not_pass(tmp_path):
    """세트 해시가 git 사례 목록과 다르거나, 사례가 기준(40)보다 적거나, 칸이 없는 pass·baseline 줄은 기록으로 안 친다."""
    for bad in ({"set_sha": "다른세트"}, {"cases": 39}, {"cases": True}, {"set_sha": None}):
        records = [rec("split", "pass", **bad), rec("speech", "baseline", **bad)]
        assert len(check.problems(records, SET)) == 2, bad
    bare = [{"task": t, "status": "pass", "prompt_sha256": llmprompt.prompt_sha256(t)} for t in llmprompt.TASKS]
    assert len(check.problems(bare, SET)) == 2
    assert len(check.problems([rec("split", "pass"), rec("speech", "pass")], None, tmp_path / "없음.json")) == 2
    # 목록의 검수 완료 사례가 기준보다 적으면(세트 해시·기록 사례 수가 맞아도) 안 친다
    few = {**SET, "cases": SET["cases"][:39]}
    assert len(check.problems([rec("split", "pass"), rec("speech", "pass")], few)) == 2
    only_speech = {**SET, "cases": [{**c, "reviewed": ["speech"]} for c in SET["cases"]]}
    assert len(check.problems([rec("split", "pass"), rec("speech", "pass")], only_speech)) == 1
    # 저장소의 빈 사례 목록으로는 세트 해시를 맞춘 pass 줄을 손으로 넣어도 통과하지 못한다
    repo_set = check.read_manifest()["set_sha256"]
    assert len(check.problems([rec("split", "pass", set_sha=repo_set), rec("speech", "pass", set_sha=repo_set)])) == 2


def test_record_pending_needs_person_and_is_refused_after_baseline(tmp_path):
    path = tmp_path / "r.jsonl"
    with pytest.raises(ValueError, match="reason"):
        llm_eval.record_pending(path, " ", "류")
    with pytest.raises(ValueError, match="--by"):
        llm_eval.record_pending(path, "이유", " ")
    entries = llm_eval.record_pending(path, "이유", "류")
    assert all(e["by"] == "류" for e in entries)
    assert check.main(["--records", str(path)]) == 0
    llm_eval.append_record(path, rec("split", "baseline", "old"))
    with pytest.raises(ValueError, match="기준선이 이미 있어"):
        llm_eval.record_pending(path, "이유", "류")
    with pytest.raises(SystemExit):  # 명령줄에서도 --by는 필수
        llm_eval.main(["record-pending", "--reason", "이유", "--record", str(tmp_path / "x.jsonl")])


def _other_local_options(prompt, system, *, post=None, timeout=180):
    body = {"model": "m", "messages": [], "format": "json", "think": False, "stream": False, "keep_alive": 0,
            "options": {"temperature": 0.3, "num_ctx": 16384}}
    return body


def test_ollama_options_change_fails(monkeypatch):
    assert "'temperature': 0.2" in llmprompt.local_body() and "'num_ctx': 16384" in llmprompt.local_body()
    monkeypatch.setattr(local, "run_local", _other_local_options)
    assert len(check.problems(llm_eval.read_records())) == 2
