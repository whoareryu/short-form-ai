"""매일 설명 릴스(devlog.explainer.daily). git·claude·렌더·판정·슬랙은 모두 가짜로 바꾼다."""

import json
import re
import subprocess
from datetime import date, datetime
from pathlib import Path

import pytest
import yaml

from devlog.explainer import captures, daily
from devlog.explainer.topic import load, problems

DAY = date(2026, 12, 18)
NOW = datetime(2026, 12, 18, 6, 0, tzinfo=daily.KST)
FEAT_LOG = ("a1\x1ffeat(frontend): 결과 화면에서 자막 글꼴 고르기 (#170)\x1f본문\x1e\n"
            "b2\x1ffeat(devlog): 내부 도구 (#171)\x1f\x1e\n"
            "c3\x1ffix(worker): 고침 (#172)\x1f\x1e\n")


def proc(stdout: str = "", code: int = 0) -> subprocess.CompletedProcess:
    return subprocess.CompletedProcess([], code, stdout, "")


def fake_git(log: str = FEAT_LOG):
    calls = []

    def git(cmd, **kw):
        calls.append(cmd)
        return proc(log)
    git.calls = calls
    return git


def envelope(result: str) -> str:
    return json.dumps({"type": "result", "subtype": "success", "is_error": False, "result": result})


def fake_claude(*answers: str):
    """답을 차례로 돌려주는 claude -p. 받은 프롬프트를 남긴다."""
    seen = []

    def claude(cmd, input=None, **kw):
        seen.append(input)
        return proc(envelope(answers[min(len(seen) - 1, len(answers) - 1)]))
    claude.seen = seen
    return claude


def good_yaml() -> str:
    t = yaml.safe_load((daily.EVERGREEN / "ev-01-video-check.yaml").read_text(encoding="utf-8"))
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
        ok = self.passes[min(len(self.made) - 1, len(self.passes) - 1)] and codex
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
    return daily.run(DAY, env / "out", env / "state.json", git=git or fake_git(""), claude=claude or fake_claude(""),
                     maker=fakes.maker, judger=fakes.judger, slack=fakes.slack, work_root=env / "work",
                     shoot=lambda names: [], log=lambda *a: None, **kw)


def state(env: Path) -> dict:
    return json.loads((env / "state.json").read_text(encoding="utf-8"))


def test_evergreen_topics_pass_rules_and_have_unique_keywords():
    files = sorted(daily.EVERGREEN.glob("*.yaml"))
    assert 6 <= len(files) <= 8
    words = []
    for f in files:
        t = load(f)
        assert problems(t) == [], f.name
        assert daily.feat_problems(t, daily.image_refs(t)) == [], f.name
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


def test_window_for_past_day_ends_at_midnight():
    start, end = daily.window(date(2026, 12, 10), NOW)
    assert end == datetime(2026, 12, 11, tzinfo=daily.KST) and (end - start).days == 1


def test_merge_makes_feature_topic(env):
    f = Fakes()
    claude = fake_claude(good_yaml())
    assert go(env, f, git=fake_git(), claude=claude) == 0
    assert f.made == ["feat-2026-12-18"]
    assert "결과 화면에서 자막 글꼴 고르기" in claude.seen[0] and "<merges_json>" in claude.seen[0]
    out = env / "out" / "2026-12-18"
    assert sorted(p.name for p in out.iterdir()) == ["caption.txt", "dm.txt", "judge.json", "reel.mp4", "topic.yaml"]
    s = state(env)
    assert s["used"] == {"feat-2026-12-18": "2026-12-18"} and s["commits"] == ["a1"]
    assert s["runs"]["2026-12-18"]["status"] == "pass"
    assert len(f.sent) == 1 and f.sent[0].startswith("[매일 릴스] 2026-12-18") and str(out) in f.sent[0]


def test_no_merge_uses_first_unused_evergreen(env):
    f = Fakes()
    claude = fake_claude("안 불려야 한다")
    assert go(env, f, claude=claude) == 0
    assert claude.seen == [] and f.made == ["ev-01-video-check"]
    assert state(env)["used"] == {"ev-01-video-check": "2026-12-18"}


def test_claude_retries_with_feedback_then_falls_back(env):
    f = Fakes()
    bad = yaml.safe_load(good_yaml())
    bad["hook"] = "숫자 없는 훅이에요"
    claude = fake_claude("이건 YAML: [", yaml.safe_dump(bad, allow_unicode=True), "kind: cards")
    assert go(env, f, git=fake_git(), claude=claude) == 0
    assert len(claude.seen) == 1 + daily.RETRIES
    assert "고칠 점" in claude.seen[1] and "훅" in claude.seen[2]
    assert f.made == ["ev-01-video-check"]
    assert state(env)["commits"] == []  # 주제를 못 받았으면 머지를 쓴 것으로 치지 않는다


def test_claude_run_failure_falls_back_without_retry(env):
    f = Fakes()
    calls = []

    def broken(cmd, **kw):
        calls.append(cmd)
        return proc("not json", code=1)
    assert go(env, f, git=fake_git(), claude=broken) == 0
    assert len(calls) == 1 and f.made == ["ev-01-video-check"]


def test_claude_command_is_isolated(monkeypatch):
    """llm.claude_cli와 같은 격리(도구·MCP 없음, 내 로그인, 자식 환경에서 키를 지움)."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", "가짜")
    seen = []

    def spy(cmd, env=None, **kw):
        seen.append((cmd, env))
        return proc(envelope(good_yaml()))
    assert daily.ask_yaml("p", "s", run=spy)["kind"] == "reel"
    cmd, child = seen[0]
    assert cmd[cmd.index("--tools") + 1] == "" and "--strict-mcp-config" in cmd and "--bare" not in cmd
    assert "ANTHROPIC_API_KEY" not in child


def test_feature_failure_falls_back_to_evergreen(env):
    f = Fakes(passes=[False, True])
    assert go(env, f, git=fake_git(), claude=fake_claude(good_yaml())) == 0
    assert f.made == ["feat-2026-12-18", "ev-01-video-check"]
    s = state(env)
    assert s["commits"] == ["a1"] and s["used"] == {"ev-01-video-check": "2026-12-18"}


def test_used_topics_are_skipped(env):
    (env / "state.json").write_text(json.dumps({"used": {"ev-01-video-check": "2026-12-17"},
                                                "failed": {"ev-02-photo-promo": "2026-12-16"}}), encoding="utf-8")
    f = Fakes()
    assert go(env, f) == 0
    assert f.made == ["ev-03-travel"]


def test_same_date_is_not_made_twice(env):
    f = Fakes()
    assert go(env, f) == 0
    assert go(env, f) == 0
    assert f.made == ["ev-01-video-check"] and len(f.sent) == 1


def test_failure_writes_failed_folder_and_notifies(env):
    f = Fakes(passes=False)
    assert go(env, f) == 1
    failed = env / "out" / "2026-12-18-failed"
    reason = (failed / "reason.txt").read_text(encoding="utf-8")
    assert "ev-01-video-check" in reason and "판정 실패" in reason and "글자가 잘렸다" in reason
    assert (failed / "ev-01-video-check.yaml").is_file() and (failed / "ev-01-video-check-judge.json").is_file()
    assert not (env / "out" / "2026-12-18").exists()
    s = state(env)
    assert s["failed"] == {"ev-01-video-check": "2026-12-18"} and s["runs"]["2026-12-18"]["status"] == "failed"
    assert len(f.sent) == 1 and "실패" in f.sent[0]
    # 다시 돌리면 실패한 주제는 건너뛰고 다음 주제로 만든다
    f.passes = [True]
    assert go(env, f) == 0 and f.made[-1] == "ev-02-photo-promo"


def test_maker_error_is_a_reason_not_a_crash(env):
    f = Fakes()

    def boom(path, out):
        raise RuntimeError("블렌더 없음")
    assert daily.run(DAY, env / "out", env / "state.json", now=NOW, git=fake_git(""), maker=boom, judger=f.judger,
                     slack=f.slack, work_root=env / "work", log=lambda *a: None) == 1
    assert "블렌더 없음" in (env / "out" / "2026-12-18-failed" / "reason.txt").read_text(encoding="utf-8")


def test_no_codex_fails_and_no_notify_sends_nothing(env):
    f = Fakes()
    assert go(env, f, codex=False, send=False) == 1
    assert f.sent == []


def test_dry_run_makes_nothing(env):
    f = Fakes()
    assert go(env, f, dry_run=True) == 0
    assert f.made == [] and not (env / "state.json").exists() and not (env / "out").exists()


def test_all_used_fails_with_message(env, tmp_path):
    empty = tmp_path / "none"
    empty.mkdir()
    f = Fakes()
    assert go(env, f, evergreen=empty) == 1
    assert "쓸 주제가 없다" in (env / "out" / "2026-12-18-failed" / "reason.txt").read_text(encoding="utf-8")
    assert "쓸 주제가 없다" in f.sent[0]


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
