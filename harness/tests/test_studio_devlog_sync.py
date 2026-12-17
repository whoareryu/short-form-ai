"""studio가 devlog를 import하지 않으려고 따로 둔 배지 그림·끝 문구·고정 해시태그가 devlog 원본과 같은지, 두 쪽 모두
배경음악 출처 줄이 없는지(배경음악을 넣지 않는다, 2026-12-17) 본다.

harness만 두 쪽을 함께 부를 수 있어 여기서 비교한다. 한쪽만 고치면 실패한다.
"""

from pathlib import Path

import pytest

from devlog import promoreel, reelqueue, variantqueue
from devlog.frames import YELLOW as DEVLOG_YELLOW
from devlog.hashtags import CORE
from devlog.publish import check_caption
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


def test_neither_caption_has_a_music_line():
    lib = variants.load_library()
    c = promoreel.Concept.model_validate({"brand": "달무리", "product": "유자차", "prompt": "달무리 유자차를 소개해요. 따뜻해요.",
                                          "shots": ["a cup of yuzu tea on a table"] * 3, "caption": "따뜻한 유자차예요."})
    for text in (variants.caption(lib["product"][0], lib["background"][0]), promoreel.caption(c, 3)):
        assert "🎵" not in text and "음악" not in text


def test_variant_tag_line_has_devlog_core_tags():
    """변형 캡션은 같은 계정(@cutpick.devlog)에 올라가므로 게시 규칙(devlog.publish.check_caption)의 고정 해시태그를
    모두 가져야 한다(docs/design/commerce-3a-posting.md D4)."""
    tags = variants.TAGS.split()
    assert all(tag in tags for tag in CORE.split()), f"{variants.TAGS}에 {CORE}가 다 있지 않다"
    lib = variants.load_library()
    for product in lib["product"]:
        check_caption(variants.caption(product, lib["background"][0]))  # 실패하면 PublishError


def test_used_rows_reads_same_queue_and_posts_as_reelqueue(tmp_path: Path):
    """studio.variants.used_rows(파일 직접 읽기)가 variantqueue가 건너뛰는 원본(queued | posted)과 gate.jsonl 검사
    실패 행(variantqueue.judged의 pass 거짓)을 같게 본다."""
    assert variants.VAR == reelqueue.VAR and reelqueue.FAILED == "failed"
    assert (variants.QUEUE_FILES, variants.QUEUE_KEYS) == (reelqueue._FILES, reelqueue._KEYS)
    (tmp_path / "queue" / reelqueue.FAILED / "var-f-1").mkdir(parents=True)
    for folder, name, source in [("queue/var-a-1", "meta.json", "var-a"), ("queue/promo-x-1", "meta.json", "promo-x"),
                                 (f"queue/{reelqueue.FAILED}/var-f-1", "meta.json", "var-f"),
                                 (f"{reelqueue.POSTED}/2026-12-20", "published.json", "var-c")]:
        (tmp_path / folder).mkdir(parents=True, exist_ok=True)
        for f in ("reel.mp4", "caption.txt"):
            (tmp_path / folder / f).write_text("x", encoding="utf-8")
        (tmp_path / folder / name).write_text(
            f'{{"source": "{source}", "short_id": "1", "made_at": "2026-12-16T00:00:00+09:00"}}', encoding="utf-8")
    for name, files in [("var-broken-1", {"meta.json": "{not json"}), ("var-list-1", {"meta.json": '["var-l"]'}),
                        ("var-nokey-1", {"meta.json": '{"source": "var-k"}'}),
                        ("var-half-1", {"meta.json": '{"source": "var-h", "short_id": "1", "made_at": "t"}'})]:
        (tmp_path / "queue" / name).mkdir(parents=True)  # 깨진 meta, dict 아닌 meta, 키 빠짐, 덜 쓴 항목
        if name != "var-half-1":
            files |= {"reel.mp4": "x", "caption.txt": "x"}
        for f, text in files.items():
            (tmp_path / "queue" / name / f).write_text(text, encoding="utf-8")
    (tmp_path / reelqueue.POSTS).write_text('[{"source": "var-b"}, {"source": "ba-x"}]', encoding="utf-8")
    (tmp_path / variantqueue.GATE_LOG).write_text(
        '{"batch": "1", "row": "g", "source": "var-g", "pass": false}\n'
        '{"batch": "1", "row": "a", "source": "var-a", "pass": true}\nnot json\n', encoding="utf-8")
    failed = {x["source"] for x in variantqueue.judged(tmp_path).values() if x.get("pass") is not True}
    theirs = reelqueue.queued_sources(tmp_path) | reelqueue.posted_sources(tmp_path) | failed
    assert {variants.VAR + r for r in variants.used_rows(tmp_path)} == {s for s in theirs if s.startswith(reelqueue.VAR)}
    assert variants.used_rows(tmp_path) == {"a", "b", "c", "g"}  # 실패해 옮긴 var-f는 둘 다 세지 않는다
