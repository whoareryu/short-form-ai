"""LLM 단계 평가 세트 테스트: 사례 뽑기(llmcase), 초안(llm_draft), 검수 화면(llm_review), 실행기·채점기(llm_eval).
claude -p와 로컬 LLM은 가짜 실행기로 대신한다(실제 호출 없음)."""

import json
import os
import subprocess
import threading
import urllib.error
import urllib.request

import pytest

from harness.tools.evalkit import llm_draft, llm_eval, llm_review, llmcase, llmprompt
from llm import tasks
from llm.claude_cli import build_command
from runner.handlers.plan import close_up_share, handle_plan, stranger_face_share
from runner.jobs import Context, Job


@pytest.fixture(autouse=True)
def fake_llm_env(monkeypatch, tmp_path):
    """가짜 실행기만 쓴다: 모든 작업을 claude로(실제 Ollama를 부르지 않게), 가짜 키, 테스트용 GPU 잠금."""
    monkeypatch.setenv("CUTPICK_LLM_ROUTE", "claude")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    monkeypatch.setenv("CUTPICK_GPU_LOCK", str(tmp_path / "gpu.lock"))
    monkeypatch.delenv("CUTPICK_BLOCK_STRANGER_FACE", raising=False)
    monkeypatch.delenv("CUTPICK_LLM_MODEL", raising=False)


def envelope(answer, cost=0.01, model="claude-sonnet-test") -> str:
    text = answer if isinstance(answer, str) else json.dumps(answer, ensure_ascii=False)
    return json.dumps({"type": "result", "subtype": "success", "is_error": False, "result": text,
                       "total_cost_usd": cost, "modelUsage": {model: {}}})


def system_of(command) -> str:
    return command[command.index("--system-prompt") + 1]


class FakeClaude:
    """시스템 프롬프트로 단계를 가려 정해 둔 응답을 차례로 준다. 받은 명령·입력·환경을 남긴다."""

    def __init__(self, split=(), speech=(), other=None):
        self.queues = {"split": list(split), "speech": list(speech)}
        self.other = other
        self.calls = []
        self.lock = threading.Lock()

    def __call__(self, command, **kw):
        system = system_of(command)
        with self.lock:
            self.calls.append({"command": command, "input": kw.get("input"), "env": kw.get("env"), "system": system})
            if system == tasks.SPEECH_SYSTEM:
                answer = self.queues["speech"].pop(0)
            elif '"segment_ids"' in system:
                answer = self.queues["split"].pop(0)
            else:
                answer = self.other(system) if self.other else {}
        return subprocess.CompletedProcess(command, 0, stdout=envelope(answer), stderr="")


# --- 1단계: 사례 뽑기 ---

def words(text, start, end):
    parts = text.split()
    step = (end - start) / len(parts)
    return [{"start": start + i * step, "end": start + (i + 1) * step, "text": w} for i, w in enumerate(parts)]


STT_ROWS = [("s0", 10.0, 16.0, "그래서 제가 회사에 사표를 던지고 나왔습니다"), ("s1", 16.5, 27.0, "그날 무슨 일이 있었냐면요"),
            ("gone", 27.0, 28.0, "  "), ("s2", 30.0, 38.0, "첫 달 월급이 들어온 날"),
            ("s3", 38.0, 50.0, "생각지도 못한 일이 생겼어요")]
STT = {"segments": [{"segment_id": i, "start": s, "end": e, "text": t, "words": words(t, s, e) if t.strip() else []}
                    for i, s, e, t in STT_ROWS]}
FACES = {"version": 1, "sample_fps": 5, "tracks": [
    {"track_id": "t1", "person_id": "p1", "boxes": [[k / 5, 0.25, 0.2, 0.1, 0.3] for k in range(301)]},
    {"track_id": "t2", "person_id": "p2", "boxes": [[30 + k / 5, 0.6, 0.2, 0.1, 0.3] for k in range(21)]},
]}


def make_outputs(root, faces=True):
    """runner.local --out 폴더처럼: artifacts/analysis/stt.json·faces.json."""
    analysis = root / "artifacts" / "analysis"
    analysis.mkdir(parents=True)
    (analysis / "stt.json").write_text(json.dumps(STT, ensure_ascii=False), encoding="utf-8")
    if faces:
        (analysis / "faces.json").write_text(json.dumps(FACES), encoding="utf-8")
    return root


def test_extract_uses_plan_values(tmp_path):
    case = llmcase.extract(make_outputs(tmp_path / "out"), "a01", "ours", "직접 촬영")
    assert [s["segment_id"] for s in case["segments"]] == ["s0", "s1", "s2", "s3"]  # 빈 문장은 plan처럼 뺀다
    segs = [tasks.Segment(**s) for s in case["segments"]]
    assert case["stranger_face"] == stranger_face_share(FACES, segs, []) == {"s0": 0.0, "s1": 0.0, "s2": 0.53, "s3": 0.0}
    assert case["close_up"] == close_up_share(FACES, segs)
    assert case["on_screen"] is None and case["prompt"] is None
    assert not llmcase.reviewed(case, "speech") and not llmcase.reviewed(case, "split")
    assert llmcase.problem(case) is None


def test_extract_without_faces_leaves_shares_empty(tmp_path):
    case = llmcase.extract(make_outputs(tmp_path / "out", faces=False), "a01", "licensed", "CC BY 링크")
    assert case["stranger_face"] is None and case["close_up"] is None


def test_extract_rejects_bad_id_and_source(tmp_path):
    out = make_outputs(tmp_path / "out")
    with pytest.raises(ValueError):
        llmcase.extract(out, "../x", "ours", "m")
    with pytest.raises(ValueError):
        llmcase.extract(out, "a01", "youtube", "m")


def test_case_prompt_matches_plan_handler_prompt(tmp_path):
    """사례로 부른 분할 프롬프트(시스템·사용자)가 plan 처리기가 같은 산출물로 넣는 것과 글자까지 같다."""
    store = tmp_path / "artifacts"
    make_outputs(tmp_path)
    video = tmp_path / "v.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=size=160x90:rate=10:duration=60",
                    "-pix_fmt", "yuv420p", str(video)], check=True)
    split = {"shorts": [{"title": "t", "hook_title": "사표 던진 날", "segment_ids": ["s0", "s1"], "emphasis": {}},
                        {"title": "t", "hook_title": "첫 월급날", "segment_ids": ["s2", "s3"], "emphasis": {}}]}
    post = {"title": "제목이에요", "caption": "캡션이에요.", "hashtags": ["태그"]}
    plan_run = FakeClaude(split=[split], speech=[{"speech": True}],
                          other=lambda s: {"mood": "serious"} if '"mood"' in s else post)
    transcript = llmcase.segments_from_stt(STT)
    job = Job("j1", "p1", "plan", 1, {"media_kind": "speech", "transcript": transcript, "end_card": {}},
              source_url=video.as_uri())
    handle_plan(job, Context(job, lambda put, get: {"put": {}, "get": {n: (store / n).as_uri() for n in get}}),
                run=plan_run)
    planned = next(c for c in plan_run.calls if '"segment_ids"' in c["system"])

    case = llmcase.extract(tmp_path, "a01", "ours", "m")
    case_run = FakeClaude(split=[split])
    tasks.split_shorts_noted(case["segments"], prompt=case["prompt"], on_screen=case["on_screen"],
                             stranger_face=case["stranger_face"], close_up=case["close_up"], run=case_run)
    assert "stranger_face" in planned["input"] and "close_up" in planned["input"]
    assert case_run.calls[0]["input"] == planned["input"]
    assert case_run.calls[0]["system"] == planned["system"]


def test_manifest_has_no_transcript_text(tmp_path):
    case = llmcase.extract(make_outputs(tmp_path / "out"), "a01", "ours", "직접 촬영")
    entry = llmcase.manifest([case])[0]
    assert set(entry) == {"id", "source", "rights", "sha256", "reviewed"}
    assert "사표" not in json.dumps(entry, ensure_ascii=False)
    before = llmcase.set_sha256([case])
    case["expect"]["speech"]["value"] = True
    assert llmcase.set_sha256([case]) != before  # 라벨을 고치면 세트 해시가 바뀐다


# --- 2단계: 초안과 검수 ---

def write_case(cases, case):
    llmcase.write_json(cases / f"{case['id']}.json", case)
    return case


DRAFT = {"speech": True, "good": [{"from": "s0", "to": "s1"}, {"from": "s3", "to": "s0"}, {"from": "x", "to": "s1"}],
         "avoid": [{"from": "s3", "to": "s3", "why": "결말"}], "proper_nouns": ["회사", " "]}


def test_draft_uses_own_prompt_and_login_not_eval_prompt(tmp_path):
    cases = tmp_path / "cases"
    write_case(cases, llmcase.extract(make_outputs(tmp_path / "out"), "a01", "ours", "m"))
    fake = FakeClaude(other=lambda s: DRAFT)
    assert llm_draft.main([str(cases)], run=fake) == 0
    call = fake.calls[0]
    assert call["system"] == llm_draft.DRAFT_SYSTEM
    for prompt in (tasks.SPLIT_SYSTEM, tasks.SPLIT_ONE_SYSTEM, tasks.SPEECH_SYSTEM, tasks._SHORT_FIELDS, tasks._PURPOSE):
        assert prompt not in call["system"] and call["system"] not in prompt
    assert "--bare" not in call["command"] and "ANTHROPIC_API_KEY" not in call["env"]  # 구독 로그인
    assert call["command"][call["command"].index("--model") + 1] == "opus"
    assert "CUTPICK_LLM_MODEL" not in os.environ  # 초안 모델 지정을 되돌렸다
    case = json.loads((cases / "a01.json").read_text(encoding="utf-8"))
    split = case["expect"]["split"]
    assert split["good"] == [{"from": "s0", "to": "s1"}]  # 거꾸로 된·없는 id 구간은 버린다
    assert split["avoid"] == [{"from": "s3", "to": "s3", "why": "결말"}, {"from": "s2", "to": "s2", "why": "stranger_face"}]
    assert split["proper_nouns"] == ["회사"]
    assert case["expect"]["speech"] == {"value": True, "confirmed": False, "reviewed": False}
    assert not split["reviewed"] and not split["confirmed"]


def test_draft_keeps_reviewed_sections_and_refuses_consented(tmp_path):
    cases = tmp_path / "cases"
    case = llmcase.extract(make_outputs(tmp_path / "out"), "a01", "ours", "m")
    case["expect"]["speech"] = {"value": False, "confirmed": True, "reviewed": True}
    write_case(cases, case)
    write_case(cases, llmcase.extract(make_outputs(tmp_path / "out2"), "c01", "consented", "m"))
    fake = FakeClaude(other=lambda s: DRAFT)
    assert llm_draft.main([str(cases)], run=fake) == 1  # 동의 사례는 실패로 남긴다
    assert len(fake.calls) == 1
    saved = json.loads((cases / "a01.json").read_text(encoding="utf-8"))
    assert saved["expect"]["speech"]["value"] is False  # 검수한 절은 그대로
    assert saved["expect"]["split"]["good"]


def test_review_save_marks_only_done_sections(tmp_path):
    cases = tmp_path / "cases"
    case = write_case(cases, llmcase.extract(make_outputs(tmp_path / "out"), "a01", "ours", "m"))
    expect = case["expect"]
    expect["speech"].update(value=True, confirmed=True, reviewed=True)  # 클라이언트가 보낸 표시는 무시한다
    expect["split"].update(good=[{"from": "s0", "to": "s1"}], confirmed=True, reviewed=True)
    saved, err = llm_review.save(cases / "a01.json", expect, ["speech"])
    assert err is None
    assert llmcase.reviewed(saved, "speech") and not llmcase.reviewed(saved, "split")
    _, err = llm_review.save(cases / "a01.json", {**expect, "split": {**expect["split"], "good": []}}, ["split"])
    assert "좋은 구간" in err
    _, err = llm_review.save(cases / "a01.json", {**expect, "speech": {"value": None}}, ["speech"])
    assert "speech.value" in err
    bad = {**expect, "split": {**expect["split"], "avoid": [{"from": "s1", "to": "s0", "why": "x"}]}}
    assert "자막 순서" in llm_review.save(cases / "a01.json", bad, [])[1]


def test_review_server_saves_expect_only_and_checks_host(tmp_path):
    cases = tmp_path / "cases"
    case = write_case(cases, llmcase.extract(make_outputs(tmp_path / "out"), "a01", "ours", "m"))
    server = llm_review.make_server(cases, 0)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        base = f"http://127.0.0.1:{port}"
        assert json.loads(urllib.request.urlopen(base + "/api/cases").read()) == [
            {"id": "a01", "source": "ours", "sections": {"speech": False, "split": False}}]
        expect = case["expect"]
        expect["split"]["good"] = [{"from": "s0", "to": "s1"}]
        body = json.dumps({"expect": expect, "done": ["split"], "segments": []}).encode()
        req = urllib.request.Request(base + "/api/case/a01", data=body, headers={"Content-Type": "application/json"})
        saved = json.loads(urllib.request.urlopen(req).read())["case"]
        assert llmcase.reviewed(saved, "split") and len(saved["segments"]) == 4  # 자막은 바뀌지 않는다
        evil = urllib.request.Request(base + "/api/case/a01", data=body,
                                      headers={"Content-Type": "application/json", "Origin": "http://evil.example"})
        with pytest.raises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(evil)
        assert e.value.code == 403
        form = urllib.request.Request(base + "/api/case/a01", data=body, headers={"Content-Type": "text/plain"})
        with pytest.raises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(form)
        assert e.value.code == 415
    finally:
        server.shutdown()
        server.server_close()


# --- 3단계: 실행기와 채점기 ---

TEXTS = ["안녕하세요 오늘도 와 주셔서 고마워요", "이 집 김치찌개는 3시간을 기다려야 먹어요", "줄이 골목 끝까지 이어져 있어요",
         "드디어 자리에 앉았어요", "사장님이 비법을 살짝 알려 줬어요", "이 영상은 협찬 광고입니다", "맛은 정말 대단했어요",
         "구독과 좋아요 부탁해요"]


def eval_case(cid, *, speech=True, split=True, reviewed=True, source="ours"):
    segs = [{"segment_id": f"s{i}", "start": i * 10.0, "end": i * 10.0 + 10.0, "text": t} for i, t in enumerate(TEXTS)]
    case = {"version": 1, "id": cid, "source": source, "rights": "m", "segments": segs, "on_screen": None,
            "stranger_face": {"s6": 0.4}, "close_up": None, "prompt": None, "protagonist_person_ids": [],
            "expect": llmcase.empty_expect()}
    case["expect"]["speech"].update(value=speech, confirmed=reviewed, reviewed=reviewed)
    if split:
        case["expect"]["split"].update(good=[{"from": "s1", "to": "s2"}], avoid=[{"from": "s5", "to": "s5", "why": "광고"}],
                                       proper_nouns=["김치찌개"], confirmed=reviewed, reviewed=reviewed)
    return case


SPLIT_OK = {"shorts": [
    {"title": "a", "hook_title": "김치찌개 3시간 기다려요", "segment_ids": ["s1", "s2"], "emphasis": {}},
    {"title": "b", "hook_title": "최고의 비법?", "segment_ids": ["s4", "s5"], "emphasis": {}},  # 금지 문구, 질문 없음
]}
SPLIT_CLEAN = {"shorts": [
    {"title": "a", "hook_title": "김치찌개 3시간 기다려요", "segment_ids": ["s1", "s2"], "emphasis": {}},
    {"title": "b", "hook_title": "사장님이 알려 준 비법", "segment_ids": ["s3", "s4"], "emphasis": {}},
]}


def setup_cases(tmp_path, *cases):
    folder = tmp_path / "cases"
    for c in cases:
        write_case(folder, c)
    return folder


def test_run_and_score_metrics(tmp_path, capsys):
    cases = setup_cases(tmp_path, eval_case("c01"), eval_case("c02", speech=False), eval_case("c03", reviewed=False))
    fake = FakeClaude(split=[SPLIT_OK, "JSON 아님", SPLIT_OK], speech=[{"speech": True}, {"speech": True}])
    results = tmp_path / "results"
    meta = llm_eval.run(cases, results, ["split", "speech"], workers=1, run=fake)
    assert meta["prompt_sha256"] == {t: llmprompt.prompt_sha256(t) for t in ("split", "speech")}
    assert len(fake.calls) == 5  # 검수 안 된 c03은 부르지 않는다(분할 c01 1번 + c02 재시도 2번, 말 판정 2번)
    assert sorted(p.name for p in (results / "raw" / "split").iterdir()) == ["c01.r1.json", "c02.r1.json"]
    raw = json.loads((results / "raw" / "split" / "c02.r1.json").read_text(encoding="utf-8"))
    assert [json.loads(c["stdout"])["result"] for c in raw["calls"]][0] == "JSON 아님"  # 원응답 그대로

    rows, metrics, code = llm_eval.score(cases, results)
    split, speech = metrics["split"], metrics["speech"]
    assert split["split_rule_pass"] == 1.0 and split["split_first_pass"] == 0.5
    assert split["split_shorts"] == 4 and split["split_good_overlap"] == 0.5 and split["split_avoid_hits"] == 2
    assert split["hook_machine_pass"] == 0.5 and split["hook_failures"] == {"banned_phrase": 2, "question": 2}
    assert split["cost_usd"] == {"mean": 0.015, "max": 0.02, "total": 0.03}
    assert split["models"] == ["claude-sonnet-test"] and split["errors"] == {}
    assert speech["speech_accuracy"] == 0.5
    verdict = {r["metric"]: r["pass"] for r in rows}
    assert verdict["split_rule_pass"] is True and verdict["speech_accuracy"] is False
    assert verdict["split_samples"] is False  # 40개 미만
    assert verdict["split_first_pass"] is None and verdict["split_good_overlap"] is None  # 기준선 없음, 기록만
    assert code == 1
    assert "검수 안 된 사례(AI 초안)는 split 점수에서 뺐다: c03" in capsys.readouterr().err


def test_exit_codes_pass_and_no_verdict(tmp_path):
    cases = setup_cases(tmp_path, eval_case("c01"), eval_case("c02"))
    results = tmp_path / "results"
    llm_eval.run(cases, results, ["split"], workers=1, run=FakeClaude(split=[SPLIT_CLEAN, SPLIT_CLEAN]))
    rows, _, code = llm_eval.score(cases, results, thresholds={"samples": 2})
    assert code == 0 and all(r["pass"] in (True, None) for r in rows)

    only = tmp_path / "only"  # 검수한 사례가 없는 --only 실행: 판정할 기준이 없다
    cases2 = setup_cases(tmp_path / "x", eval_case("c09", reviewed=False))
    llm_eval.run(cases2, only, ["split"], only=["c09"], workers=1, run=FakeClaude())
    assert llm_eval.score(cases2, only)[2] == 2


def test_unreviewed_case_raws_are_excluded_on_rescore(tmp_path):
    cases = setup_cases(tmp_path, eval_case("c01"), eval_case("c02"))
    results = tmp_path / "results"
    llm_eval.run(cases, results, ["split"], workers=1, run=FakeClaude(split=[SPLIT_CLEAN, SPLIT_OK]))
    assert llm_eval.score(cases, results)[1]["split"]["hook_machine_pass"] == 0.75
    write_case(cases, eval_case("c02", reviewed=False))  # 검수를 되돌리면 그 원응답은 빠진다
    m = llm_eval.score(cases, results)[1]["split"]
    assert m["runs"] == 1 and m["hook_machine_pass"] == 1.0


def test_rescore_reapplies_rules_without_calling_model(tmp_path, monkeypatch):
    cases = setup_cases(tmp_path, eval_case("c01"))
    results = tmp_path / "results"
    llm_eval.run(cases, results, ["split"], workers=1, run=FakeClaude(split=[SPLIT_CLEAN]))
    assert llm_eval.score(cases, results)[1]["split"]["split_rule_pass"] == 1.0
    monkeypatch.setattr(tasks, "MAX_SHORT_SECONDS", 15)  # 규칙을 좁히면 저장한 응답이 실패한다(재시도 응답은 없다)
    m = llm_eval.score(cases, results)[1]["split"]
    assert m["split_rule_pass"] == 0.0 and m["errors"] == {"output": 1} and m["short_replay"] == 1


def test_execution_failures_are_classified(tmp_path):
    cases = setup_cases(tmp_path, eval_case("c01"), eval_case("c02"))

    def slow(command, **kw):
        raise subprocess.TimeoutExpired(command, 180)

    results = tmp_path / "results"
    llm_eval.run(cases, results, ["split"], workers=1, run=slow)
    m = llm_eval.score(cases, results)[1]["split"]
    assert m["errors"] == {"timeout": 2} and m["split_rule_pass"] == 0.0


def test_local_route_is_recorded_and_replayed(tmp_path, monkeypatch):
    monkeypatch.setenv("CUTPICK_LLM_ROUTE", "speech=local,split=claude")
    cases = setup_cases(tmp_path, eval_case("c01"), eval_case("c02", speech=False))
    answers = iter([{"speech": True}, {"speech": False}])
    seen = []

    def fake_local(prompt, system):
        seen.append(system)
        return next(answers)

    results = tmp_path / "results"
    llm_eval.run(cases, results, ["speech"], workers=1, run=FakeClaude(), local_call=fake_local)
    assert seen == [tasks.SPEECH_SYSTEM] * 2
    assert tasks.local.run_local.__name__ == "run_local"  # 가로채기를 되돌렸다
    m = llm_eval.score(cases, results)[1]["speech"]
    assert m["speech_accuracy"] == 1.0 and m["cost_usd"]["total"] == 0


def test_login_mode_rewrites_command_and_env(tmp_path, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY")
    cases = setup_cases(tmp_path, eval_case("c01"))
    fake = FakeClaude(split=[SPLIT_CLEAN])
    llm_eval.run(cases, tmp_path / "results", ["split"], auth="login", workers=1, run=fake)
    command = fake.calls[0]["command"]
    model = command[command.index("--model") + 1]
    budget = command[command.index("--max-budget-usd") + 1]
    assert command == build_command(fake.calls[0]["system"], model, budget, login=True)
    assert "--bare" not in command
    i = command.index("--safe-mode")  # 격리 플래그가 실제로 들어갔다
    assert command[i:i + 4] == ["--safe-mode", "--setting-sources", "", "--disable-slash-commands"]
    assert "ANTHROPIC_API_KEY" not in fake.calls[0]["env"]
    assert "ANTHROPIC_API_KEY" not in os.environ  # 자리 값을 치웠다

    key = FakeClaude(split=[SPLIT_CLEAN])
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    llm_eval.run(cases, tmp_path / "r2", ["split"], workers=1, run=key)
    assert "--bare" in key.calls[0]["command"] and key.calls[0]["env"]["ANTHROPIC_API_KEY"] == "sk-test"


def test_login_mode_refuses_consented_cases(tmp_path):
    cases = setup_cases(tmp_path, eval_case("c01", source="consented"))
    with pytest.raises(ValueError, match="consented"):
        llm_eval.run(cases, tmp_path / "results", ["split"], auth="login", run=FakeClaude())


def test_case_proper_noun_leaking_into_prompt_is_refused(tmp_path):
    case = eval_case("c01")
    case["expect"]["split"]["proper_nouns"] = ["식빵"]  # 프롬프트의 좋은 예에 있는 말
    cases = setup_cases(tmp_path, case)
    with pytest.raises(ValueError, match="식빵"):
        llm_eval.run(cases, tmp_path / "results", ["split"], run=FakeClaude())


def test_records_and_baseline_comparison(tmp_path):
    cases = setup_cases(tmp_path, eval_case("c01"), eval_case("c02"))
    records = tmp_path / "records.jsonl"
    base = tmp_path / "base"
    llm_eval.run(cases, base, ["split"], workers=1, run=FakeClaude(split=[SPLIT_CLEAN, SPLIT_CLEAN]))
    llm_eval.score(cases, base, records=records, baseline_run=True, thresholds={"samples": 2})
    entry = llm_eval.read_records(records)[-1]
    assert entry["status"] == "baseline" and entry["prompt_sha256"] == llmprompt.prompt_sha256("split")
    assert entry["metrics"]["hook_machine_pass"] == 1.0

    changed = tmp_path / "changed"  # run 뒤 사례 세트가 바뀌면 기록하지 않는다
    llm_eval.run(cases, changed, ["split"], workers=1, run=FakeClaude(split=[SPLIT_CLEAN, SPLIT_CLEAN]))
    write_case(cases, {**eval_case("c02"), "rights": "고친 메모"})
    llm_eval.score(cases, changed, records=records, thresholds={"samples": 2})
    assert len(llm_eval.read_records(records)) == 1
    write_case(cases, eval_case("c02"))

    now = tmp_path / "now"
    llm_eval.run(cases, now, ["split"], workers=1, run=FakeClaude(split=[SPLIT_OK, SPLIT_CLEAN]))
    rows, _, code = llm_eval.score(cases, now, records=records, thresholds={"samples": 2})
    hook = next(r for r in rows if r["metric"] == "hook_machine_pass")
    assert hook["pass"] is False and "기준선 1.0" in hook["rule"] and code == 1
    assert llm_eval.read_records(records)[-1]["status"] == "fail"


def test_main_prints_table_and_returns_code(tmp_path, capsys):
    cases = setup_cases(tmp_path, eval_case("c01"))
    results = tmp_path / "results"
    llm_eval.run(cases, results, ["split"], workers=1, run=FakeClaude(split=[SPLIT_CLEAN]))
    assert llm_eval.main(["score", str(cases), str(results)]) == 1  # 표본 40개 미만
    out = capsys.readouterr().out
    assert "| split | split_rule_pass | 1.0 | ≥ 0.95 | 통과 |" in out and "| split | split_samples | 1 | ≥ 40 | 실패 |" in out


def test_thresholds_match_plan():
    assert llm_eval.THRESHOLDS == {"split_rule_pass": 0.95, "split_first_pass_drop": 0.05, "hook_machine_drop": 0.0,
                                   "speech_accuracy": 0.95, "samples": 40}
