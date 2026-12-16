"""studio가 devlog를 import하지 않으려고 따로 둔 배지 그림·끝 문구·곡 출처·고정 해시태그가 devlog 원본과 같은지 본다.

harness만 두 쪽을 함께 부를 수 있어 여기서 비교한다. 한쪽만 고치면 실패한다.
"""

from pathlib import Path

import pytest

from devlog import music as devlog_music
from devlog import promoreel
from devlog.frames import YELLOW as DEVLOG_YELLOW
from devlog.hashtags import CORE
from devlog.publish import check_caption
from render.music import _TRACKS
from studio import variants


@pytest.mark.parametrize("text,top,left,size", [
    (variants.BADGE["text"], variants.BADGE["top"], variants.BADGE["left"], variants.BADGE["size"]),
    ("AI 음성", 300, None, 34),
    ("가운데 큰 글자", 900, None, 60),
])
def test_pill_pixels_match_devlog(tmp_path: Path, text, top, left, size):
    ours = variants._pill(text, top, tmp_path / "studio.png", left=left, size=size)
    theirs = promoreel._pill(text, top, tmp_path / "devlog.png", left=left, size=size)
    assert ours.read_bytes() == theirs.read_bytes()


def test_pill_colors_and_end_cta_match_devlog():
    assert variants.YELLOW == DEVLOG_YELLOW
    assert variants.END_CTA == promoreel.END_CTA


def test_every_worker_track_has_same_credit_as_devlog():
    devlog_credits = {t.file: t.credit() for t in devlog_music.TRACKS}
    for mood, (file, _start) in _TRACKS.items():
        assert file in variants.MUSIC_CREDITS, f"{mood} 곡 {file}의 studio 출처가 없다"
        assert variants.MUSIC_CREDITS[file] == devlog_credits[file], file
    assert set(variants.MUSIC_CREDITS) == {file for file, _ in _TRACKS.values()}


def test_variant_tag_line_has_devlog_core_tags():
    """변형 캡션은 같은 계정(@cutpick.devlog)에 올라가므로 게시 규칙(devlog.publish.check_caption)의 고정 해시태그를
    모두 가져야 한다(docs/design/commerce-3a-posting.md D4)."""
    tags = variants.TAGS.split()
    assert all(tag in tags for tag in CORE.split()), f"{variants.TAGS}에 {CORE}가 다 있지 않다"
    lib = variants.load_library()
    for product in lib["product"]:
        check_caption(variants.caption(product, lib["background"][0], "calm"))  # 실패하면 PublishError
