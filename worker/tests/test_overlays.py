"""render 덧씌우기 PNG와 FFmpeg 명령 테스트. 영상을 만들지 않는다."""

from pathlib import Path

import pytest
from PIL import Image

from media.probe import MediaInfo
from render.compose import build_command
import render.overlays as overlays
from render import safezone as sz
from render.overlays import (HOOK_BAND, STICKER_TAGS, YELLOW, end_card_png, highlight_pngs, hook_title_png,
                             sticker_png, subtitle_png)

W, H = 1080, 1920


def alpha_bbox(path: Path):
    return Image.open(path).getchannel("A").getbbox()


def white_bbox(img: Image.Image):
    """흰 글자 픽셀이 차지하는 범위."""
    return Image.eval(img.convert("L"), lambda v: 255 if v > 200 else 0).getbbox()


def test_subtitle_png_size_and_alpha(tmp_path):
    png = subtitle_png("그래서 제가\n사표를 냈어요", ["사표"], tmp_path / "s.png")
    img = Image.open(png)
    assert img.size == (W, H) and img.mode == "RGBA"
    assert sz.problems(alpha_bbox(png)) == []  # 그림자까지 안전 영역 안
    assert sz.problems(opaque_bbox(png), caption=True) == []  # 글자·테두리는 자막 띠(980~1120) 안


def opaque_bbox(png: Path):
    """글자·테두리(불투명) 픽셀 범위. 흐린 그림자의 옅은 끝은 뺀다."""
    return Image.open(png).getchannel("A").point(lambda a: 255 if a > 128 else 0).getbbox()


def test_subtitle_has_thick_outline_and_soft_shadow(tmp_path):
    # 흐리거나 복잡한 배경에서도 읽히게: 테두리와 그림자가 글자 밖으로 충분히 퍼지고, 그림자는 반투명이다
    img = Image.open(subtitle_png("그래서 제가\n사표를 냈어요", [], tmp_path / "s.png"))
    white = white_bbox(img)
    alpha = img.getchannel("A")
    assert alpha.getbbox()[3] - white[3] >= 16
    soft = sum(1 for a in alpha.tobytes() if 0 < a < 200)
    assert soft > 5000


def test_subtitle_emphasis_word_is_yellow(tmp_path):
    def yellow(png):
        data = Image.open(png).tobytes()
        return sum(1 for i in range(0, len(data), 4) if data[i:i + 4] == bytes((0xF2, 0xC1, 0x4E, 255)))

    assert yellow(subtitle_png("사표를 냈어요", ["사표"], tmp_path / "a.png")) > 0
    assert yellow(subtitle_png("사표를 냈어요", ["표를"], tmp_path / "b.png")) == 0  # 낱말 앞부분만 맞는다
    assert yellow(subtitle_png("사표를 냈어요", [], tmp_path / "c.png")) == 0


def yellow_boxes(png: Path):
    """노란색(말하는 낱말 바탕, 강조 단어) 픽셀이 차지하는 범위."""
    import numpy as np

    rgba = np.asarray(Image.open(png))
    ys, xs = np.nonzero((rgba == np.array(YELLOW, np.uint8)).all(axis=2))
    return (xs.min(), ys.min(), xs.max() + 1, ys.max() + 1) if len(xs) else None


def test_highlight_pngs_one_per_word_with_moving_yellow_box(tmp_path):
    pngs = highlight_pngs("가나 다라 마바", [], [[1.2, 1.5], [1.8, 2.0], [2.5, 2.9]], 1.0, 3.0, tmp_path / "sub-0")
    assert [(p.name, a, b) for p, a, b in pngs] == [("sub-0-0.png", 1.0, 1.8), ("sub-0-1.png", 1.8, 2.5),
                                                  ("sub-0-2.png", 2.5, 3.0)]  # 빈틈 없이 앞 장을 늘린다
    boxes = [yellow_boxes(p) for p, _, _ in pngs]
    for png, box in zip([p for p, _, _ in pngs], boxes):
        img = Image.open(png)
        assert img.size == (W, H) and img.mode == "RGBA"
        assert sz.problems(alpha_bbox(png)) == []  # 그림자까지 안전 영역 안
        assert sz.problems(opaque_bbox(png), caption=True) == []  # 글자·노란 바탕은 자막 띠 안
        assert box is not None and box[2] - box[0] < W / 3  # 낱말 하나만 칠한다
    centers = [(b[0] + b[2]) / 2 for b in boxes]
    assert centers[0] < W / 2 - 100 and abs(centers[1] - W / 2) < 40 and centers[2] > W / 2 + 100  # k번째 낱말 자리


def test_highlight_word_wins_over_emphasis_and_emoji_is_not_a_word(tmp_path):
    pngs = highlight_pngs("사표를 🎉 냈어요", ["사표"], [[0, 1], [1, 1.5], [1.5, 2]], 0, 2, tmp_path / "s")
    assert [(a, b) for _, a, b in pngs] == [(0, 1.5), (1.5, 2)]  # 이모지만 있는 낱말은 앞 장이 덮는다
    assert yellow_boxes(pngs[1][0])[2] > W / 2  # 둘째 장은 "냈어요"
    assert highlight_pngs("🎉", [], [[0, 1]], 0, 1, tmp_path / "e") == []


def test_highlight_same_time_words_skip_empty_span(tmp_path):
    pngs = highlight_pngs("가 나 다", [], [[0, 0], [0, 0.5], [0.5, 1]], 0, 1, tmp_path / "z")
    assert [(p.name, a, b) for p, a, b in pngs] == [("z-1.png", 0, 0.5), ("z-2.png", 0.5, 1)]


def test_hook_title_long_text_fits_two_lines(tmp_path):
    text = "퇴사하고 첫 달에 생긴 일을 전부 말해 드립니다 진짜로 이건 꼭 끝까지 보세요"[:40]
    assert len(text) == 40
    box = alpha_bbox(hook_title_png(text, tmp_path / "h.png"))
    assert box == (sz.SAFE_LEFT, sz.SAFE_TOP, sz.SAFE_RIGHT, sz.SAFE_TOP + HOOK_BAND[1] - HOOK_BAND[0])  # 띠는 안전 영역 안
    assert sz.problems(box) == []



def test_hook_title_band_moves_to_top(tmp_path):
    top = 900
    left, band_top, right, bottom = alpha_bbox(hook_title_png("얼굴을 피한 훅", tmp_path / "h.png", top))
    assert (band_top, bottom) == (top, top + HOOK_BAND[1] - HOOK_BAND[0])

def test_hook_title_long_word_does_not_overflow_width(tmp_path):
    # 띠는 화면 폭 전체이므로 글자(흰색) 픽셀이 여백 안에 있는지 본다
    box = white_bbox(Image.open(hook_title_png("가" * 40, tmp_path / "h.png")))
    assert box is not None and box[0] >= 40 and box[2] <= W - 40


def test_end_card_png_handles_emoji_and_long_url(tmp_path):
    url = "https://example.com/" + "a" * 80
    png = end_card_png("🎬 " + url, tmp_path / "e.png")
    img = Image.open(png)
    assert img.size == (W, H)
    white = white_bbox(img)
    assert white is not None and white[0] >= 40 and white[2] <= W - 40
    # 글꼴에 없는 이모지는 빈 상자로 그리지 않고 뺀다
    assert img.tobytes() == Image.open(end_card_png(url, tmp_path / "f.png")).tobytes()


def test_overlays_follow_reels_safe_zone_guide(tmp_path):
    # 16:9 원본은 폭 1080, 높이 608로 y 656~1264에 놓인다. 훅 제목은 그 위에 두고, 자막은 가이드대로 자막 띠
    # (980~1120)에 둔다(사용자 결정 2026-12-27, 그전에는 원본 아래 1264~에 두었다). 사용자가 길게 고친 두 줄 자막도 띠 안
    fg_top = (H - 608) // 2
    hook = alpha_bbox(hook_title_png("퇴사하고 첫 달에 생긴 일을 전부 말해 드립니다 진짜로", tmp_path / "h.png"))
    assert hook[3] <= fg_top and sz.problems(hook) == []
    for k, text in enumerate(["그래서 제가 정말로 오랫동안\n고민하다가 사표를 냈어요", "사표를 냈어요"]):
        png = subtitle_png(text, ["사표"], tmp_path / f"s{k}.png")
        assert sz.problems(alpha_bbox(png)) == [] and sz.problems(opaque_bbox(png), caption=True) == []
    end = Image.open(end_card_png("자세한 이야기는 프로필 링크에서 확인하세요 https://example.com/very/long/link/path",
                                  tmp_path / "e.png"))
    assert sz.problems(white_bbox(end)) == []  # 어두운 바탕(화면 전체) 위 글자만 안전 영역 안


def test_build_command_uses_hw_encoder_and_threads():
    info = MediaInfo(duration=10, width=1920, height=1080, rotation=0, has_audio=True)
    edl = {"cuts": [{"start": 1, "end": 3}, {"start": 5, "end": 7}]}
    cmd = build_command(Path("in.mp4"), info, edl, [(Path("a.png"), 0.0, 4.0), (Path("b.png"), 2.0, 4.0)],
                        Path("out.mp4"))
    assert "h264_videotoolbox" in cmd or "h264_nvenc" in cmd or "libx264" in cmd
    assert cmd[cmd.index("-threads") + 1] == "4"
    graph = cmd[cmd.index("-filter_complex") + 1]
    assert "enable='between(t,0.000,4.000)'" in graph and "enable='between(t,2.000,4.000)'" in graph
    assert "concat=n=2:v=1:a=1" in graph
    assert "crop=606:1080" not in graph  # 가로 영상의 가운데만 자르지 않는다
    # 숏폼 훅 띠 아래와 1280 사이(1080×770)에 들어가게 줄여 흐린 배경 위에(위치는 test_render_handler가 화소로 확인)
    assert "scale=1080:770:force_original_aspect_ratio=decrease" in graph and "boxblur" in graph


def test_build_command_keeps_millisecond_times_in_long_videos():
    # 유효 숫자 6자리(:g)면 1234.5678이 1234.57로 뭉개진다
    info = MediaInfo(duration=2000, width=1920, height=1080, rotation=0, has_audio=True)
    graph = build_command(Path("in.mp4"), info, {"cuts": [{"start": 1234.5678, "end": 1250.0004}]},
                          [(Path("a.png"), 0.0, 15.4326)], Path("out.mp4"))
    graph = graph[graph.index("-filter_complex") + 1]
    assert "1234.568" in graph and "1250.000" in graph and "between(t,0.000,15.433)" in graph


def test_build_command_portrait_still_crops():
    info = MediaInfo(duration=10, width=1080, height=2000, rotation=0, has_audio=False)
    graph = build_command(Path("in.mp4"), info, {"cuts": [{"start": 0, "end": 2}]}, [], Path("out.mp4"))
    graph = graph[graph.index("-filter_complex") + 1]
    assert "crop=1080:1920" in graph and "boxblur" not in graph


@pytest.fixture
def fake_stickers(tmp_path, monkeypatch):
    """받은 그림 대신 불투명 빨간 정사각형(256px) 그림을 둔다. 그림 파일이 없는 CI에서도 돈다."""
    folder = tmp_path / "stickers"
    folder.mkdir()
    for tag in STICKER_TAGS:
        Image.new("RGBA", (256, 256), (255, 0, 0, 255)).save(folder / f"{tag}.png")
    monkeypatch.setattr(overlays, "STICKER_DIR", folder)
    return folder


def test_sticker_png_puts_picture_at_its_place(fake_stickers, tmp_path):
    png = sticker_png("laugh", 0.8, 0.32, 0.5, tmp_path / "st.png")
    img = Image.open(png)
    assert img.size == (W, H) and img.mode == "RGBA"
    # 한 변 128px, 가운데 (864, 614.4)
    assert alpha_bbox(png) == (800, 550, 928, 678)
    assert img.getpixel((864, 614)) == (255, 0, 0, 255)
    assert img.getpixel((799, 614))[3] == 0 and img.getpixel((864, 549))[3] == 0


def test_sticker_png_is_pushed_inside_safe_zone(fake_stickers, tmp_path):
    """오른쪽 아래 구석(버튼 줄·설명 글 자리)을 고른 스티커도 안전 영역 안으로 밀어 넣는다."""
    box = alpha_bbox(sticker_png("laugh", 0.97, 0.95, 1, tmp_path / "corner.png"))
    assert box == (928 - 256, 1600 - 256, 928, 1600) and sz.problems(box) == []


def test_full_frame_sticker_sits_right_above_caption_band(fake_stickers, tmp_path):
    """리프레이밍·세로 원본 스티커(plan STICKER_Y_FULL, scale 0.7)는 자막 띠 바로 위: 안전 영역 안, 눈높이 띠·자막과 안 겹침."""
    from runner.handlers.plan import STICKER_SCALE, STICKER_X, STICKER_Y_FULL

    box = alpha_bbox(sticker_png("laugh", STICKER_X, STICKER_Y_FULL, STICKER_SCALE, tmp_path / "full.png"))
    assert box == (749, 780, 928, 959)
    assert sz.problems(box, eyes=True) == [] and 940 <= box[3] <= 970
    sub = alpha_bbox(subtitle_png("그래서 제가 사표를 냈어요", [], tmp_path / "s.png"))
    assert box[3] <= sub[1]  # 자막 그림자 윗끝보다 위


def test_sticker_png_rejects_unknown_tag_and_missing_picture(fake_stickers, tmp_path):
    with pytest.raises(ValueError, match="sparkle"):
        sticker_png("sparkle", 0.5, 0.5, 1, tmp_path / "a.png")
    (fake_stickers / "fire.png").unlink()
    with pytest.raises(FileNotFoundError, match="fetch_stickers"):
        sticker_png("fire", 0.5, 0.5, 1, tmp_path / "b.png")


@pytest.mark.parametrize("text", [
    "그래서 제가 회사에 사표를 던지고 나왔습니다 그날 무슨 일이 있었냐면요 정말 아무도 몰랐어요",
    "가는 식당마다 손님은 우리뿐이거나 다른 손님이 몇 명뿐이었어요",
    "As far as I can remember, our family does not like the ocean, just like most of the Chinese people.",
    "Kervavets offers 30km of slopes with a great mix of difficulties and 8km of black runs",
])
def test_plan_subtitle_chunks_render_on_one_line(text):
    """plan이 나눈 한 줄 자막(글자 수 16 + 렌더 폭)이 한글·영어 모두 두 자막 모양에서 줄지도 접히지도 않는다."""
    from plan.subtitles import chunk_sentence
    from render.overlays import HIGHLIGHT_SIZE, SUB_MAX_W, _fit, subtitle_fits
    from runner.handlers.plan import SUBTITLE_LINES

    cues = chunk_sentence(text, 0.0, 20.0, None, max_lines=SUBTITLE_LINES, fits=subtitle_fits)
    assert " ".join(c.text for c in cues) == " ".join(text.split())  # 글자를 버리지 않는다
    for c in cues:
        assert "\n" not in c.text
        for size in (HIGHLIGHT_SIZE, 80):  # 하이라이트·풀자막 시작 크기
            font, lines = _fit(c.text, SUB_MAX_W, 2, size, 48)
            assert (lines, font.size) == ([c.text], size)


def test_char_count_alone_wraps_korean_on_screen():
    # 고치기 전 문제를 고정한다: 한글 16자 한 줄은 하이라이트 크기에서 화면 폭을 넘어 접힌다
    from render.overlays import subtitle_fits
    assert not subtitle_fits("형편이 되면 서양으로 보내고요")
    assert not subtitle_fits("형편이 되면 서양으로")  # 자막 폭 756(안전 영역 안)에서는 10자도 넘친다
    assert subtitle_fits("형편이 되면 서양")
