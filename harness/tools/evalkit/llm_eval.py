"""LLM 단계 평가 세트 실행기·채점기(숏폼 나누기·말 판정). 계획 docs/plans/llm-eval-set.md 4·5장, 설계 docs/design/eval-harness.md 7장.

    worker/.venv/bin/python -m harness.tools.evalkit.llm_eval run <사례 폴더> <결과 폴더> [--task split|speech]
        [--only a01,a02] [--auth api_key|login] [--repeat 3] [--baseline] [--record harness/evalsets/llm/records.jsonl]
    worker/.venv/bin/python -m harness.tools.evalkit.llm_eval score <사례 폴더> <결과 폴더> [--record ...]
    worker/.venv/bin/python -m harness.tools.evalkit.llm_eval record-pending --by "사람 이름" --reason "..." [--record ...]

run: 검수 완료(expect 절이 confirmed·reviewed) 사례마다 실제 작업자 단계(`split_shorts_noted`, `judge_speech`)를 부르고
호출마다 원응답(claude -p 봉투 stdout, 로컬 LLM 답)을 <결과>/raw/<단계>/<사례>.r<n>.json에 저장한 뒤 score와 같은
채점을 한다. 경로(local·claude)와 모델은 서비스와 같다(CUTPICK_LLM_ROUTE·CUTPICK_LLM_MODEL을 그대로 따른다).
- --auth api_key(기본): 서비스와 같은 경로(`--bare`, ANTHROPIC_API_KEY). 프롬프트 변경 PR은 이것으로 돌린다.
- --auth login: 구독 로그인(주 1회 실행). 작업자 코드는 API 키로 고정돼 있어, 같은 명령을 `build_command(login=True)`의
  격리 플래그와 로그인 자식 환경으로 바꿔 실행한다. 손님 동의 사례(consented)가 섞여 있으면 거절한다(약관 확인 전).
score: 저장한 원응답만으로 다시 채점한다(모델을 부르지 않는다). 원응답을 같은 작업자 함수에 다시 넣으므로 보정·검사 규칙을
바꾼 뒤의 결과가 나온다. 재시도가 필요한데 저장된 두 번째 응답이 없으면 그 사례는 규칙 실패다.
record-pending: 기준선(사례 40개 검수) 전에 지금 프롬프트 해시를 "기준선 전(평가 대기)"으로 적는다. 사람이 직접 실행·승인한다
(에이전트는 실행하지 않는다, 승인한 사람 이름 --by가 기록에 남는다),
기준선 기록이 생긴 단계에는 해시 검사(harness/checks/llm_prompt_check.py)가 이 기록을 받지 않는다.

끝 코드는 evalkit과 같다: 판정한 기준이 하나라도 실패면 1, 판정한 기준이 없으면 2, 아니면 0.
기준값은 THRESHOLDS 한곳이고 에이전트가 바꾸지 않는다(바꾸려면 사람이 승인).
평가는 사례 사본(JSON)만 읽는다. 게시물·릴스·카드뉴스·캡션·출처 표기를 바꾸거나 다시 올리지 않는다.
"""

import argparse
import json
import logging
import os
import re
import statistics
import subprocess
import sys
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import date
from pathlib import Path

from harness.tools.evalkit import llmcase, llmprompt
from harness.tools.evalkit.metrics import ROOT
from llm import LlmError, LlmOutputError, judge_speech, split_shorts_noted  # noqa: E402
from llm import claude_cli, local, tasks  # noqa: E402
from llm.caption import HYPE, TRANSLATIONESE  # noqa: E402

# 통과 기준. 계획 4.4 표 그대로이고 여기 한곳에만 둔다. 기준선 대비 기준은 기준선 기록(status "baseline")이 있어야 판정한다.
THRESHOLDS = {
    "split_rule_pass": 0.95,  # 규칙 통과(재시도 포함) ≥
    "split_first_pass_drop": 0.05,  # 규칙 첫 시도 통과의 기준선 대비 하락 ≤ (5%p)
    "hook_machine_drop": 0.0,  # 훅 제목 기계 항목 통과율의 기준선 대비 하락 ≤ (허용 폭은 5단계 기준선에서 사람이 정한다)
    "speech_accuracy": 0.95,  # 말 판정 정확도 ≥ (40개 중 2개 이하 틀림)
    "samples": 40,  # 단계마다 검수 완료 사례 수 ≥ (--only 실행은 판정하지 않는다)
}
RECORDS = ROOT / "harness" / "evalsets" / "llm" / "records.jsonl"
STATUSES = ("pass", "fail", "baseline", "pending_baseline")
SECTION = {"split": "split", "speech": "speech"}  # 단계 -> 사례 expect 절
REPAIR_LOG = "숏폼 나누기 응답 보정: "
NUMBER = re.compile(r"\d+(?:[.,]\d+)*")

_current = threading.local()  # 지금 스레드의 Recorder(로컬 LLM 호출을 가로챌 때 쓴다)


# --- 호출 기록과 재생 ---

def _login_isolation() -> list[str]:
    """로그인 경로의 격리 플래그(`--bare` 자리에 들어갈 것). 작업자 build_command(login=True)에서 키 경로 명령에 없는
    항목을 그대로 뽑는다. 못 찾거나 `--bare`가 남으면 실행하지 않는다."""
    key, login = claude_cli.build_command("S", "M", "B"), claude_cli.build_command("S", "M", "B", login=True)
    start = key.index("--bare")
    end = login.index(key[start + 1])  # --bare 다음 항목(입출력 형식)이 다시 나오는 곳
    flags = login[start:end]
    if not flags or "--bare" in login or "--safe-mode" not in flags:
        raise LlmError("작업자 로그인 격리 플래그를 찾지 못했다(claude_cli.build_command가 바뀌었다)")
    return flags


class Recorder:
    """사례 하나의 LLM 호출을 기록하거나(live) 저장한 호출을 차례로 돌려준다(replay)."""

    def __init__(self, run=subprocess.run, local_call=None, auth: str = "api_key", replay: list[dict] | None = None):
        self._run, self._local_call, self.auth = run, local_call, auth
        self.replay = None if replay is None else list(replay)
        self.calls: list[dict] = []
        self.used = 0
        self.short = False  # 재생할 응답이 모자랐다

    def _next(self) -> dict:
        if self.used >= len(self.replay):
            self.short = True
            raise LlmOutputError("재채점: 저장된 응답이 없다(원래 실행은 이 호출을 하지 않았다)")
        self.used += 1
        return self.replay[self.used - 1]

    def claude(self, command, **kw):
        """claude -p 실행기(Runner). 작업자 run_claude가 부른다."""
        if self.replay is not None:
            call = self._next()
            if call.get("error") == "timeout":
                raise subprocess.TimeoutExpired(command, kw.get("timeout") or 0)
            if call.get("error") == "not_found":
                raise FileNotFoundError("claude")
            return subprocess.CompletedProcess(command, call["returncode"], stdout=call["stdout"],
                                               stderr=call.get("stderr", ""))
        if self.auth == "login":
            i = command.index("--bare")
            command = [*command[:i], *_login_isolation(), *command[i + 1:]]
            kw["env"] = claude_cli.child_env(True)
        started = time.monotonic()
        try:
            proc = self._run(command, **kw)
        except subprocess.TimeoutExpired:
            self.calls.append({"backend": "claude", "error": "timeout", "seconds": time.monotonic() - started})
            raise
        except FileNotFoundError:
            self.calls.append({"backend": "claude", "error": "not_found", "seconds": time.monotonic() - started})
            raise
        self.calls.append({"backend": "claude", "returncode": proc.returncode, "stdout": proc.stdout,
                           "stderr": (proc.stderr or "")[:claude_cli.EXCERPT],
                           "seconds": round(time.monotonic() - started, 3)})
        return proc

    def local(self, prompt, system):
        """로컬 LLM(Ollama) 호출을 대신한다. 모델이 낸 JSON 값을 저장한다."""
        if self.replay is not None:
            call = self._next()
            if "error" in call:
                raise LlmError(call["error"])
            return call["result"]
        started = time.monotonic()
        try:
            out = self._local_call(prompt, system)
        except LlmError as e:
            self.calls.append({"backend": "local", "error": str(e)[:200], "seconds": time.monotonic() - started})
            raise
        self.calls.append({"backend": "local", "result": out, "seconds": round(time.monotonic() - started, 3)})
        return out


@contextmanager
def _local_routed(rec: Recorder):
    """작업자 tasks가 부르는 로컬 LLM을 이 스레드의 Recorder로 돌린다."""
    _current.rec = rec
    try:
        yield
    finally:
        _current.rec = None


def _dispatch_local(prompt, system):
    return _current.rec.local(prompt, system)


@contextmanager
def _patched_local():
    original = tasks.local.run_local
    tasks.local.run_local = _dispatch_local
    try:
        yield original
    finally:
        tasks.local.run_local = original


def _classify(e: Exception, rec: Recorder) -> str:
    if isinstance(e, LlmOutputError):
        return "output"
    text = str(e)
    if "초 안에 끝나지" in text:
        return "timeout"
    if "ANTHROPIC_API_KEY" in text or "CUTPICK_LLM_AUTH" in text:
        return "auth"
    last = rec.replay[rec.used - 1] if rec.replay is not None and rec.used else (rec.calls[-1] if rec.calls else {})
    try:
        env = json.loads(last.get("stdout") or "")
    except (ValueError, TypeError):
        env = None
    if isinstance(env, dict) and "budget" in str(env.get("subtype", "")):
        return "budget"
    return "llm"


def call_task(task: str, case: dict, rec: Recorder) -> dict:
    """작업자 단계를 한 번 부른다. 결과 {"ok", "shorts"|"speech"|"error"}."""
    with _local_routed(rec):
        try:
            if task == "speech":
                return {"ok": True, "speech": judge_speech(case["segments"], run=rec.claude)}
            shorts, _note = split_shorts_noted(case["segments"], prompt=case.get("prompt"),
                                               on_screen=case.get("on_screen"),
                                               stranger_face=case.get("stranger_face"),
                                               close_up=case.get("close_up"), run=rec.claude)
            return {"ok": True, "shorts": [s.model_dump() for s in shorts]}
        except LlmError as e:
            return {"ok": False, "error": _classify(e, rec)}
        except ValueError as e:  # 문장 없음·segment_id 겹침
            return {"ok": False, "error": f"input: {e}"}


# --- 채점 ---

def _nospace(text: str) -> str:
    return re.sub(r"\s+", "", text)


def hook_problems(hook: str, text: str, nouns: list[str]) -> list[str]:
    """훅 제목 기계 항목(계획 3.3의 3층). text는 그 숏폼 구간 대사."""
    h = hook.strip()
    out = []
    if not 1 <= len(h) <= tasks.MAX_HOOK_TITLE:
        out.append("length")
    if any(n not in text for n in NUMBER.findall(h)):
        out.append("number")
    flat = _nospace(text)
    if any(_nospace(n) in _nospace(h) and _nospace(n) not in flat for n in nouns):
        out.append("proper_noun")
    if any(w in h for w in HYPE + TRANSLATIONESE):
        out.append("banned_phrase")
    if h.endswith("?") and "?" not in text:
        out.append("question")
    return out


def avoid_ids(case: dict) -> set[str]:
    """피할 문장: 사람이 표시한 피할 구간 + stranger_face가 작업자 기준(0.3) 이상인 문장."""
    ids = {i for span in case["expect"]["split"].get("avoid") or [] for i in llmcase.span_ids(case, span)}
    ids |= {k for k, v in (case.get("stranger_face") or {}).items() if v >= tasks.STRANGER_FACE_LIMIT}
    return ids


def _envelope(call: dict) -> dict:
    try:
        env = json.loads(call.get("stdout") or "")
    except (ValueError, TypeError):
        return {}
    return env if isinstance(env, dict) else {}


def _stats(values: list[float]) -> dict:
    return {"median": round(statistics.median(values), 3), "max": round(max(values), 3)} if values else {
        "median": None, "max": None}


def score_task(task: str, cases: dict[str, dict], raws: list[dict]) -> dict:
    """원응답을 작업자 함수에 다시 넣어 지표를 계산한다. cases는 검수 완료 사례만."""
    rows = [r for r in raws if r["case"] in cases]
    repairs: list[str] = []

    class Grab(logging.Handler):
        def emit(self, record):
            msg = record.getMessage()
            if msg.startswith(REPAIR_LOG):
                repairs.extend(msg[len(REPAIR_LOG):].split("; "))

    handler = Grab(level=logging.INFO)
    log = logging.getLogger(tasks.__name__)
    old_level = log.level
    log.addHandler(handler)
    log.setLevel(logging.INFO)
    out = {"runs": len(rows), "cases": len({r["case"] for r in rows}), "errors": Counter(), "short_replay": 0}
    costs, case_secs, call_secs, models = [], [], [], set()
    ok = first = correct = 0
    shorts = good_hit = good_shorts = avoid_hit = hook_ok = 0
    hook_fail = Counter()
    try:
        with _patched_local():
            for raw in rows:
                case = cases[raw["case"]]
                rec = Recorder(replay=raw["calls"])
                result = call_task(task, case, rec)
                out["short_replay"] += rec.short
                claude_calls = [c for c in raw["calls"] if c["backend"] == "claude"]
                costs.append(sum(float(_envelope(c).get("total_cost_usd") or 0) for c in claude_calls))
                for c in claude_calls:
                    models.update((_envelope(c).get("modelUsage") or {}).keys())
                call_secs += [c["seconds"] for c in raw["calls"]]
                case_secs.append(sum(c["seconds"] for c in raw["calls"]))
                if not result["ok"]:
                    out["errors"][result["error"].split(":")[0]] += 1
                    continue
                ok += 1
                first += rec.used == 1
                if task == "speech":
                    correct += result["speech"] == case["expect"]["speech"]["value"]
                    continue
                text_by = {s["segment_id"]: s["text"] for s in case["segments"]}
                good = [set(llmcase.span_ids(case, s)) for s in case["expect"]["split"]["good"]]
                avoid = avoid_ids(case)
                nouns = case["expect"]["split"].get("proper_nouns") or []
                for short in result["shorts"]:
                    ids = set(short["segment_ids"])
                    shorts += 1
                    if good:
                        good_shorts += 1
                        good_hit += any(ids & g for g in good)
                    avoid_hit += bool(ids & avoid)
                    problems = hook_problems(short["hook_title"], " ".join(text_by[i] for i in short["segment_ids"]),
                                             nouns)
                    hook_ok += not problems
                    hook_fail.update(problems)
    finally:
        log.removeHandler(handler)
        log.setLevel(old_level)
    n = len(rows)
    ratio = (lambda a, b: round(a / b, 4) if b else None)
    if task == "speech":
        out["speech_accuracy"] = ratio(correct, n)
    else:
        out.update(split_rule_pass=ratio(ok, n), split_first_pass=ratio(first, n), split_repairs=len(repairs),
                   split_shorts=shorts, split_good_overlap=ratio(good_hit, good_shorts), split_avoid_hits=avoid_hit,
                   hook_machine_pass=ratio(hook_ok, shorts), hook_failures=dict(hook_fail))
    out["errors"] = dict(out["errors"])
    out.update(cost_usd={"mean": round(statistics.mean(costs), 4) if costs else None,
                         "max": round(max(costs), 4) if costs else None, "total": round(sum(costs), 4)},
               case_seconds=_stats(case_secs), call_seconds=_stats(call_secs), models=sorted(models))
    return out


def judge(task: str, m: dict, samples: int | None, baseline: dict | None,
          thresholds: dict = THRESHOLDS) -> list[dict]:
    """기준 행 목록. pass가 None이면 판정하지 않은 것(자료 없음, 기준선 없음, 기록만)."""
    t = THRESHOLDS | thresholds
    base = (baseline or {}).get("metrics") or {}

    def row(metric, value, rule, ok):
        return {"task": task, "metric": metric, "value": value, "rule": rule, "pass": ok}

    def at_least(metric, key):
        v = m.get(metric)
        return row(metric, v, f"≥ {t[key]}", None if v is None else v >= t[key])

    def no_drop(metric, key):
        v, b = m.get(metric), base.get(metric)
        if v is None or b is None:
            return row(metric, v, f"기준선 대비 하락 ≤ {t[key]}(기준선 없음)", None)
        return row(metric, v, f"기준선 {b} 대비 하락 ≤ {t[key]}", round(b - v, 4) <= t[key])

    rows = [row(f"{task}_samples", samples, f"≥ {t['samples']}" if samples is not None else "--only 실행은 판정 안 함",
                None if samples is None else samples >= t["samples"])]
    if task == "speech":
        rows.append(at_least("speech_accuracy", "speech_accuracy"))
    else:
        rows += [at_least("split_rule_pass", "split_rule_pass"), no_drop("split_first_pass", "split_first_pass_drop"),
                 no_drop("hook_machine_pass", "hook_machine_drop"),
                 row("split_good_overlap", m.get("split_good_overlap"), "기록만(사람이 원응답을 보고 정한다)", None),
                 row("split_avoid_hits", m.get("split_avoid_hits"), "기록만(사람이 원응답을 보고 정한다)", None),
                 row("hook_judge", None, "기록 전(6단계 판정 모델 보정 뒤)", None)]
    return rows


def exit_code(rows: list[dict]) -> int:
    judged = [r for r in rows if r["pass"] is not None]
    if any(r["pass"] is False for r in judged):
        return 1
    return 0 if judged else 2


def table(rows: list[dict], metrics: dict[str, dict]) -> str:
    mark = {True: "통과", False: "실패", None: "-"}
    lines = ["| 단계 | 지표 | 값 | 기준 | 판정 |", "| --- | --- | --- | --- | --- |"]
    lines += [f"| {r['task']} | {r['metric']} | {r['value']} | {r['rule']} | {mark[r['pass']]} |" for r in rows]
    for task, m in metrics.items():
        lines.append("")
        lines.append(f"{task}: 실행 {m['runs']}회(사례 {m['cases']}개), 실행 실패 {m['errors'] or '없음'}, "
                     f"비용 평균 {m['cost_usd']['mean']}·최대 {m['cost_usd']['max']}·합 {m['cost_usd']['total']}달러, "
                     f"사례 시간 {m['case_seconds']}, 호출 시간 {m['call_seconds']}, 모델 {m['models'] or '-'}")
        if task == "split":
            lines.append(f"split: 보정 {m['split_repairs']}건, 숏폼 {m['split_shorts']}개, "
                         f"훅 제목 기계 항목 실패 {m['hook_failures'] or '없음'}")
    if not any(r["pass"] is not None for r in rows):
        lines += ["", "판정된 기준 없음"]
    return "\n".join(lines)


# --- 기록 ---

def read_records(path: Path = RECORDS) -> list[dict]:
    if not path.is_file():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def latest(records: list[dict], task: str, status: str) -> dict | None:
    found = [r for r in records if r.get("task") == task and r.get("status") == status]
    return found[-1] if found else None


def append_record(path: Path, entry: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False, sort_keys=True) + "\n")


# --- 실행 ---

def _reviewed_cases(cases: list[dict], task: str) -> tuple[dict[str, dict], list[str]]:
    kept = {c["id"]: c for c in cases if llmcase.reviewed(c, SECTION[task])}
    return kept, [c["id"] for c in cases if c["id"] not in kept]


def leaks(cases: list[dict]) -> list[str]:
    """검수한 사례의 고유명사가 시스템 프롬프트에 들어 있는지(사례 글귀가 프롬프트 예시로 새면 점수가 부푼다)."""
    texts = llmprompt.system_texts()
    return sorted({n for c in cases if llmcase.reviewed(c, "split")
                   for n in c["expect"]["split"].get("proper_nouns") or [] if any(n in t for t in texts)})


@contextmanager
def _login_key(auth: str):
    """로그인 모드: 작업자 run_claude의 키 확인을 지나가게 자리 값을 둔다. 실제 자식 환경은 Recorder가 로그인 환경으로 바꾼다."""
    placed = auth == "login" and not os.environ.get("ANTHROPIC_API_KEY", "").strip()
    if placed:
        os.environ["ANTHROPIC_API_KEY"] = "login-mode-placeholder"
    try:
        yield
    finally:
        if placed:
            os.environ.pop("ANTHROPIC_API_KEY", None)


def run(cases_dir: Path, results: Path, task_names: list[str], *, only: list[str] | None = None,
        auth: str = "api_key", repeat: int = 1, workers: int = 4, run=subprocess.run, local_call=None) -> dict:
    """사례마다 단계를 부르고 원응답을 저장한다. run.json(메타)을 돌려준다."""
    cases = [c for c in llmcase.load_cases(cases_dir) if not only or c["id"] in only]
    if auth == "login" and any(c["source"] == "consented" for c in cases):
        raise ValueError("손님 동의 사례(consented)는 구독 로그인으로 보내지 않는다(약관 확인 전, 계획 7장 질문 2)")
    if found := leaks(cases):
        raise ValueError(f"사례 고유명사가 프롬프트에 들어 있다(예시로 새면 점수가 부푼다): {found}")
    meta = {"date": date.today().isoformat(), "auth": auth, "repeat": repeat, "only": only or None,
            "set_sha256": llmcase.set_sha256(llmcase.load_cases(cases_dir)),
            "prompt_sha256": {t: llmprompt.prompt_sha256(t) for t in task_names}, "tasks": task_names}
    started = time.monotonic()
    with _login_key(auth), _patched_local() as original_local:
        for task in task_names:
            kept, _ = _reviewed_cases(cases, task)
            jobs = [(c, k) for c in kept.values() for k in range(1, repeat + 1)]

            def one(job, task=task):
                case, k = job
                rec = Recorder(run=run, local_call=local_call or original_local, auth=auth)
                t0 = time.monotonic()
                call_task(task, case, rec)
                llmcase.write_json(results / "raw" / task / f"{case['id']}.r{k}.json",
                                   {"task": task, "case": case["id"], "rep": k, "calls": rec.calls,
                                    "seconds": round(time.monotonic() - t0, 3)})

            # 말 판정은 기본 경로가 로컬(GPU 잠금으로 어차피 한 번에 하나)이라 차례로, 분할은 동시에 workers개씩
            with ThreadPoolExecutor(max_workers=workers if task == "split" else 1) as pool:
                list(pool.map(one, jobs))
    meta["seconds"] = round(time.monotonic() - started, 1)
    llmcase.write_json(results / "run.json", meta)
    return meta


def score(cases_dir: Path, results: Path, *, records: Path | None = None, baseline_run: bool = False,
          thresholds: dict = THRESHOLDS) -> tuple[list[dict], dict[str, dict], int]:
    """저장한 원응답으로 채점한다. records를 주면(전체 실행일 때) 단계마다 한 줄 기록을 더한다."""
    meta = json.loads((results / "run.json").read_text(encoding="utf-8"))
    cases = llmcase.load_cases(cases_dir)
    history = read_records(records or RECORDS)
    rows, metrics = [], {}
    if records is not None and llmcase.set_sha256(cases) != meta["set_sha256"]:
        print("경고: run 뒤 사례 세트가 바뀌어(세트 sha256 다름) 기록하지 않는다. 바뀐 세트로 run을 다시 돌린다",
              file=sys.stderr)
        records = None
    for task in meta["tasks"]:
        kept, skipped = _reviewed_cases(cases, task)
        if skipped:
            print(f"경고: 검수 안 된 사례(AI 초안)는 {task} 점수에서 뺐다: {', '.join(skipped)}", file=sys.stderr)
        raws = [json.loads(p.read_text(encoding="utf-8")) for p in sorted((results / "raw" / task).glob("*.json"))]
        unknown = sorted({r["case"] for r in raws} - set(kept))
        if unknown:
            print(f"경고: 사례가 없거나 검수 안 된 원응답은 {task} 점수에서 뺐다: {', '.join(unknown)}", file=sys.stderr)
        m = score_task(task, kept, raws)
        samples = None if meta.get("only") else len(kept)
        task_rows = judge(task, m, samples, latest(history, task, "baseline"), thresholds)
        rows += task_rows
        metrics[task] = m
        if records is not None and not meta.get("only"):
            code = exit_code(task_rows)
            if code == 2:
                print(f"{task}: 판정된 기준이 없어 기록하지 않는다", file=sys.stderr)
                continue
            status = "fail" if code == 1 else ("baseline" if baseline_run else "pass")
            append_record(records, {
                "date": meta["date"], "task": task, "status": status,
                "prompt_sha256": meta["prompt_sha256"][task], "set_sha256": meta["set_sha256"],
                "auth": meta["auth"], "repeat": meta["repeat"], "models": m["models"],
                "cases": m["cases"], "seconds": meta.get("seconds"), "cost_usd": m["cost_usd"]["total"],
                "metrics": {k: v for k, v in m.items() if isinstance(v, (int, float)) and not isinstance(v, bool)}})
    llmcase.write_json(results / "score.json", {"rows": rows, "metrics": metrics})
    return rows, metrics, exit_code(rows)


def record_pending(records: Path, reason: str, by: str, task_names: list[str] = llmprompt.TASKS) -> list[dict]:
    """기준선 전 해시를 "평가 대기"로 적는다(사람이 직접 실행한다). 기준선이 이미 있는 단계는 거절한다."""
    if not reason.strip():
        raise ValueError("--reason에 왜 평가 없이 적는지 쓴다")
    if not by.strip():
        raise ValueError("--by에 승인한 사람 이름을 쓴다")
    history = read_records(records)
    blocked = [t for t in task_names if latest(history, t, "baseline")]
    if blocked:
        raise ValueError(f"기준선이 이미 있어 평가 대기로 적을 수 없다: {blocked}. 평가 세트를 돌린다")
    out = []
    for task in task_names:
        entry = {"date": date.today().isoformat(), "task": task, "status": "pending_baseline",
                 "prompt_sha256": llmprompt.prompt_sha256(task), "note": reason.strip(), "by": by.strip()}
        append_record(records, entry)
        out.append(entry)
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m harness.tools.evalkit.llm_eval", description="LLM 단계 평가 세트")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="실제 단계를 부르고 원응답을 저장한 뒤 채점한다(비용이 든다)")
    s = sub.add_parser("score", help="저장한 원응답만으로 다시 채점한다(모델을 부르지 않는다)")
    for p in (r, s):
        p.add_argument("cases", type=Path, help="사례 폴더(저장소 밖)")
        p.add_argument("results", type=Path, help="결과 폴더(저장소 밖, raw/·run.json·score.json)")
        p.add_argument("--record", type=Path, help="기록 파일에 단계마다 한 줄을 더한다(전체 실행만). PR은 "
                                                   "harness/evalsets/llm/records.jsonl")
        p.add_argument("--baseline", action="store_true", help="기준선 실행으로 기록한다(사람 승인)")
    r.add_argument("--task", choices=llmprompt.TASKS, action="append", help="없으면 둘 다")
    r.add_argument("--only", help="쉼표로 나눈 사례 id(기록하지 않고 표본 수를 판정하지 않는다)")
    r.add_argument("--auth", choices=("api_key", "login"), default="api_key")
    r.add_argument("--repeat", type=int, default=1, help="사례마다 반복 수(기준선 3, 평소 1)")
    r.add_argument("--workers", type=int, default=4)
    pe = sub.add_parser("record-pending", help="기준선 전 지금 프롬프트 해시를 평가 대기로 적는다(사람이 직접 실행)")
    pe.add_argument("--by", required=True, help="승인한 사람 이름")
    pe.add_argument("--reason", required=True)
    pe.add_argument("--record", type=Path, default=RECORDS)
    args = ap.parse_args(argv)
    try:
        if args.cmd == "record-pending":
            for e in record_pending(args.record, args.reason, args.by):
                print(f"{e['task']}: {e['prompt_sha256']} 평가 대기로 적었다")
            return 0
        if args.cmd == "run":
            run(args.cases, args.results, args.task or list(llmprompt.TASKS),
                only=[i.strip() for i in args.only.split(",") if i.strip()] if args.only else None,
                auth=args.auth, repeat=args.repeat, workers=args.workers)
        rows, metrics, code = score(args.cases, args.results, records=args.record, baseline_run=args.baseline)
    except (ValueError, FileNotFoundError) as e:
        print(f"오류: {e}", file=sys.stderr)
        return 1
    print(table(rows, metrics))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
