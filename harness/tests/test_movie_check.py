"""movie_check 테스트: 통과하는 결과와 규칙을 어긴 결과. 길이는 실제 FFmpeg로 만든 짧은 영상으로 잰다."""

import hashlib
import json
import subprocess
from datetime import date

import pytest

from harness.checks import movie_check

INFO = {"title": "노을이 머무는 곳", "logline": "폐업을 앞둔 시골 사진관에 마지막 손님이 찾아온다", "tagline": "",
        "lines": [], "watch": "1월 9일 극장 개봉", "ad": False}
TODAY = date(2026, 12, 15)


def board(hook_title: str = "이 사진관, 왜 문을 닫을까?", first: int = 2) -> dict:
    scenes = [{"photo": first, "motion": "zoom_in", "caption": "마지막 손님이 찾아온다", "caption_at": "bottom", "seconds": 5},
              {"photo": 1, "motion": "static", "caption": "", "caption_at": "bottom", "seconds": 5}]
    return {"hook_title": hook_title, "scenes": scenes,
            "end_card": {"title": INFO["title"], "cta": INFO["watch"], "seconds": 3.0}, "music": "calm"}


@pytest.fixture
def result(tmp_path, monkeypatch):
    photo = tmp_path / "poster.png"
    photo.write_bytes(b"png")
    sha = hashlib.sha256(b"png").hexdigest()
    monkeypatch.setattr(movie_check, "load_manifest", lambda: [
        {"id": "p", "kind": "generated", "source": "시험", "license": "ai_generated", "recorded_at": "2026-12-15",
         "path": "poster.png", "sha256": sha}])
    out = tmp_path / "out"
    out.mkdir()

    def piece(n: int, hook: str, seconds: float = 16, sb: dict | None = None, first: int | None = None):
        video = out / f"{n}-{hook}.mp4"
        subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", f"color=black:s=64x112:d={seconds}",
                        "-c:v", "libx264", str(video)], check=True)
        meta = {"movie": INFO, "hook": hook, "storyboard": sb or board(first=first or n + 1), "photos": [{"path": "poster.png", "sha256": sha}]}
        video.with_suffix(".meta.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    return out, piece, tmp_path


def test_three_good_pieces_pass(result):
    out, piece, root = result
    for n, hook in enumerate(("iconic_scene", "curiosity_gap", "question"), 1):
        piece(n, hook)
    r = movie_check.check(out, TODAY, root=root)
    assert r["passed"], r["problems"]


def test_violations_fail_each_metric(result):
    out, piece, root = result
    piece(1, "question", seconds=12)  # 너무 짧다
    piece(2, "question", sb=board("관객 100만이 본 사진관", first=2))  # 훅·첫 사진 겹침, 입력에 없는 숫자
    r = movie_check.check(out, TODAY, root=root)
    assert set(r["failed"]) == {"movie_variants", "movie_hooks_distinct", "movie_first_distinct", "movie_facts",
                                "total_seconds"}


def test_changed_photo_fails_rights(result):
    out, piece, root = result
    for n, hook in enumerate(("iconic_scene", "curiosity_gap", "question"), 1):
        piece(n, hook)
    (root / "poster.png").write_bytes(b"changed")
    r = movie_check.check(out, TODAY, root=root)
    assert r["failed"] == ["rights_manifest"]
