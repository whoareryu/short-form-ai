"""render 덧씌우기 PNG와 FFmpeg 명령 테스트. 영상을 만들지 않는다."""

from pathlib import Path

from PIL import Image

from media.probe import MediaInfo
from render.compose import build_command
from render.overlays import HOOK_BAND, SUB_TOP, end_card_png, hook_title_png, subtitle_png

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
    left, top, right, bottom = alpha_bbox(png)
    assert top >= SUB_TOP  # 아래쪽 1/3 밖은 완전 투명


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


def test_hook_title_long_text_fits_two_lines(tmp_path):
    text = "퇴사하고 첫 달에 생긴 일을 전부 말해 드립니다 진짜로 이건 꼭 끝까지 보세요"[:40]
    assert len(text) == 40
    left, top, right, bottom = alpha_bbox(hook_title_png(text, tmp_path / "h.png"))
    assert HOOK_BAND[0] <= top and bottom <= HOOK_BAND[1]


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


def test_overlays_stay_out_of_landscape_foreground(tmp_path):
    # 16:9 원본은 폭 1080, 높이 608로 y 656~1264에 놓인다. 훅 제목은 그 위, 자막은 그 아래에만
    fg_top, fg_bottom = (H - 608) // 2, (H + 608) // 2
    hook = alpha_bbox(hook_title_png("퇴사하고 첫 달에 생긴 일을 전부 말해 드립니다 진짜로", tmp_path / "h.png"))
    sub = alpha_bbox(subtitle_png("그래서 제가 정말로 오랫동안\n고민하다가 사표를 냈어요", ["사표"], tmp_path / "s.png"))
    assert hook[3] <= fg_top
    assert sub[1] >= fg_bottom


def test_build_command_uses_hw_encoder_and_threads():
    info = MediaInfo(duration=10, width=1920, height=1080, rotation=0, has_audio=True)
    edl = {"cuts": [{"start": 1, "end": 3}, {"start": 5, "end": 7}]}
    cmd = build_command(Path("in.mp4"), info, edl, [(Path("a.png"), 0.0, 4.0), (Path("b.png"), 2.0, 4.0)],
                        Path("out.mp4"))
    assert "h264_videotoolbox" in cmd or "libx264" in cmd
    assert cmd[cmd.index("-threads") + 1] == "4"
    graph = cmd[cmd.index("-filter_complex") + 1]
    assert "enable='between(t,0.000,4.000)'" in graph and "enable='between(t,2.000,4.000)'" in graph
    assert "concat=n=2:v=1:a=1" in graph
    assert "crop=606:1080" not in graph  # 가로 영상의 가운데만 자르지 않는다
    # 훅 띠와 자막 영역 사이(1080×820)에 들어가게 줄여 흐린 배경 위에(위치는 test_render_handler가 화소로 확인)
    assert "scale=1080:820:force_original_aspect_ratio=decrease" in graph and "boxblur" in graph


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
