"""3A 판정 테스트: 가짜 posts.json·gate.jsonl·게시 폴더로 위반 사례(검사 기록 없는 게시, pass 거짓만, 게시 뒤 sha256
다름, 같은 날 변형 두 편, 6편뿐)가 실패하고 정상 7편이 통과하는지 본다."""

import hashlib
import json
from datetime import date, timedelta

import pytest

from harness.checks import post_check as pc

SINCE = "2026-12-20"
TODAY = "2026-12-30"


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def days(n: int, start: str = SINCE) -> list[str]:
    return [(date.fromisoformat(start) + timedelta(days=k)).isoformat() for k in range(n)]


def publish(base, day, source, gate=True, gate_pass=True, **extra):
    """게시 폴더 beforeafter/<날짜>/에 영상·캡션을 두고 posts.json에 기록, gate.jsonl에 검사 기록 한 줄."""
    folder = base / "beforeafter" / day
    folder.mkdir(parents=True, exist_ok=True)
    video, caption = f"video {source}".encode(), f"캡션 {source}\n#CutPick #개발일지\n"
    (folder / "reel.mp4").write_bytes(video)
    (folder / "caption.txt").write_text(caption, encoding="utf-8")
    posts = base / "posts.json"
    records = json.loads(posts.read_text(encoding="utf-8")) if posts.exists() else []
    records.append({"date": day, "kind": "beforeafter", "media_id": f"m-{day}-{source}", "source": source, **extra})
    posts.write_text(json.dumps(records, ensure_ascii=False), encoding="utf-8")
    if gate:
        line = {"at": f"{day}T07:10:00+09:00", "batch": "20261220-0100", "row": source[4:], "source": source,
                "pass": gate_pass, "failed": [] if gate_pass else ["total_seconds"], "metrics": {},
                "video_sha256": sha(video), "caption_sha256": sha(caption.encode())}
        with (base / "gate.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps(line, ensure_ascii=False) + "\n")
    return folder


@pytest.fixture
def base(tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    for k, day in enumerate(days(7)):
        publish(out, day, f"var-r{k:02d}")
    return out


def run(base, **kw):
    return pc.check(base, since=kw.pop("since", SINCE), today=kw.pop("today", TODAY), **kw)


def test_seven_gated_posts_pass(base):
    r = run(base)
    assert r["passed"] is True and r["failed"] == []
    assert r["metrics"]["posts_published"]["value"] == 7
    assert r["metrics"]["posts_ungated"]["value"] == 0
    assert r["metrics"]["daily_extra"]["value"] == 1


def test_only_six_posts_fails(tmp_path):
    for k, day in enumerate(days(6)):
        publish(tmp_path, day, f"var-r{k:02d}")
    r = run(tmp_path)
    assert r["failed"] == ["posts_published"] and r["metrics"]["posts_published"]["value"] == 6


def test_removed_and_old_and_other_sources_are_not_published(base):
    publish(base, "2026-12-19", "var-old")  # since 앞
    publish(base, days(1, "2026-12-27")[0], "ba-x")  # 변형 아님
    records = json.loads((base / "posts.json").read_text(encoding="utf-8"))
    records[0]["removed_at"] = "2026-12-21T10:00:00+09:00"
    (base / "posts.json").write_text(json.dumps(records), encoding="utf-8")
    r = run(base)
    assert r["metrics"]["posts_published"]["value"] == 6
    assert "posts_published" in r["failed"]


def test_post_without_gate_record_fails(base):
    publish(base, "2026-12-27", "var-nogate", gate=False)
    r = run(base)
    assert r["failed"] == ["posts_ungated"]
    assert r["metrics"]["posts_ungated"]["value"] == 1
    assert "var-nogate" in json.dumps(r["metrics"]["posts_ungated"]["posts"], ensure_ascii=False)


def test_post_with_only_failed_gate_record_fails(base):
    publish(base, "2026-12-27", "var-bad", gate_pass=False)
    assert run(base)["failed"] == ["posts_ungated"]


def test_video_changed_after_gate_fails(base):
    (base / "beforeafter" / days(1)[0] / "reel.mp4").write_bytes(b"other video")
    r = run(base)
    assert r["failed"] == ["posts_ungated"]


def test_caption_changed_after_gate_fails(base):
    (base / "beforeafter" / days(1)[0] / "caption.txt").write_text("바뀐 캡션\n", encoding="utf-8")
    assert run(base)["failed"] == ["posts_ungated"]


def test_missing_posted_files_fail(base):
    (base / "beforeafter" / days(1)[0] / "reel.mp4").unlink()
    assert run(base)["failed"] == ["posts_ungated"]


def test_removed_post_still_counts_for_ungated(base):
    publish(base, "2026-12-27", "var-nogate", gate=False, removed_at="2026-12-27T13:00:00+09:00")
    r = run(base)
    assert r["metrics"]["posts_published"]["value"] == 7
    assert r["failed"] == ["posts_ungated"]


def test_two_variants_on_one_day_fail(base):
    publish(base, days(1)[0], "var-twin")
    r = run(base)
    assert "daily_extra" in r["failed"]
    assert r["metrics"]["daily_extra"]["var_max"] == 2


def test_two_beforeafter_posts_on_one_day_fail(base):
    publish(base, days(1)[0], "promo-x")
    r = run(base)
    assert "daily_extra" in r["failed"]  # 같은 게시 폴더를 덮어써 그날 변형의 sha256도 어긋난다
    assert r["metrics"]["daily_extra"]["var_max"] == 1 and r["metrics"]["daily_extra"]["beforeafter_max"] == 2


def test_devlog_kind_does_not_count_for_daily_extra(base):
    records = json.loads((base / "posts.json").read_text(encoding="utf-8"))
    records.append({"date": days(1)[0], "kind": "devlog", "media_id": "d1", "source": None})
    (base / "posts.json").write_text(json.dumps(records), encoding="utf-8")
    assert run(base)["passed"] is True


def test_posts_after_check_date_are_not_counted(base):
    assert run(base, today=days(6)[-1])["metrics"]["posts_published"]["value"] == 6


def test_empty_base_fails(tmp_path):
    r = run(tmp_path)
    assert r["failed"] == ["posts_published"]


def test_main_json_and_exit_code(base, tmp_path, capsys):
    out = tmp_path / "r.json"
    assert pc.main(["--base", str(base), "--since", SINCE, "--date", TODAY, "--json", str(out)]) == 0
    assert json.loads(out.read_text(encoding="utf-8"))["passed"] is True
    capsys.readouterr()
    publish(base, "2026-12-27", "var-nogate", gate=False)
    assert pc.main(["--base", str(base), "--since", SINCE, "--date", TODAY]) == 1
    assert json.loads(capsys.readouterr().out)["failed"] == ["posts_ungated"]
