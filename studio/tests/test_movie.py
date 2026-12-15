"""영화 홍보 쇼츠 테스트: 입력 검사, 영화 규칙, 다시 묻기, 3편 만들기. 가짜 claude, 렌더는 가짜로 바꾼다."""

import json
import subprocess
from datetime import date

import pytest
from PIL import Image

from llm.claude_cli import LlmOutputError
from studio import movie

INFO = {"title": "노을이 머무는 곳", "logline": "폐업을 앞둔 시골 사진관에 마지막 손님이 찾아온다",
        "tagline": "기억은 사진보다 오래 남는다", "lines": ["오늘은 문 닫는 날이에요"], "watch": "1월 9일 극장 개봉"}


class FakeRun:
    def __init__(self, *answers):
        self.answers, self.calls = list(answers), []

    def __call__(self, command, **kwargs):
        self.calls.append((command, kwargs))
        text = json.dumps(self.answers.pop(0), ensure_ascii=False)
        out = json.dumps({"type": "result", "subtype": "success", "is_error": False, "result": text})
        return subprocess.CompletedProcess(command, 0, stdout=out, stderr="")


@pytest.fixture(autouse=True)
def login(monkeypatch):
    monkeypatch.delenv("CUTPICK_LLM_AUTH", raising=False)


def board(first: int = 4, **kw) -> dict:
    middle = [p for p in (2, 3, 4) if p != first]
    scenes = [{"photo": first, "motion": "zoom_in", "caption": '"오늘은 문 닫는 날이에요"', "caption_at": "bottom", "seconds": 4},
              {"photo": middle[0], "motion": "pan_left", "caption": "마지막 손님이 찾아온다", "caption_at": "top", "seconds": 4},
              {"photo": middle[1], "motion": "pan_up", "caption": "", "caption_at": "top", "seconds": 4},
              {"photo": 1, "motion": "static", "caption": "", "caption_at": "bottom", "seconds": 5}]
    return {"hook_title": "이 사진관, 왜 문을 닫을까?", "scenes": scenes,
            "end_card": {"title": INFO["title"], "cta": INFO["watch"], "seconds": 3.0}, "music": "calm"} | kw


def folder(tmp_path, stills: int = 3, **info):
    d = tmp_path / "noeul"
    (d / "stills").mkdir(parents=True)
    Image.new("RGB", (60, 80), "orange").save(d / "poster.png")
    for n in range(1, stills + 1):
        Image.new("RGB", (60, 80), "gray").save(d / "stills" / f"{n:02d}.png")
    (d / "movie.json").write_text(json.dumps(INFO | info, ensure_ascii=False), encoding="utf-8")
    return d


def test_load_movie_puts_poster_first_and_checks_counts(tmp_path):
    info, photos = movie.load_movie(folder(tmp_path))
    assert info.title == INFO["title"] and [p.name for p in photos] == ["poster.png", "01.png", "02.png", "03.png"]
    with pytest.raises(ValueError, match="스틸은 3~7장"):
        movie.load_movie(folder(tmp_path / "x", stills=2))
    (tmp_path / "noeul" / "poster.jpg").write_bytes(b"")
    with pytest.raises(ValueError, match="포스터"):
        movie.load_movie(tmp_path / "noeul")


def test_good_board_has_no_fact_problems():
    assert movie.fact_problems(board(), movie.MovieInfo(**INFO)) == []


@pytest.mark.parametrize("changes, expected", [
    ({"end_card": {"title": "노을", "cta": INFO["watch"], "seconds": 3.0}}, "제목"),
    ({"end_card": {"title": INFO["title"], "cta": "12월 31일 개봉", "seconds": 3.0}}, "watch"),
    ({"hook_title": "관객 100만이 본 사진관"}, "숫자 100"),
    ({"hook_title": '"다시는 안 와요"'}, "대사"),
])
def test_fact_problems_catch_made_up_facts(changes, expected):
    found = movie.fact_problems(board(**changes), movie.MovieInfo(**INFO))
    assert any(expected in f for f in found), found


def test_poster_must_be_last_scene_only():
    sb = board()
    sb["scenes"][0]["photo"] = 1
    assert any("포스터" in f for f in movie.fact_problems(sb, movie.MovieInfo(**INFO)))


def test_system_prompt_names_the_hook_with_its_definition():
    text = movie.system_prompt("curiosity_gap")
    assert "curiosity_gap" in text and "결말·정보를 감춰" in text and "$hook" not in text


def test_compose_asks_again_once_then_fails(tmp_path):
    info, photos = movie.load_movie(folder(tmp_path))
    bad = board(hook_title="관객 100만")
    run = FakeRun(bad, board())
    assert movie.compose(info, photos, "question", run=run) == board()
    assert len(run.calls) == 2
    with pytest.raises(LlmOutputError, match="숫자 100"):
        movie.compose(info, photos, "question", run=FakeRun(bad, bad))


def test_compose_tells_and_checks_first_photos_already_used(tmp_path):
    info, photos = movie.load_movie(folder(tmp_path))
    run = FakeRun(board(first=4), board(first=2))
    assert movie.compose(info, photos, "question", run=run, avoid_first={4})["scenes"][0]["photo"] == 2
    assert len(run.calls) == 2 and "사진 4은 다른 편의 첫 장면" in run.calls[0][1]["input"]
    with pytest.raises(LlmOutputError, match="첫 장면 사진 4"):
        movie.compose(info, photos, "question", run=FakeRun(board(first=4), board(first=4)), avoid_first={4})


def test_make_writes_three_hooks_with_meta_and_caption(tmp_path, monkeypatch):
    d = folder(tmp_path)
    monkeypatch.setattr(movie, "rights_problems", lambda photos, today: {})
    monkeypatch.setattr(movie, "load_manifest", lambda: [{"path": str(p), "license": "ai_generated"}
                                                         for p in movie.load_movie(d)[1]])
    monkeypatch.setattr(movie, "render", lambda sb, photos, out: out.parent.mkdir(parents=True, exist_ok=True)
                        or out.write_bytes(b"mp4") or 19.5)
    run = FakeRun(board(first=2), board(first=2), board(first=3), board(first=4))  # 2편이 한 번 겹쳐 다시 묻는다
    assert movie.make(d, tmp_path / "out", run=run, today=date(2026, 12, 15)) == []
    metas = sorted((tmp_path / "out" / "noeul").glob("*.meta.json"))
    assert [json.loads(m.read_text())["hook"] for m in metas] == list(movie.HOOKS)
    meta = json.loads(metas[0].read_text())
    assert (meta["format"], meta["cta"], meta["prompt_ref"]) == ("trailer_teaser", "watch", "movie-promo@v1")
    assert len(meta["photos"]) == 4 and meta["ai_images"] is True
    assert [json.loads(m.read_text())["storyboard"]["scenes"][0]["photo"] for m in metas] == [2, 3, 4]
    first = (tmp_path / "out" / "noeul" / "1-iconic_scene.caption.txt").read_text().splitlines()
    assert first[0].startswith("※") and first[1:] == [INFO["title"], INFO["logline"], INFO["watch"]]
    hooks = [c[0] for c in run.calls]
    assert all("--bare" not in cmd for cmd in hooks)  # 내 로그인 claude(studio 내부 도구)


def test_make_refuses_ad_and_rights_problems_before_anything(tmp_path, monkeypatch):
    with pytest.raises(ValueError, match="공정위"):
        movie.make(folder(tmp_path, ad=True), tmp_path / "out", run=FakeRun())
    monkeypatch.setattr(movie, "rights_problems", lambda photos, today: {"poster.png": ["기록 없음"]})
    with pytest.raises(ValueError, match="권리"):
        movie.make(folder(tmp_path / "b"), tmp_path / "out", run=FakeRun())
    assert not (tmp_path / "out").exists()
