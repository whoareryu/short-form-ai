from datetime import date
from pathlib import Path

from devlog import music
from devlog.make import caption
from devlog.script import MIN_SCENES, Scene, Script
from devlog.sources import Materials, Picture

HASHTAGS = "#CutPick #영상편집자동화 #숏폼편집 #모자이크편집 #개발일지"


def _materials() -> Materials:
    pics = [Picture("i1", Path("/x/a.jpg"), "worker/out/screens/hook.jpg", (864, 467)),
            Picture("i2", Path("/x/b.jpg"), "만든 숏츠 프레임", (1080, 1920), credit="작가 A, 캠핑 · youtu.be/aaa · CC BY"),
            Picture("i3", Path("/x/c.jpg"), "만든 숏츠 프레임", (1080, 1920), credit="작가 B, 도시 · youtu.be/bbb · CC BY")]
    return Materials(date(2026, 12, 10), 10, [], pics)


def _script(images: list[str | None]) -> Script:
    images = images + [None] * (MIN_SCENES - len(images))
    scenes = [Scene(image=i, card=None if i else "카드", subtitle="자막", seconds=4) for i in images]
    return Script(hook="훅", scenes=scenes, caption="본문이에요.")


def test_caption_uses_fixed_hashtags():
    text = caption(_script(["i1", None, None]), _materials(), music.TRACKS[0])
    assert HASHTAGS in text
    assert "#1인개발" not in text and "#devlog" not in text


def test_caption_credits_only_used_sources():
    text = caption(_script(["i2", "i1", None]), _materials(), music.TRACKS[0])
    assert "작가 A, 캠핑 · youtu.be/aaa · CC BY" in text
    assert "작가 B" not in text
    assert "CutPick으로 편집" in text


def test_caption_without_sources_has_no_source_line():
    text = caption(_script(["i1", None, None]), _materials(), music.TRACKS[0])
    assert "원본 영상" not in text
