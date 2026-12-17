import json
from datetime import date
from pathlib import Path

from PIL import Image

from devlog import hashtags, music
from devlog import make as make_mod
from devlog.make import caption
from devlog.script import MIN_SCENES, Scene, Script
from devlog.sources import Materials, Picture

TAGS = "#CutPick #개발일지 #숏폼 #릴스 #영상편집"  # 묶음 B


def _materials() -> Materials:
    pics = [Picture("i1", Path("/x/a.jpg"), "worker/out/screens/hook.jpg", (864, 467)),
            Picture("i2", Path("/x/b.jpg"), "만든 숏츠 프레임", (1080, 1920), credit="작가 A, 캠핑 · youtu.be/aaa · CC BY"),
            Picture("i3", Path("/x/c.jpg"), "만든 숏츠 프레임", (1080, 1920), credit="작가 B, 도시 · youtu.be/bbb · CC BY")]
    return Materials(date(2026, 12, 10), 10, [], pics)


def _script(images: list[str | None]) -> Script:
    images = images + [None] * (MIN_SCENES - len(images))
    scenes = [Scene(image=i, card=None if i else "카드", subtitle="자막", seconds=4) for i in images]
    return Script(hook="훅", scenes=scenes, caption="본문이에요.")


def test_caption_uses_chosen_set():
    text = caption(_script(["i1", None, None]), _materials(), music.TRACKS[0], TAGS)
    assert TAGS in text
    assert "#영상편집자동화" not in text


def test_caption_credits_only_used_sources():
    text = caption(_script(["i2", "i1", None]), _materials(), music.TRACKS[0], TAGS)
    assert "작가 A, 캠핑 · youtu.be/aaa · CC BY" in text
    assert "작가 B" not in text
    assert "CutPick으로 편집" in text


def test_caption_without_sources_has_no_source_line():
    text = caption(_script(["i1", None, None]), _materials(), music.TRACKS[0], TAGS)
    assert "원본 영상" not in text


def _stub_heavy(monkeypatch, tmp_path):
    jpg = tmp_path / "still.jpg"
    Image.new("RGB", (8, 8)).save(jpg)
    m = _materials()
    m.commits = ["c"]
    monkeypatch.setattr(make_mod, "gather", lambda root, day, work, run: m)
    monkeypatch.setattr(make_mod, "write_script", lambda m, run: _script([None, None, None]))
    monkeypatch.setattr(make_mod, "picture_for", lambda *a: Image.new("RGB", (8, 8)))
    monkeypatch.setattr(make_mod.frames, "scene_still", lambda *a, **k: jpg)
    monkeypatch.setattr(make_mod.frames, "end_still", lambda *a: jpg)
    monkeypatch.setattr(make_mod.music, "path", lambda t: jpg)
    monkeypatch.setattr(make_mod.video, "build_command", lambda *a: ["ffmpeg"])


def _tag_lines(out):
    return [l for l in (out / "caption.txt").read_text(encoding="utf-8").splitlines() if l.startswith("#CutPick")]


def test_make_records_set_and_reuses_it_on_rerun(monkeypatch, tmp_path):
    _stub_heavy(monkeypatch, tmp_path)
    base = tmp_path / "out"
    out = base / "2026-12-11"
    make_mod.make(date(2026, 12, 11), out, run=lambda *a, **k: None)
    first = _tag_lines(out)
    chosen = json.loads((out / "hashtags.json").read_text(encoding="utf-8"))
    assert first == [hashtags.tag_line(chosen["set"])] and chosen["tags"] == first[0]
    # 다른 날 게시 기록이 쌓여 같은 날 다시 골랐다면 달라질 상황에서도 그대로
    other = base / "2026-12-09"
    other.mkdir()
    (other / "hashtags.json").write_text(json.dumps({"set": chosen["set"], "tags": ""}))
    (other / "published.json").write_text(json.dumps({"media_id": "M0"}))
    make_mod.make(date(2026, 12, 11), out, run=lambda *a, **k: None)
    assert _tag_lines(out) == first
    assert json.loads((out / "hashtags.json").read_text(encoding="utf-8")) == chosen
    assert not (out / "hashtag-sets.json").exists()  # 상태 파일은 out이 아니라 out.parent 기준


def test_picture_for_draws_explain_card():
    from devlog.make import picture_for
    from devlog.script import Explain
    ex = Explain.model_validate({"kind": "steps", "title": "흐름", "items": ["올리기", "받기"]})
    from devlog.frames import FG_H, FG_W
    img = picture_for("card:explain", None, 2, None, ex)
    assert img.size == (FG_W, FG_H)
