"""매일 설명 릴스(devlog.explainer.daily). git·claude·렌더·판정·슬랙은 모두 가짜로 바꾼다."""

import json
import re
import subprocess
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest
import yaml
from PIL import Image, ImageDraw

from devlog.explainer import captures, daily
from devlog.explainer.topic import load, problems

DAY = date(2026, 12, 18)
NOW = datetime(2026, 12, 18, 6, 0, tzinfo=daily.KST)
FEAT_LOG = ("a1\x1ffeat(frontend): 결과 화면에서 자막 글꼴 고르기 (#170)\x1f본문\x1e\n"
            "b2\x1ffeat(devlog): 내부 도구 (#171)\x1f\x1e\n"
            "c3\x1ffix(worker): 고침 (#172)\x1f\x1e\n")
DIFF = "feat(frontend): 결과 화면에서 자막 글꼴 고르기\n+ const MAX_MINUTES = 30;\n"
SUPPORTED = json.dumps({"claims": [{"where": "lines[1]", "claim": "길면 잘라 올려요", "verdict": "supported",
                                    "evidence": "MAX_MINUTES = 30", "reason": "상수"}]})
WRONG = json.dumps({"claims": [{"where": "lines[4]", "claim": "영상은 하나만 있어도 돼요", "verdict": "wrong",
                                "evidence": "3~20개", "reason": "전체 3개 이상 조건을 빠뜨렸다"}]})


def proc(stdout: str = "", code: int = 0) -> subprocess.CompletedProcess:
    return subprocess.CompletedProcess([], code, stdout, "")


def fake_git(log: str = FEAT_LOG):
    calls = []

    def git(cmd, **kw):
        calls.append(cmd)
        return proc(DIFF if "show" in cmd else log)
    git.calls = calls
    return git


def envelope(result: str) -> str:
    return json.dumps({"type": "result", "subtype": "success", "is_error": False, "result": result})


def fake_claude(topics=("",), facts=(SUPPORTED,)):
    """주제 쓰기와 사실 판정을 시스템 프롬프트로 나눠 답을 차례로 돌려준다. 받은 프롬프트를 남긴다."""
    seen = {"topic": [], "facts": []}

    def claude(cmd, input=None, **kw):
        kind = "facts" if "사실 검사관" in cmd[cmd.index("--system-prompt") + 1] else "topic"
        seen[kind].append(input)
        answers = facts if kind == "facts" else topics
        return proc(envelope(answers[min(len(seen[kind]) - 1, len(answers) - 1)]))
    claude.seen = seen
    return claude


def good_yaml(**change) -> str:
    t = yaml.safe_load((daily.EVERGREEN / "ev-01-video-check.yaml").read_text(encoding="utf-8"))
    t.update(change)
    return yaml.safe_dump(t, allow_unicode=True, sort_keys=False)


class Fakes:
    def __init__(self, passes=True):
        self.passes = passes if isinstance(passes, list) else [passes]
        self.made, self.sent = [], []

    def maker(self, topic_path: Path, out: Path) -> None:
        self.made.append(topic_path.stem)
        for name in ("reel.mp4", "caption.txt", "dm.txt"):
            (out / name).write_text(name, encoding="utf-8")

    def judger(self, folder: Path, codex: bool) -> dict:
        if not codex:
            result = {"pass": False, "failed": ["codex"], "codex": {"passed": False, "error": "codex를 건너뛰었다"}}
        else:
            ok = self.passes[min(len(self.made) - 1, len(self.passes) - 1)]
            result = {"pass": ok, "failed": [] if ok else ["codex"],
                      "codex": {"passed": ok, "issues": [] if ok else ["글자가 잘렸다"]}}
        (folder / "judge.json").write_text(json.dumps(result), encoding="utf-8")
        return result

    def slack(self, cmd, input=None, **kw):
        self.sent.append(input)
        return proc("ok 123.4")


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(daily, "prepare_images", lambda topic, shoot=None: [])
    monkeypatch.setattr(daily, "allowed_images", lambda root=None: [
        "capture:video", "capture:c-shorts", "capture:photo", "capture:c-marketing",
        "worker/out/screens/auto/upload.png", "worker/out/screens/auto/result.png",
        "worker/out/screens/auto/photo.png"])
    tool = tmp_path / "slackdm.py"
    tool.write_text("", encoding="utf-8")
    monkeypatch.setattr(daily, "SLACK", tool)
    return tmp_path


def go(env: Path, fakes: Fakes, git=None, claude=None, **kw) -> int:
    kw.setdefault("now", NOW)
    kw.setdefault("maker", fakes.maker)
    kw.setdefault("judger", fakes.judger)
    return daily.run(DAY, env / "out", env / "state.json", git=git or fake_git(""), claude=claude or fake_claude(),
                     slack=fakes.slack, work_root=env / "work", shoot=lambda names: [], log=lambda *a: None, **kw)


def state(env: Path) -> dict:
    return json.loads((env / "state.json").read_text(encoding="utf-8"))


# ---- 주제 파일·고르기 ----

def test_evergreen_topics_pass_rules_and_have_unique_keywords():
    files = sorted(daily.EVERGREEN.glob("*.yaml"))
    assert 6 <= len(files) <= 8
    words = []
    for f in files:
        t = load(f)
        assert problems(t) == [], f.name
        assert daily.feat_problems(t, daily.image_refs(t)) == [], f.name
        assert daily.layout_problems(t) == [], f.name
        assert not re.search(r"[0-9A-Za-z]", "".join(line["say"] for line in t["lines"]).replace("CutPick", "")), f.name
        words.append(t["keyword"])
    reels = [load(f)["keyword"] for f in daily.TOPICS.glob("reel-*.yaml")]
    assert len(set(words)) == len(words) and not set(words) & set(reels)


def test_merged_feats_keeps_service_feats_only_and_skips_seen():
    git = fake_git()
    feats = daily.merged_feats(DAY, NOW, [], run=git)
    assert [f["sha"] for f in feats] == ["a1"]
    cmd = git.calls[0]
    assert "--first-parent" in cmd and "main" in cmd
    assert any(c.startswith("--since=2026-12-17T06:00") for c in cmd)
    assert daily.merged_feats(DAY, NOW, ["a1"], run=git) == []


def test_window_starts_at_last_success_when_late():
    start, end = daily.window(date(2026, 12, 10), NOW)
    assert end == datetime(2026, 12, 11, tzinfo=daily.KST) and (end - start).days == 1
    last = NOW - timedelta(hours=40)  # 어제 실행이 늦게 돌았다 → 그 뒤부터
    assert daily.window(DAY, NOW, last) == (last, NOW)
    assert daily.window(DAY, NOW, NOW - timedelta(days=30))[0] == NOW - timedelta(hours=24)  # 너무 오래되면 24시간


def test_run_uses_last_success_for_window(env):
    since = (NOW - timedelta(hours=36)).isoformat()
    (env / "state.json").write_text(json.dumps({"last_success": since}), encoding="utf-8")
    git = fake_git("")
    go(env, Fakes(), git=git)
    assert f"--since={since}" in git.calls[0]
    assert state(env)["last_success"] == NOW.isoformat()


def test_merge_makes_feature_topic_with_facts(env):
    f = Fakes()
    claude = fake_claude([good_yaml()])
    assert go(env, f, git=fake_git(), claude=claude) == 0
    assert f.made == ["feat-2026-12-18"]
    asked = claude.seen["topic"][0]
    assert "결과 화면에서 자막 글꼴 고르기" in asked and "<merges_json>" in asked and "MAX_MINUTES = 30" in asked
    assert "MAX_MINUTES = 30" in claude.seen["facts"][0] and "<topic_json>" in claude.seen["facts"][0]
    out = env / "out" / "2026-12-18"
    assert sorted(p.name for p in out.iterdir()) == ["caption.txt", "dm.txt", "facts.json", "judge.json",
                                                     "precheck.json", "reel.mp4", "topic.yaml"]
    facts = json.loads((out / "facts.json").read_text(encoding="utf-8"))
    assert facts["final"]["passed"] and facts["commits"] == ["a1"]
    assert load(out / "topic.yaml")["id"] == "feat-2026-12-18"
    s = state(env)
    assert s["used"] == {"feat-2026-12-18": "2026-12-18"} and s["commits"] == ["a1"]
    assert s["runs"]["2026-12-18"]["status"] == "pass"
    assert len(f.sent) == 1 and f.sent[0].startswith("[매일 릴스] 2026-12-18") and str(out) in f.sent[0]


def test_wrong_fact_is_rewritten_with_reason(env):
    f = Fakes()
    claude = fake_claude([good_yaml(), good_yaml()], facts=[WRONG, SUPPORTED])
    assert go(env, f, git=fake_git(), claude=claude) == 0
    assert len(claude.seen["topic"]) == 2 and "전체 3개 이상 조건을 빠뜨렸다" in claude.seen["topic"][1]
    facts = json.loads((env / "out" / "2026-12-18" / "facts.json").read_text(encoding="utf-8"))
    assert [a["passed"] for a in facts["attempts"]] == [False, True]


def test_facts_never_pass_falls_back_and_marks_commits(env):
    f = Fakes()
    claude = fake_claude([good_yaml()], facts=[WRONG])
    assert go(env, f, git=fake_git(), claude=claude) == 0
    assert len(claude.seen["facts"]) == 1 + daily.RETRIES and f.made == ["ev-01-video-check"]
    assert state(env)["commits"] == ["a1"]  # 내용 문제라 같은 머지로 다시 묻지 않는다
    record = json.loads((env / "work" / "2026-12-18" / "feat-2026-12-18.facts.json").read_text(encoding="utf-8"))
    assert record["final"] is None and len(record["attempts"]) == 1 + daily.RETRIES


def test_fact_check_run_failure_is_not_permanent(env):
    f = Fakes()

    def claude(cmd, input=None, **kw):
        if "사실 검사관" in cmd[cmd.index("--system-prompt") + 1]:
            return proc("not json", code=1)
        return proc(envelope(good_yaml()))
    assert go(env, f, git=fake_git(), claude=claude) == 0
    assert f.made == ["ev-01-video-check"] and state(env)["commits"] == []


def test_fact_check_rejects_bad_shape():
    from llm.claude_cli import LlmOutputError

    t = load(daily.EVERGREEN / "ev-01-video-check.yaml")
    with pytest.raises(LlmOutputError):
        daily.fact_check(t, "근거", run=lambda cmd, **kw: proc(envelope('{"claims": [{"verdict": "maybe"}]}')))


def test_no_merge_uses_first_unused_evergreen(env):
    f = Fakes()
    claude = fake_claude()
    assert go(env, f, claude=claude) == 0
    assert claude.seen == {"topic": [], "facts": []} and f.made == ["ev-01-video-check"]
    out = env / "out" / "2026-12-18"
    assert json.loads((out / "facts.json").read_text(encoding="utf-8"))["kind"] == "evergreen"
    assert state(env)["used"] == {"ev-01-video-check": "2026-12-18"}


def test_claude_retries_with_feedback_then_falls_back(env):
    f = Fakes()
    bad = yaml.safe_load(good_yaml())
    bad["hook"] = "숫자 없는 훅이에요"
    claude = fake_claude(["이건 YAML: [", yaml.safe_dump(bad, allow_unicode=True), "kind: cards"])
    assert go(env, f, git=fake_git(), claude=claude) == 0
    assert len(claude.seen["topic"]) == 1 + daily.RETRIES and claude.seen["facts"] == []
    assert "고칠 점" in claude.seen["topic"][1] and "훅" in claude.seen["topic"][2]
    assert f.made == ["ev-01-video-check"]


def test_claude_run_failure_falls_back_without_retry(env):
    f = Fakes()
    calls = []

    def broken(cmd, **kw):
        calls.append(cmd)
        return proc("not json", code=1)
    assert go(env, f, git=fake_git(), claude=broken) == 0
    assert len(calls) == 1 and f.made == ["ev-01-video-check"] and state(env)["commits"] == []


def test_claude_command_is_isolated(monkeypatch):
    """llm.claude_cli와 같은 격리(도구·MCP 없음, 내 로그인, 자식 환경에서 키를 지움)."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", "가짜")
    monkeypatch.setenv("IG_ACCESS_TOKEN", "가짜")
    seen = []

    def spy(cmd, env=None, **kw):
        seen.append((cmd, env))
        return proc(envelope(good_yaml()))
    assert daily.ask_yaml("p", "s", run=spy)["kind"] == "reel"
    cmd, child = seen[0]
    assert cmd[cmd.index("--tools") + 1] == "" and "--strict-mcp-config" in cmd and "--bare" not in cmd
    assert "ANTHROPIC_API_KEY" not in child and "IG_ACCESS_TOKEN" not in child and "PATH" in child


def test_feature_failure_falls_back_to_evergreen(env):
    f = Fakes(passes=[False, True])
    assert go(env, f, git=fake_git(), claude=fake_claude([good_yaml()])) == 0
    assert f.made == ["feat-2026-12-18", "ev-01-video-check"]
    s = state(env)
    assert s["commits"] == ["a1"] and s["used"] == {"ev-01-video-check": "2026-12-18"}


def test_used_topics_are_skipped(env):
    (env / "state.json").write_text(json.dumps({"used": {"ev-01-video-check": "2026-12-17"},
                                                "failed": {"ev-02-photo-promo": "2026-12-16"}}), encoding="utf-8")
    f = Fakes()
    assert go(env, f) == 0
    assert f.made == ["ev-03-travel"]


# ---- 같은 날짜·결과 폴더·잠금 ----

def test_same_date_is_not_made_twice(env):
    f = Fakes()
    assert go(env, f) == 0
    assert go(env, f) == 0
    assert f.made == ["ev-01-video-check"] and len(f.sent) == 1


def test_existing_result_backfills_state(env):
    """결과 폴더 이름을 바꾼 뒤 상태를 쓰기 전에 죽은 경우: 결과 폴더의 topic.yaml로 상태를 채운다."""
    f = Fakes()
    assert go(env, f) == 0
    (env / "state.json").unlink()
    assert go(env, f) == 0
    s = state(env)
    assert s["used"] == {"ev-01-video-check": "2026-12-18"} and s["runs"]["2026-12-18"]["backfilled"]
    assert f.made == ["ev-01-video-check"]


def test_partial_result_folder_is_not_overwritten(env):
    dest = env / "out" / "2026-12-18"
    dest.mkdir(parents=True)
    (dest / "memo.txt").write_text("사람이 둔 것", encoding="utf-8")
    f = Fakes()
    assert go(env, f) == 1
    assert f.made == [] and (dest / "memo.txt").is_file()
    assert "덮지 않는다" in (env / "out" / "2026-12-18-failed" / "reason.txt").read_text(encoding="utf-8")


def test_pass_removes_failed_folder(env):
    f = Fakes(passes=False)
    assert go(env, f) == 1
    f.passes = [True]
    assert go(env, f) == 0
    assert not (env / "out" / "2026-12-18-failed").exists()


def test_concurrent_run_is_skipped(env):
    f = Fakes()
    with daily.single_run(env / "state.json") as mine:
        assert mine
        assert go(env, f) == 0
    assert f.made == []
    assert go(env, f) == 0 and f.made == ["ev-01-video-check"]


# ---- 실패 구분(내용 문제만 영구) ----

def test_content_failure_is_permanent(env):
    f = Fakes(passes=False)
    assert go(env, f) == 1
    failed = env / "out" / "2026-12-18-failed"
    reason = (failed / "reason.txt").read_text(encoding="utf-8")
    assert "ev-01-video-check" in reason and "판정 실패" in reason and "글자가 잘렸다" in reason
    assert {"ev-01-video-check.yaml", "ev-01-video-check-judge.json", "ev-01-video-check-precheck.json",
            "ev-01-video-check-facts.json"} <= {p.name for p in failed.iterdir()}
    assert not (env / "out" / "2026-12-18").exists()
    s = state(env)
    assert s["failed"] == {"ev-01-video-check": "2026-12-18"} and s["runs"]["2026-12-18"]["status"] == "failed"
    assert len(f.sent) == 1 and "실패" in f.sent[0]
    f.passes = [True]  # 다시 돌리면 실패한 주제는 건너뛴다
    assert go(env, f) == 0 and f.made[-1] == "ev-02-photo-promo"


def test_no_codex_is_not_permanent_and_no_notify_sends_nothing(env):
    f = Fakes()
    assert go(env, f, codex=False, send=False) == 1
    assert f.sent == [] and state(env)["failed"] == {}
    assert go(env, f) == 0 and f.made[-1] == "ev-01-video-check"


def test_gpu_busy_is_not_permanent(env):
    from runner.gpu_lock import GpuBusy

    f = Fakes()

    def busy(path, out):
        raise GpuBusy("30분 안에 못 잡았다")
    assert go(env, f, maker=busy) == 1
    assert "GpuBusy" in (env / "out" / "2026-12-18-failed" / "reason.txt").read_text(encoding="utf-8")
    assert state(env)["failed"] == {}


def test_rule_error_from_make_is_permanent(env):
    f = Fakes()

    def bad(path, out):
        raise ValueError("문장·구조 규칙 위반")
    assert go(env, f, maker=bad) == 1
    assert state(env)["failed"] == {"ev-01-video-check": "2026-12-18"}


def test_judger_error_is_caught_and_next_candidate_tried(env):
    f = Fakes()
    calls = []

    def judger(folder, codex):
        calls.append(folder.name)
        if len(calls) == 1:
            raise RuntimeError("codex 실행 파일 없음")
        return f.judger(folder, codex)
    assert go(env, f, git=fake_git(), claude=fake_claude([good_yaml()]), judger=judger) == 0
    assert calls == ["feat-2026-12-18", "ev-01-video-check"]
    s = state(env)
    assert s["used"] == {"ev-01-video-check": "2026-12-18"}
    assert s["commits"] == []  # 판정 실행 오류는 환경 실패라 그 머지는 다음에 다시 본다


def test_judger_error_alone_writes_failed_folder(env):
    f = Fakes()

    def judger(folder, codex):
        raise RuntimeError("판정 도구 없음")
    assert go(env, f, judger=judger) == 1
    assert "판정 실행 실패" in (env / "out" / "2026-12-18-failed" / "reason.txt").read_text(encoding="utf-8")
    assert state(env)["failed"] == {} and len(f.sent) == 1


def test_dry_run_calls_nothing(env):
    f = Fakes()
    claude = fake_claude()
    shot = []
    assert daily.run(DAY, env / "out", env / "state.json", dry_run=True, now=NOW, git=fake_git(), claude=claude,
                     maker=f.maker, judger=f.judger, slack=f.slack, work_root=env / "work",
                     shoot=lambda names: shot.append(names), log=lambda *a: None) == 0
    assert claude.seen == {"topic": [], "facts": []} and shot == [] and f.made == []
    assert not (env / "state.json").exists() and not (env / "out").exists()


def test_all_used_fails_with_message(env, tmp_path):
    empty = tmp_path / "none"
    empty.mkdir()
    f = Fakes()
    assert go(env, f, evergreen=empty) == 1
    assert "쓸 주제가 없다" in (env / "out" / "2026-12-18-failed" / "reason.txt").read_text(encoding="utf-8")
    assert "쓸 주제가 없다" in f.sent[0]


# ---- 사전 검사 ----

def cta_topic(text: str) -> dict:
    t = load(daily.EVERGREEN / "ev-01-video-check.yaml")
    t["lines"][-1] = {"text": text, "say": text}
    return t


def test_layout_catches_subtitle_over_chip():
    """자막은 자막 띠(980~1120)에 있어 아래 칩(y 1258)과 안 겹친다. 칩을 자막 띠로 올리면 겹침을 잡는다."""
    assert daily.layout_problems(cta_topic("프로필 링크에서 CutPick 써 보세요")) == []
    t = cta_topic("프로필 링크에서 CutPick을 바로 열어 써 보세요")
    assert daily.layout_problems(t) == []
    t["scenes"][-1]["chips"][0]["y"] = 1080
    found = daily.layout_problems(t)
    assert len(found) == 1 and "겹친다" in found[0] and "바로 열어" in found[0]


def test_guide_catches_subtitle_outside_caption_band_and_card_over_it():
    """세 줄로 넘치는 자막은 자막 띠 밖, 자막 띠까지 내려온 화면 카드는 침범으로 잡는다(render.safezone)."""
    found = daily.layout_problems(cta_topic("프로필 링크에서 CutPick을 지금 바로 열어서 긴 영상 하나를 꼭 올려 써 보세요"))
    assert len(found) == 1 and "자막 띠 밖" in found[0]
    t = cta_topic("프로필 링크에서 CutPick 써 보세요")
    t["scenes"][1]["y"] = 820  # 예전 자리(view_h 520이면 아래 끝이 자막 띠 안)
    found = daily.layout_problems(t)
    assert len(found) == 1 and "1번 장면 화면 카드" in found[0]


def test_existing_reels_pass_layout():
    for f in sorted(daily.TOPICS.glob("reel-*.yaml")):
        assert daily.layout_problems(load(f)) == [], f.name


def test_screen_check_catches_almost_black_capture(tmp_path):
    dark = Image.new("RGB", (780, 1688), (10, 12, 16))
    ImageDraw.Draw(dark).text((300, 800), "CutPick", fill=(255, 255, 255))
    dark.save(tmp_path / "dark.png")
    page = Image.new("RGB", (780, 1688), (20, 22, 26))
    d = ImageDraw.Draw(page)
    for y in range(80, 1600, 120):
        d.rectangle((40, y, 740, y + 50), fill=(150, 154, 160))
        d.text((60, y + 20), "글과 카드가 있는 화면", fill=(240, 240, 240))
    page.save(tmp_path / "page.png")
    scene = {"kind": "screen", "lines": [0], "width": 600, "view_h": 780, "scroll": 0.5}
    assert daily.screen_problems({"scenes": [dict(scene, image=str(tmp_path / "page.png"))]}) == []
    found = daily.screen_problems({"scenes": [dict(scene, image=str(tmp_path / "dark.png"))]})
    assert found and "거의 비어" in found[0]
    assert daily.precheck({"lines": [], "scenes": [dict(scene, image=str(tmp_path / "dark.png"))]})["passed"] is False


def test_allowed_images_drop_dark_and_missing(tmp_path, monkeypatch):
    monkeypatch.setattr(captures, "OUT", tmp_path)
    Image.new("RGB", (78, 168), (0, 0, 0)).save(tmp_path / "home.png")
    page = Image.new("RGB", (78, 168), (20, 20, 20))
    ImageDraw.Draw(page).rectangle((5, 5, 70, 100), fill=(200, 200, 200))
    page.save(tmp_path / "video.png")
    allowed = daily.allowed_images(root=tmp_path)
    assert "capture:video" in allowed and "capture:home" not in allowed and "capture:photo" not in allowed


def test_capture_script_marks_intro_seen():
    """첫 화면 인트로(검은 스플래시)를 찍지 않게 이번 탭에서 본 것으로 표시한다."""
    assert "cutpick.introSeen" in captures.SHOOT and "add_init_script" in captures.SHOOT


# ---- 알림·캡처 ----

def test_notify_without_tool_only_warns(tmp_path):
    logs = []
    daily.notify("x", run=lambda *a, **k: pytest.fail("부르면 안 된다"), tool=tmp_path / "none.py", log=logs.append)
    assert "경고" in logs[0]


def test_notify_failure_only_warns(tmp_path):
    tool = tmp_path / "slackdm.py"
    tool.write_text("", encoding="utf-8")
    logs = []
    daily.notify("x", run=lambda *a, **k: proc("실패: invalid_auth", code=0), tool=tool, log=logs.append)
    assert "경고" in logs[0]
    calls = []
    daily.notify("글", run=lambda cmd, input=None, **k: calls.append((cmd, input)) or proc("ok 1"), tool=tool,
                 log=logs.append)
    assert calls[0][0][-1] == "send" and calls[0][0][:2] == ["python3", "-I"] and calls[0][1] == "글"


def test_prepare_images_shoots_missing_captures(tmp_path, monkeypatch):
    monkeypatch.setattr(captures, "OUT", tmp_path)
    shot = []

    def shoot(names):
        shot.append(names)
        for n in names:
            (tmp_path / f"{n}.png").write_bytes(b"png")
    topic = {"scenes": [{"image": "capture:video"}, {"images": ["capture:c-shorts", str(tmp_path / "none.png")]}]}
    issues = daily.prepare_images(topic, shoot)
    assert shot == [["c-shorts", "video"]]
    assert issues == [f"그림이 없다: {tmp_path / 'none.png'}"]


def test_example_and_evergreen_topics_fit_spoken_length():
    """프롬프트 예시와 상시 주제는 새 목소리 속도 기준 글자 한도 안에 든다(받은 주제와 같은 검사)."""
    for path in [daily.EXAMPLE, *sorted(daily.EVERGREEN.glob("*.yaml"))]:
        t = yaml.safe_load(path.read_text(encoding="utf-8"))
        said = [daily.spoken_chars(line.get("say") or line["text"]) for line in t["lines"]]
        assert sum(said) <= daily.MAX_SAY_CHARS and max(said) <= daily.MAX_LINE_CHARS, path.name


def test_too_many_spoken_chars_is_rewritten():
    t = yaml.safe_load(good_yaml())
    assert not [i for i in daily.feat_problems(t, []) if "자" in i and "넘" in i]
    t["lines"][3]["text"] = "안 맞으면 올리기 전에 미리 자세히 알려 줘요"  # 한 문장 19자
    assert any("16자" in i for i in daily.feat_problems(t, []))
    t["lines"][3]["text"] = "안 맞으면 올리기 전에 미리 알려 줘요"  # 16자, 합계 95자 넘음
    t["lines"][4]["text"] = "맞으면 숏폼 여러 편이 바로 나와요"
    t["lines"].insert(5, {"text": "올리기 전에 영상을 한 번 더 살펴봐요"})  # 문장 7개(8개 이하)
    assert sum(daily.spoken_chars(x.get("say") or x["text"]) for x in t["lines"]) > daily.MAX_SAY_CHARS
    assert any(f"{daily.MAX_SAY_CHARS}자 이하" in i for i in daily.feat_problems(t, []))
    assert daily.spoken_chars("프로필 링크에서 CutPick 써 보세요") == 13
