"""기획 생성 테스트: 가짜 트렌드 5건과 가짜 claude 실행기로 생성·다시 묻기·검증 실패를 본다."""

import json
import subprocess
from datetime import datetime

import pytest

from studio import plan as sp
from studio.schema import Plan

NOW = datetime(2026, 12, 17, 10, 0, tzinfo=sp.KST)
KW = "naver:50000004:말차"


class FakeRun:
    def __init__(self, *answers):
        self.answers, self.calls = list(answers), []

    def __call__(self, command, **kwargs):
        self.calls.append((command, kwargs))
        answer = self.answers.pop(0)
        text = answer if isinstance(answer, str) else json.dumps(answer, ensure_ascii=False)
        out = json.dumps({"type": "result", "subtype": "success", "is_error": False, "result": text})
        return subprocess.CompletedProcess(command, 0, stdout=out, stderr="")


@pytest.fixture(autouse=True)
def login(monkeypatch):
    monkeypatch.delenv("CUTPICK_LLM_AUTH", raising=False)


def trend(vid, hook, fmt, views, title="말차 라떼 비교"):
    return {"source": "youtube", "id": vid, "title": f"{title} {vid}", "duration_s": 30, "views": views,
            "channel_subs": 10000, "category": "26", "tags": {"hook": hook, "format": fmt, "cta": "comment"},
            "tagger": "claude@prompt:tag-trend@v2"}


TRENDS = [trend("yt1", "question", "comparison_test", 90000), trend("yt2", "question", "comparison_test", 50000),
          trend("yt3", "question", "comparison_test", 70000), trend("yt4", "pain_point", "how_to", 900000),
          trend("yt5", "pain_point", "how_to", 800000)]  # 둘째 조합은 2건뿐이라 근거가 모자라 빠진다


@pytest.fixture
def tagged(tmp_path):
    path = tmp_path / "tagged.jsonl"
    path.write_text("".join(json.dumps(t, ensure_ascii=False) + "\n" for t in TRENDS))
    return path


def draft(**over):
    base = {
        "brand": "소소말차", "product": {"name": "말차 라떼 스틱", "category": "차"},
        "target": "아침 커피가 쓴 직장인", "angle": "커피 대신 말차로 바꾸면 아침이 덜 쓴다",
        "hook": "question", "format": "comparison_test", "cta": "search",
        "evidence": ["yt:yt1", "yt:yt3", KW],
        "lines": [{"beat": "hook", "text": "이 초록색, 진짜 말차야?", "seconds": 2.0},
                  {"beat": "demo", "text": "우유 위로 초록 폼이 한 겹 더", "seconds": 3.0},
                  {"beat": "proof", "text": "커피랑 나란히 마셔 보면", "seconds": 3.0},
                  {"beat": "cta", "text": "소소말차, 검색해 보세요", "seconds": 2.5}],
        "shots": [{"beat": "hook", "seconds": 2.0, "camera": "push_in",
                   "subject": {"character": None, "product": "p-001", "background": "bg-office-desk"},
                   "render": "still_motion"},
                  {"beat": "demo", "seconds": 3.0, "camera": "static",
                   "subject": {"character": None, "product": "p-001", "background": "bg-kitchen-morning"},
                   "render": "i2v"}],
    }
    return base | over


def brief():
    combo = sp.top_combos(sp.tagged_trends(TRENDS))[0]
    return sp.brief(combo, sp.keyword(KW))


def test_top_combos_need_three_trends_and_sort_by_views():
    combos = sp.top_combos(sp.tagged_trends(TRENDS))
    assert [(c["hook"], c["format"]) for c in combos] == [("question", "comparison_test")]
    assert [i.id for i in combos[0]["items"]] == ["yt1", "yt3", "yt2"]
    b = sp.brief(combos[0], sp.keyword(KW))
    assert b["evidence_pool"] == ["yt:yt1", "yt:yt3", "yt:yt2", KW]
    assert "views_per_sub" not in sp.user_prompt(b)  # 파생 지표는 쓰지 않는다(YouTube 개발자 정책 III.E.4.h)


def test_rank_by_views_then_newest_and_combos_by_best_item():
    rows = [trend("old", "question", "skit", 5000) | {"published_at": "2026-12-01"},
            trend("new", "question", "skit", 5000) | {"published_at": "2026-12-10"},
            trend("low", "question", "skit", 100),
            trend("b1", "pov", "pov", 9000), trend("b2", "pov", "pov", 10), trend("b3", "pov", "pov", 10)]
    combos = sp.top_combos(sp.tagged_trends(rows))
    assert [(c["hook"], c["format"]) for c in combos] == [("pov", "pov"), ("question", "skit")]
    assert [i.id for i in combos[1]["items"]] == ["new", "old", "low"]



def test_unclear_hook_is_tag_only_and_never_a_plan_combo():
    rows = [trend(f"u{n}", "unclear", "haul", 9000 + n) for n in range(3)]
    assert sp.tagged_trends(rows)  # 태깅 값으로는 받는다
    assert sp.top_combos(sp.tagged_trends(rows)) == []  # 기획 조합은 되지 않는다
    assert "- unclear:" not in sp.system_prompt()

def test_generate_fills_rules_in_code_and_calls_safely():
    run = FakeRun(draft())
    p = sp.generate(brief(), "c-20261217-50000004-01", run=run, now=NOW)
    assert p.concept.brand.kind == "virtual"
    assert p.concept.disclosure.ai is True and p.concept.disclosure.ad is False
    assert p.script.prompt_ref == sp.PROMPT_REF == "plan@v2" and p.meta and p.meta.attempts == 1
    assert "상품 사진 한 장과 배경으로 보여 줄 수 있는 기획만" in command_system(run)
    assert [s.n for s in p.storyboard.shots] == [1, 2]
    command, kwargs = run.calls[0]
    assert command[command.index("--tools") + 1] == ""
    assert "가상 브랜드" in command[command.index("--system-prompt") + 1]
    assert "<brief_json>" in kwargs["input"]


@pytest.mark.parametrize("bad", [
    draft(hook="pain_point"),  # 주어진 조합과 다름
    draft(cta="subscribe"),  # 분류 체계 밖
    draft(evidence=["yt:yt1", "yt:yt2"]),  # 근거 2개
    draft(evidence=["yt:yt1", "yt:yt2", "yt:other"]),  # 준 목록에 없는 근거
    draft(brand="말차 라떼 비교"),  # 트렌드 제목에 나오는 이름(실존일 수 있다)
    draft(lines=draft()["lines"][1:]),  # 첫 줄이 hook이 아님
    draft(lines=[{"beat": "hook", "text": "짧다", "seconds": 1.0}, {"beat": "cta", "text": "끝", "seconds": 1.0}]),
    draft(shots=[s | {"subject": {"character": "ch-mina"}} for s in draft()["shots"]]),  # 캐릭터 금지
    draft(shots=[s | {"camera": "drone"} for s in draft()["shots"]]),
    "기획입니다",
])
def test_retries_once_then_records_second_attempt(bad):
    run = FakeRun(bad, draft())
    p = sp.generate(brief(), "c-20261217-50000004-01", run=run, now=NOW)
    assert p.meta and p.meta.attempts == 2
    assert len(run.calls) == 2


def test_fails_after_second_bad_answer():
    run = FakeRun(draft(cta="x"), draft(evidence=[]))
    with pytest.raises(sp.PlanFailed):
        sp.generate(brief(), "c-20261217-50000004-01", run=run, now=NOW)


def test_make_plans_writes_files_and_runs_log(tmp_path, tagged):
    out = tmp_path / "plans"
    run = FakeRun(draft(), "x", draft(), "x", "y")  # 1번 첫 시도, 2번 다시 묻기, 3번 실패
    written = sp.make_plans(tagged, [KW], out, count=3, run=run, now=NOW, any_format=True)  # 표본 조합은 비교 시험
    assert [p.name for p in written] == ["c-20261217-50000004-01.json", "c-20261217-50000004-02.json"]
    for path in written:
        Plan.model_validate_json(path.read_text())
    runs = [json.loads(line) for line in (out / "runs.jsonl").read_text().splitlines()]
    assert [(r["id"], r["attempts"], r["passed"]) for r in runs] == [
        ("c-20261217-50000004-01", 1, True), ("c-20261217-50000004-02", 2, True),
        ("c-20261217-50000004-03", 2, False)]
    # 다음 실행은 실패한 03도 건너뛰고 04부터
    sp.make_plans(tagged, [KW], out, count=1, run=FakeRun(draft()), now=NOW, any_format=True)
    assert (out / "c-20261217-50000004-04.json").exists()


def test_known_naver_category_fixes_product_category():
    """키워드 분야 코드가 1분류 표에 있으면 product.category는 모델 답과 상관없이 그 이름(변형 상품 category와 맞춘다)."""
    b = sp.brief(sp.top_combos(sp.tagged_trends(TRENDS))[0], sp.keyword("naver:50000008:텀블러"))
    assert b["keyword"]["category"] == "생활/건강"
    ans = draft(evidence=["yt:yt1", "yt:yt3", "naver:50000008:텀블러"], product={"name": "보온 텀블러", "category": "주방용품"})
    assert sp.generate(b, "c-20261217-50000008-01", run=FakeRun(ans), now=NOW).concept.product.category == "생활/건강"
    unknown = sp.brief(sp.top_combos(sp.tagged_trends(TRENDS))[0], sp.keyword("naver:59999999:말차"))
    assert "category" not in unknown["keyword"]  # 표에 없는 코드는 모델 답을 그대로 둔다
    ans = draft(evidence=["yt:yt1", "yt:yt3", "naver:59999999:말차"])
    assert sp.generate(unknown, "c-x-01", run=FakeRun(ans), now=NOW).concept.product.category == "차"


def command_system(run) -> str:
    command, _ = run.calls[0]
    return command[command.index("--system-prompt") + 1]


def test_make_plans_skips_combos_one_photo_cannot_show(tmp_path):
    """개봉·하울·비교·전후 조합은 상품 사진 한 장과 배경으로 못 보여 주므로 고르지 않는다(--any-format이면 고른다)."""
    rows = [trend(f"u{i}", "unboxing_open", "unboxing", 900000 - i) for i in range(3)]  # 조회수가 가장 높다
    rows += [trend(f"h{i}", "curiosity_gap", "haul", 800000 - i) for i in range(3)]
    rows += [trend(f"s{i}", "pain_point", "product_showcase", 1000 + i) for i in range(3)]
    path = tmp_path / "t.jsonl"
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
    ok = draft(hook="pain_point", format="product_showcase", evidence=["yt:s0", "yt:s1", KW])
    run = FakeRun(ok, ok)
    sp.make_plans(path, [KW], tmp_path / "plans", count=2, run=run, now=NOW)
    for _, kwargs in run.calls:
        b = json.loads(kwargs["input"].split("<brief_json>\n")[1].split("\n</brief_json>")[0])
        assert b["combo"] == {"hook": "pain_point", "format": "product_showcase"}
    assert sp.one_photo("question", "how_to") and not sp.one_photo("unboxing_open", "how_to")
    assert not sp.one_photo("question", "haul") and not sp.one_photo("question", "before_after")
    only_bad = tmp_path / "bad.jsonl"
    only_bad.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows[:6]))
    with pytest.raises(ValueError):
        sp.make_plans(only_bad, [KW], tmp_path / "plans2", count=1, run=FakeRun(ok), now=NOW)
    assert sp.make_plans(only_bad, [KW], tmp_path / "plans3", count=1, now=NOW, any_format=True,
                         run=FakeRun(draft(hook="unboxing_open", format="unboxing", evidence=["yt:u0", "yt:u1", KW])))


def test_keyword_format():
    with pytest.raises(ValueError):
        sp.keyword("말차")


class ComboRun:
    """brief의 조합대로 맞는 초안을 돌려준다. 받은 시스템·사용자 프롬프트를 그대로 남긴다."""

    def __init__(self):
        self.calls = []

    def __call__(self, command, **kwargs):
        self.calls.append((command[command.index("--system-prompt") + 1], kwargs["input"]))
        b = json.loads(kwargs["input"].split("<brief_json>\n")[1].split("\n</brief_json>")[0])
        ans = draft(hook=b["combo"]["hook"], format=b["combo"]["format"], evidence=b["evidence_pool"][:2] + [KW])
        out = json.dumps({"type": "result", "subtype": "success", "is_error": False,
                          "result": json.dumps(ans, ensure_ascii=False)})
        return subprocess.CompletedProcess(command, 0, stdout=out, stderr="")


def briefs(run: ComboRun) -> list[dict]:
    return [json.loads(p.split("<brief_json>\n")[1].split("\n</brief_json>")[0]) for _, p in run.calls]


@pytest.fixture
def two_combos(tmp_path):
    """사진 한 장으로 보여 줄 수 있는 조합 둘: 조회가 높은 pain_point·product_showcase, 낮은 question·how_to."""
    rows = [trend(f"s{i}", "pain_point", "product_showcase", 900000 - i) for i in range(3)]
    rows += [trend(f"q{i}", "question", "how_to", 1000 + i) for i in range(3)]
    path = tmp_path / "two.jsonl"
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
    return path


def weekly(folder, week, suggest):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"weekly-{week}.json").write_text(json.dumps({"week": week, "suggest": suggest}))


def test_weekly_suggest_adds_matching_combo_and_cta(tmp_path, two_combos):
    """가장 최근 주(W51)의 제안만 쓴다: hook question과 맞는 조합이 순환 앞에 한 번 더, cta는 brief의 suggest와 안내 한 줄."""
    reports = tmp_path / "reports"
    weekly(reports, "2026-W50", {"hook": "pain_point", "format": None, "cta": "comment"})
    weekly(reports, "2026-W51", {"hook": "question", "format": None, "cta": "search"})
    run = ComboRun()
    sp.make_plans(two_combos, [KW], tmp_path / "plans", count=4, run=run, now=NOW, weekly=reports)
    # 앞으로 옮기기만 하면 q,p,q,p다. 한 번 더 넣어서 순환이 q,p,q라 넷째도 q
    assert [b["combo"]["hook"] for b in briefs(run)] == ["question", "pain_point", "question", "question"]
    assert all(b["suggest"] == {"cta": "search"} for b in briefs(run))
    assert all("suggest.cta는 지난주" in prompt for _, prompt in run.calls)
    run = ComboRun()  # 파일 하나를 줘도 되고, CLI 인자로도 받는다
    assert sp.main([str(two_combos), "--keyword", KW, "--count", "1", "--out", str(tmp_path / "p2"),
                    "--weekly", str(reports / "weekly-2026-W50.json")], run=run) == 0
    assert briefs(run)[0]["combo"]["hook"] == "pain_point" and briefs(run)[0]["suggest"] == {"cta": "comment"}


def test_hook_only_suggest_leaves_prompt_without_cta_hint(tmp_path, two_combos):
    reports = tmp_path / "reports"
    weekly(reports, "2026-W51", {"hook": None, "format": "how_to", "cta": None})
    run = ComboRun()
    sp.make_plans(two_combos, [KW], tmp_path / "plans", count=2, run=run, now=NOW, weekly=reports)
    assert [b["combo"]["format"] for b in briefs(run)] == ["how_to", "product_showcase"]
    assert all("suggest" not in b for b in briefs(run)) and all("suggest.cta" not in p for _, p in run.calls)


def _bad_weekly(tmp_path, name, text):
    folder = tmp_path / name
    folder.mkdir()
    (folder / "weekly-2026-W51.json").write_text(text)
    return folder


@pytest.mark.parametrize("make", [
    lambda t: None,  # 인자 없음
    lambda t: t / "nowhere",  # 없는 경로
    lambda t: (t / "empty").mkdir() or t / "empty",  # 보고가 없는 폴더
    lambda t: _bad_weekly(t, "null", json.dumps({"suggest": {"hook": None, "format": None, "cta": None}})),  # 모두 보류
    lambda t: _bad_weekly(t, "nokey", json.dumps({"week": "2026-W51"})),  # suggest 없음
    lambda t: _bad_weekly(t, "outside", json.dumps({"suggest": {"hook": "unclear", "cta": "subscribe"}})),  # 기획용 값 밖
    lambda t: _bad_weekly(t, "broken", '{"suggest": {"hook": "question"'),  # 깨진 JSON
    lambda t: _bad_weekly(t, "list", "[1, 2]"),  # 객체가 아닌 JSON
    lambda t: _bad_weekly(t, "str", json.dumps({"suggest": "question"})),
])
def test_without_usable_suggest_prompts_are_byte_identical(tmp_path, two_combos, make):
    base = ComboRun()
    sp.make_plans(two_combos, [KW], tmp_path / "base", count=3, run=base, now=NOW)
    run = ComboRun()
    written = sp.make_plans(two_combos, [KW], tmp_path / "plans", count=3, run=run, now=NOW, weekly=make(tmp_path))
    assert len(written) == 3
    assert run.calls == base.calls  # 시스템·사용자 프롬프트가 바이트까지 같다


def test_broken_weekly_warns(tmp_path, caplog):
    folder = _bad_weekly(tmp_path, "broken", "{not json")
    with caplog.at_level("WARNING"):
        assert sp.last_suggest(folder) == {}
    assert "주간 보고를 읽지 못해" in caplog.text
