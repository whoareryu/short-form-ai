"""README 진행 현황 도구 테스트: 가짜 PR 목록으로 돌고 gh·네트워크는 부르지 않는다."""

import json
import re
from datetime import date
from pathlib import Path

import pytest

from harness.tools import update_readme_progress as up

TODAY = date(2026, 12, 18)
README = "# 제목\n\n허브: [루트](CLAUDE.md)\n\n앞 글\n\n<!-- progress:start -->\n옛 내용\n<!-- progress:end -->\n\n뒤 글\n"


def pr(n: int, merged: str, title: str = "") -> dict:
    return {"number": n, "title": title or f"feat: 기능 {n}", "mergedAt": merged}


def write(tmp_path: Path, text: str = README) -> Path:
    path = tmp_path / "README.md"
    path.write_text(text, encoding="utf-8")
    return path


def test_day_count_total_and_recent_window():
    prs = [
        pr(1, "2026-12-01T03:00:00Z"),
        pr(2, "2026-12-11T14:59:59Z"),  # 한국 12-11 23:59, 창 밖
        pr(3, "2026-12-11T15:00:00Z"),  # 한국 12-12 00:00, 창 안
        pr(4, "2026-12-18T14:00:00Z"),  # 한국 12-18 23:00, 창 안
        pr(5, "2026-12-18T15:30:00Z"),  # 한국 12-19, 오늘 뒤라 뺀다
    ]
    body = up.render(prs, TODAY)
    assert "18일째" in body
    assert "머지된 PR 5개" in body
    assert "2026-12-12 ~ 2026-12-18" in body
    nums = re.findall(r"\[#(\d+)\]", body)
    assert nums == ["4", "3"]  # 번호 큰 순


def test_recent_capped_at_15():
    prs = [pr(n, "2026-12-17T00:00:00Z") for n in range(1, 21)]
    body = up.render(prs, TODAY)
    nums = re.findall(r"\[#(\d+)\]", body)
    assert len(nums) == 15 and nums[0] == "20" and nums[-1] == "6"
    assert "그 밖에 5개" in body


def test_no_recent():
    body = up.render([pr(1, "2026-12-01T00:00:00Z")], TODAY)
    assert "머지된 PR 0개." in body and "[#" not in body


def test_title_cannot_become_link_or_tag():
    body = up.render([pr(7, "2026-12-17T00:00:00Z", "fix: [x](docs/a.md) #태그 <b>")], TODAY)
    line = next(l for l in body.splitlines() if "#7" in l)
    rest = line.split(") ", 1)[1]
    assert not re.search(r"\[[^\]\n]*\]\(", rest)  # 링크로 읽히지 않는다
    assert "\\#태그" in rest and "\\<b\\>" in rest


def test_only_block_changes_and_idempotent(tmp_path):
    path = write(tmp_path)
    prs = [pr(9, "2026-12-17T00:00:00Z")]
    assert up.update(path, prs, TODAY) is True
    text = path.read_text(encoding="utf-8")
    assert text.startswith("# 제목\n\n허브: [루트](CLAUDE.md)\n\n앞 글\n\n<!-- progress:start -->\n")
    assert text.endswith("<!-- progress:end -->\n\n뒤 글\n")
    assert "옛 내용" not in text
    mtime = path.stat().st_mtime_ns
    assert up.update(path, prs, TODAY) is False  # 같은 입력이면 쓰지 않는다
    assert path.stat().st_mtime_ns == mtime
    assert path.read_text(encoding="utf-8") == text


def test_missing_markers_fail(tmp_path):
    path = write(tmp_path, "# 제목\n")
    with pytest.raises(ValueError):
        up.update(path, [], TODAY)


def test_main_offline(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(up, "fetch_prs", lambda repo: pytest.fail("오프라인 입력이 있으면 gh를 부르지 않는다"))
    path = write(tmp_path)
    prs_file = tmp_path / "prs.json"
    prs_file.write_text(json.dumps([pr(1, "2026-12-18T00:00:00Z")]), encoding="utf-8")
    args = ["--readme", str(path), "--today", "2026-12-18", "--prs-json", str(prs_file), "--repo", "o/r"]
    assert up.main(args) == 0
    assert "고쳤다" in capsys.readouterr().out
    assert "(https://github.com/o/r/pull/1)" in path.read_text(encoding="utf-8")
    assert up.main(args) == 0
    assert "그대로다" in capsys.readouterr().out
