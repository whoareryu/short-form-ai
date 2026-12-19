"""설명 릴스 음성·자막 판정(explainer_check). 받아쓰기는 가짜 단어로 넣는다."""

from harness.checks.explainer_check import EXTRA, evaluate
from harness.checks.promo_check import THRESHOLDS, Word

LINES = [("세 가지만 알면 돼요", 0.12, 1.4), ("하나, 숏폼이 돼요", 1.66, 2.9), ("프로필 링크에서 CutPick 써 보세요", 3.16, 5.0)]


def meta(lines=LINES) -> dict:
    rows = []
    for k, (text, start, end) in enumerate(lines):
        rows.append({"index": k, "text": text, "start": start, "end": end, "shown_from": start,
                     "shown_to": lines[k + 1][1] if k + 1 < len(lines) else end + 1})
    return {"hook": lines[0][0], "big_hook": True, "timeline": {"total": lines[-1][2] + 1, "lines": rows}}


def words(spoken: list[tuple[str, float, float]]) -> list[Word]:
    """문장마다 낱말을 고르게 나눈 가짜 받아쓰기."""
    out = []
    for text, start, end in spoken:
        parts = text.split()
        step = (end - start) / len(parts)
        out += [Word(start + i * step, start + (i + 1) * step, p) for i, p in enumerate(parts)]
    return out


def test_passes_when_voice_matches_lines():
    spoken = [(t.replace("CutPick", "컷픽"), s, e) for t, s, e in LINES]  # 브랜드는 한글로 들려도 같다
    result = evaluate(meta(), words(spoken), 6.0)
    assert result["passed"], result["failed"]
    assert set(result["metrics"]) == {"line_match", "hook_voiced", "max_gap", "sync_offset", "cta_brand",
                                      "total_seconds"}
    assert "cut_beat_offset" in result["not_applicable"]  # 배경음악 없음: 통과로 세지 않는다


def test_thresholds_come_from_promo_check():
    result = evaluate(meta(), words(LINES), 6.0)
    assert {k: result["thresholds"][k] for k in THRESHOLDS} == THRESHOLDS
    assert result["thresholds"]["hook_first"] == EXTRA["hook_first"] == 1.0


def test_fails_late_hook_wrong_line_gap_and_length():
    late = [(LINES[0][0], 1.3, 2.4), ("하나, 전혀 다른 말이에요", 3.5, 4.5), ("프로필 링크에서 써 보세요", 4.8, 6.0)]
    result = evaluate(meta(), words(late), 21.0)
    assert {"hook_voiced", "line_match", "max_gap", "sync_offset", "cta_brand", "total_seconds"} <= set(result["failed"])
