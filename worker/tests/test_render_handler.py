"""render 처리기 테스트. 작은 합성 영상으로 9:16 결과와 세로 원본 처리를 확인한다."""

import shutil
import subprocess
import tempfile

import pytest

from pathlib import Path

from media.probe import MediaInfo, probe
from render.compose import hdr_to_sdr_supported
from render.luts import color_filter
from runner.handlers import HANDLERS
from runner.handlers.render import handle_render
from runner.jobs import Context, Job

pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg 없음")


def run(video, out, edl, style="highlight"):
    short = {"short_id": "short-1", "index": 0, "title": "t", "style": style, "start": 0, "end": 1, "edl": edl}
    if style is None:  # style이 없는 옛 payload
        del short["style"]
    payload = {"protagonist_person_ids": [], "blur_enabled": False, "shorts": [short]}
    job = Job(job_id="j1", project_id="p1", kind="render", attempt=1, payload=payload, source_url=video.as_uri())
    urls = lambda put, get: {"put": {n: (out / n).as_uri() for n in put}, "get": {}}  # noqa: E731
    return handle_render(job, Context(job=job, artifact_urls=urls))


def test_render_handler_outputs_9x16(make_video, tmp_path):
    out = tmp_path / "out"
    edl = {"version": 1, "cuts": [{"start": 1, "end": 5}],
           "subtitles": [{"start": 0, "end": 2, "text": "그래서 제가\n사표를", "emphasis_words": ["사표"]},
                         {"start": 2, "end": 4, "text": "냈어요", "emphasis_words": []}],
           "hook_title": "퇴사하고 첫 달에 생긴 일", "end_card": "전체 영상이 궁금하다면"}
    result = run(make_video(6), out, edl)
    assert result == {"outputs": [{"short_id": "short-1", "output_name": "shorts/short-1.mp4"}]}
    info = probe(out / "shorts/short-1.mp4")
    assert (info.width, info.height) == (1080, 1920)
    assert info.duration == pytest.approx(4.0, abs=0.15)
    assert info.has_audio


def middle_gray(path, seconds):
    """가운데 프레임을 9×16 회색으로 줄인 밝기 값(행 우선)."""
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(seconds / 2), "-i", str(path), "-frames:v", "1",
                          "-vf", "scale=9:16,format=gray", "-f", "rawvideo", "-"],
                         check=True, capture_output=True).stdout
    return [list(raw[r * 9:(r + 1) * 9]) for r in range(16)]


def test_render_portrait_rotated_source(tmp_path):
    # 저장된 화소는 가로(왼쪽 절반 흰색), 회전 메타데이터 90° → 화면에서는 세로이고 흰색이 위나 아래 절반
    flat = tmp_path / "flat.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi",
                    "-i", "color=c=black:s=320x180:r=10:d=3,drawbox=x=0:y=0:w=160:h=180:color=white:t=fill",
                    "-f", "lavfi", "-i", "sine=frequency=440:duration=3", "-c:v", "libx264", "-preset", "ultrafast",
                    "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(flat)], check=True, capture_output=True)
    src = tmp_path / "rot.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-display_rotation", "90", "-i", str(flat), "-c", "copy",
                    str(src)], check=True, capture_output=True)
    assert (probe(src).width, probe(src).height) == (180, 320)

    out = tmp_path / "out"
    run(src, out, {"version": 1, "cuts": [{"start": 0, "end": 3}]})
    dst = out / "shorts/short-1.mp4"
    assert (probe(dst).width, probe(dst).height) == (1080, 1920)
    g = middle_gray(dst, 3)
    top, bottom = sum(map(sum, g[:7])) / 63, sum(map(sum, g[9:])) / 63
    left, right = sum(r[c] for r in g for c in range(4)) / 64, sum(r[c] for r in g for c in range(5, 9)) / 64
    assert abs(top - bottom) > 150 and abs(left - right) < 30  # 눕지 않았다


def frame_rgb(path, seconds):
    """seconds 시각의 1080×1920 프레임 RGB 바이트."""
    return subprocess.run(["ffmpeg", "-v", "error", "-ss", str(seconds), "-i", str(path), "-frames:v", "1",
                           "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], check=True, capture_output=True).stdout


def pixel(raw, x, y):
    i = (y * 1080 + x) * 3
    return tuple(raw[i:i + 3])


def test_render_landscape_keeps_full_width_on_blurred_background(tmp_path):
    # 초록 바탕 가로 영상, 맨 왼쪽은 빨강 띠, 맨 오른쪽은 파랑 띠. 가운데만 자르면 두 띠가 사라진다
    src = tmp_path / "wide.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi",
                    "-i", "color=c=green:s=640x360:r=10:d=3,drawbox=x=0:y=0:w=40:h=360:color=red:t=fill,"
                          "drawbox=x=600:y=0:w=40:h=360:color=blue:t=fill",
                    "-f", "lavfi", "-i", "sine=frequency=440:duration=3", "-c:v", "libx264", "-preset", "ultrafast",
                    "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(src)], check=True, capture_output=True)
    out = tmp_path / "out"
    run(src, out, {"version": 1, "cuts": [{"start": 0, "end": 3}]})
    dst = out / "shorts/short-1.mp4"
    assert (probe(dst).width, probe(dst).height) == (1080, 1920)
    raw = frame_rgb(dst, 1.5)
    # 원본은 폭 1080, 높이 608로 세로 가운데(656~1264)에 통째로 놓인다
    r, g, b = pixel(raw, 15, 960)
    assert r > 150 and g < 80 and b < 80  # 맨 왼쪽 빨강
    r, g, b = pixel(raw, 1065, 960)
    assert b > 150 and r < 80 and g < 80  # 맨 오른쪽 파랑
    # 위아래는 검은 띠가 아니라 같은 영상을 흐리게 깐 배경
    for y in (300, 1600):
        assert max(pixel(raw, 540, y)) > 40


def _strip_video(path, w, h):
    # 초록 바탕, 맨 위 30px 빨강, 맨 아래 30px 파랑
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi",
                    "-i", f"color=c=green:s={w}x{h}:r=10:d=2,drawbox=x=0:y=0:w={w}:h=30:color=red:t=fill,"
                          f"drawbox=x=0:y={h - 30}:w={w}:h=30:color=blue:t=fill",
                    "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(path)],
                   check=True, capture_output=True)


@pytest.mark.parametrize("w,h", [(640, 480), (480, 640), (480, 480)])
def test_render_non_16x9_keeps_hook_and_subtitle_areas_clear(tmp_path, w, h):
    # 2026-12-10 결정: 4:3·3:4·1:1 원본도 줄여서 훅 띠와 아래 영역(y 1280 아래)을 가리지 않는다.
    # 2026-12-27 릴스 자막 배치 가이드로 숏폼 훅 띠가 210~510이 되어 원본은 y 510부터 놓는다
    src = tmp_path / "src.mp4"
    _strip_video(src, w, h)
    out = tmp_path / "out"
    run(src, out, {"version": 1, "cuts": [{"start": 0, "end": 2}]})
    raw = frame_rgb(out / "shorts/short-1.mp4", 1.0)
    r, g, b = pixel(raw, 540, 528)
    assert r > 150 and g < 80 and b < 80  # 원본 맨 위 빨강은 훅 띠(아래 끝 510) 바로 아래
    r, g, b = pixel(raw, 540, 1264)
    assert b > 150 and r < 80 and g < 80  # 원본 맨 아래 파랑은 자막 영역 바로 위
    for y in (490, 1300):  # 훅 띠·아래 영역에는 원본이 없다(흐린 배경만)
        r, g, b = pixel(raw, 540, y)
        assert not (r > 150 and g < 80) and not (b > 150 and r < 80)


FIXTURES = Path(__file__).parent / "fixtures"


@pytest.mark.skipif(not hdr_to_sdr_supported(), reason="HDR→SDR 변환은 FFmpeg 8 이상(맥 작업자)에서만")
def test_render_hdr_source_matches_youtube_sdr(tmp_path):
    # 실제 아이폰 HLG 영상 조각(출처 fixtures/iphone-hlg/SOURCE.txt)을 렌더해 유튜브가 만든 SDR 프레임과 비교한다.
    # 변환 없이 내리면 색이 바래고(평균 오차 약 17), 톤 매핑 없이 바꾸면 하이라이트가 날아간다(약 38). 지금 약 8
    import numpy as np
    from PIL import Image

    out = tmp_path / "out"
    run(FIXTURES / "iphone-hlg/hlg.mkv", out, {"version": 1, "cuts": [{"start": 0, "end": 0.2}]})
    raw = frame_rgb(out / "shorts/short-1.mp4", 0.0)
    # 가로 원본 320x180은 폭 1080, 높이 608로 y 656에 놓인다. 그 영역을 원래 크기로 줄여 비교한다
    frame = Image.frombytes("RGB", (1080, 1920), raw).crop((0, 656, 1080, 1264)).resize((320, 180), Image.LANCZOS)
    ref = Image.open(FIXTURES / "iphone-hlg/sdr-ref.png").convert("RGB")
    error = np.abs(np.asarray(frame, float) - np.asarray(ref, float)).mean()
    assert error < 12


def test_build_command_converts_hdr_only_when_supported(monkeypatch):
    import render.compose as compose

    hdr = MediaInfo(duration=10, width=1080, height=1920, rotation=0, has_audio=False, hdr=True)
    sdr = MediaInfo(duration=10, width=1080, height=1920, rotation=0, has_audio=False)
    edl = {"cuts": [{"start": 0, "end": 2}]}

    def graph(info):
        cmd = compose.build_command(Path("in.mp4"), info, edl, [], Path("o.mp4"))
        return cmd[cmd.index("-filter_complex") + 1]

    monkeypatch.setattr(compose, "hdr_to_sdr_supported", lambda: True)
    assert "out_transfer=bt709" in graph(hdr)
    assert "out_transfer" not in graph(sdr)
    monkeypatch.setattr(compose, "hdr_to_sdr_supported", lambda: False)
    assert "out_transfer" not in graph(hdr)  # 옛 FFmpeg는 모르는 옵션이라 실패하므로 변환 없이 만든다


def test_registered():
    assert "render" in HANDLERS


def test_temp_dir_removed(make_video, tmp_path, monkeypatch):
    video = make_video(2)
    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(work))
    run(video, tmp_path / "out", {"version": 1, "cuts": [{"start": 0, "end": 1.5}], "subtitles": [
        {"start": 0, "end": 1, "text": "안녕", "emphasis_words": []}], "hook_title": None, "end_card": "끝"})
    assert list(work.iterdir()) == []


def test_ffmpeg_failure_message_has_stderr(make_video, tmp_path, monkeypatch):
    import runner.handlers.render as render

    monkeypatch.setattr(render, "build_command", lambda *a: ["ffmpeg", "-v", "error", "-i",
                                                             str(tmp_path / "없는파일.mp4"), str(tmp_path / "o.mp4")])
    with pytest.raises(RuntimeError, match="No such file"):
        run(make_video(1), tmp_path / "out", {"version": 1, "cuts": [{"start": 0, "end": 1}]})


def test_hook_and_subtitles_end_before_end_card(make_video, tmp_path, monkeypatch):
    import runner.handlers.render as render

    seen = []
    real = render.build_command
    monkeypatch.setattr(render, "build_command", lambda src, info, edl, overlays, out, *rest: (
        seen.extend(overlays), real(src, info, edl, overlays, out, *rest))[1])
    run(make_video(5), tmp_path / "out", {
        "version": 1, "cuts": [{"start": 0, "end": 4}], "hook_title": "훅", "end_card": "끝",
        "subtitles": [{"start": 0, "end": 1.5, "text": "하나", "emphasis_words": []},
                      {"start": 1.5, "end": 3, "text": "둘", "emphasis_words": []},
                      {"start": 2.5, "end": 4, "text": "셋", "emphasis_words": []}]})
    spans = {png.stem: (a, b) for png, a, b in seen}
    assert spans == {"hook": (0.0, 2.0), "sub-0": (0, 1.5), "sub-1": (1.5, 2.0), "end": (2.0, 4)}


def test_reframed_hook_shows_only_first_seconds(make_video, tmp_path, monkeypatch):
    """리프레이밍이면 얼굴이 크게 차서 훅 띠가 눈을 가리므로 처음 3초만 보인다(docs/design/worker-reframe.md 7장 4번)."""
    import runner.handlers.render as render

    seen = []
    real = render.build_command
    monkeypatch.setattr(render, "build_command", lambda src, info, edl, overlays, out, *rest: (
        seen.extend(overlays), real(src, info, edl, overlays, out, *rest))[1])
    reframe = [{"t": 0.0, "cx": 0.5, "cy": 0.5}]
    run(make_video(7), tmp_path / "long", {"version": 1, "cuts": [{"start": 0, "end": 6}], "hook_title": "훅",
                                           "end_card": "끝", "subtitles": [], "reframe": reframe})
    assert {png.stem: (a, b) for png, a, b in seen}["hook"] == (0.0, 3.0)
    seen.clear()  # 안내 화면이 3초보다 먼저 오면 안내 화면까지
    run(make_video(5), tmp_path / "short", {"version": 1, "cuts": [{"start": 0, "end": 4}], "hook_title": "훅",
                                            "end_card": "끝", "subtitles": [], "reframe": reframe})
    assert {png.stem: (a, b) for png, a, b in seen}["hook"] == (0.0, 2.0)


def test_filter_passes_color_filter(make_video, tmp_path, monkeypatch):
    import runner.handlers.render as render

    seen = []
    real = render.build_command
    monkeypatch.setattr(render, "build_command", lambda *a: (seen.append(a[6]), real(*a))[1])
    edl = {"version": 1, "cuts": [{"start": 0, "end": 1}], "subtitles": [], "hook_title": None, "end_card": None}
    run(make_video(2), tmp_path / "plain", edl)
    run(make_video(2), tmp_path / "warm", {**edl, "filter": "warm"})
    assert seen[0] is None and seen[1] == color_filter("warm")
    with pytest.raises(ValueError, match="sepia"):
        run(make_video(2), tmp_path / "bad", {**edl, "filter": "sepia"})


def overlay_spans(make_video, tmp_path, monkeypatch, style, word_times):
    import runner.handlers.render as render

    seen = []
    real = render.build_command
    monkeypatch.setattr(render, "build_command", lambda src, info, edl, overlays, out, *rest: (
        seen.extend(overlays), real(src, info, edl, overlays, out, *rest))[1])
    run(make_video(5), tmp_path / "out", {
        "version": 1, "cuts": [{"start": 0, "end": 4}], "hook_title": "훅", "end_card": "끝",
        "subtitles": [{"start": 0, "end": 1.5, "text": "하나 둘", "emphasis_words": [],
                       "word_times": word_times[0]},
                      {"start": 1.5, "end": 3, "text": "셋 넷 다섯", "emphasis_words": [],
                       "word_times": word_times[1]}]}, style)
    return {png.stem: (a, b) for png, a, b in seen}


WORD_TIMES = [[[0.2, 0.6], [0.8, 1.4]], [[1.5, 1.8], [1.9, 2.4], [2.5, 3]]]


def test_highlight_overlays_word_by_word_until_end_card(make_video, tmp_path, monkeypatch):
    spans = overlay_spans(make_video, tmp_path, monkeypatch, "highlight", WORD_TIMES)
    # 첫 낱말 장은 조각 시작부터, 낱말 사이 빈틈은 앞 장이 덮는다. 안내 화면(2초~) 뒤 낱말은 장이 없다
    assert spans == {"hook": (0.0, 2.0), "sub-0-0": (0, 0.8), "sub-0-1": (0.8, 1.5),
                     "sub-1-0": (1.5, 1.9), "sub-1-1": (1.9, 2.0), "end": (2.0, 4)}


@pytest.mark.parametrize("style,word_times", [
    ("full_subtitle", WORD_TIMES),  # 풀자막은 낱말 시각이 있어도 조각마다 한 장
    (None, WORD_TIMES),  # style이 없는 옛 payload
    ("highlight", [None, None]),  # 낱말 시각이 없는 옛 EDL
])
def test_full_subtitle_and_fallbacks_draw_one_png_per_cue(make_video, tmp_path, monkeypatch, style, word_times):
    spans = overlay_spans(make_video, tmp_path, monkeypatch, style, word_times)
    assert spans == {"hook": (0.0, 2.0), "sub-0": (0, 1.5), "sub-1": (1.5, 2.0), "end": (2.0, 4)}


def yellow_columns(raw, y0=960, y1=1140):
    """자막 띠(980~1120) 둘레에서 노란 바탕(말하는 낱말) 픽셀 수를 왼쪽 절반, 오른쪽 절반으로 센다."""
    import numpy as np

    rgb = np.frombuffer(raw, np.uint8).reshape(1920, 1080, 3)[y0:y1].astype(int)
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    hit = (abs(r - 0xF2) < 30) & (abs(g - 0xC1) < 30) & (abs(b - 0x4E) < 40)
    return int(hit[:, :540].sum()), int(hit[:, 540:].sum())


@pytest.mark.parametrize("style", ["full_subtitle", "highlight"])
def test_render_styles_with_real_ffmpeg(tmp_path, style):
    # 검은 바탕이라 자막의 노란색만 보인다. 하이라이트는 말하는 낱말을 따라 노란 바탕이 왼쪽에서 오른쪽으로 옮겨 간다
    src = tmp_path / "black.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=black:s=640x360:r=10:d=3",
                    "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(src)],
                   check=True, capture_output=True)
    out = tmp_path / "out"
    run(src, out, {"version": 1, "cuts": [{"start": 0, "end": 3}], "subtitles": [
        {"start": 0, "end": 3, "text": "그래서요 사표를", "emphasis_words": [], "word_times": [[0, 1.5], [1.5, 3]]}]},
        style)
    dst = out / "shorts/short-1.mp4"
    assert (probe(dst).width, probe(dst).height) == (1080, 1920)
    (l1, r1), (l2, r2) = yellow_columns(frame_rgb(dst, 0.7)), yellow_columns(frame_rgb(dst, 2.2))
    if style == "full_subtitle":
        assert l1 + r1 + l2 + r2 < 500  # 강조 단어가 없으니 노란색이 없다
    else:
        assert l1 > 5000 and l1 > 4 * r1  # 첫 낱말(왼쪽)
        assert r2 > 5000 and r2 > 4 * l2  # 둘째 낱말(오른쪽)


@pytest.fixture
def fake_stickers(tmp_path, monkeypatch):
    """받은 그림 대신 불투명 빨간 정사각형 그림. 그림 파일이 없는 CI에서도 돈다."""
    from PIL import Image

    import render.overlays as overlays

    folder = tmp_path / "stickers"
    folder.mkdir()
    for tag in overlays.STICKER_TAGS:
        Image.new("RGBA", (256, 256), (255, 0, 0, 255)).save(folder / f"{tag}.png")
    monkeypatch.setattr(overlays, "STICKER_DIR", folder)
    return folder


def sticker(tag, start, end):
    return {"tag": tag, "start": start, "end": end, "x": 0.8, "y": 0.32, "scale": 1.0}


def test_stickers_overlay_until_end_card_and_reuse_png(make_video, tmp_path, monkeypatch, fake_stickers):
    import runner.handlers.render as render

    seen = []
    real = render.build_command
    monkeypatch.setattr(render, "build_command", lambda src, info, edl, overlays, out, *rest: (
        seen.extend(overlays), real(src, info, edl, overlays, out, *rest))[1])
    run(make_video(5), tmp_path / "out", {
        "version": 1, "cuts": [{"start": 0, "end": 4}], "hook_title": None, "end_card": "끝", "subtitles": [],
        "stickers": [sticker("laugh", 0, 1), sticker("fire", 1, 1.5), sticker("laugh", 1.5, 3),
                     sticker("clap", 2.5, 3)]})
    # 안내 화면(2초~) 전에서 끊고, 그 뒤에 시작하는 스티커는 없다. 같은 태그·자리는 그림 한 장을 다시 쓴다
    assert [(png.stem, a, b) for png, a, b in seen] == [
        ("sticker-0", 0, 1), ("sticker-1", 1, 1.5), ("sticker-0", 1.5, 2.0), ("end", 2.0, 4)]


def test_unknown_sticker_tag_or_missing_picture_fails_render(make_video, tmp_path, fake_stickers):
    edl = {"version": 1, "cuts": [{"start": 0, "end": 1}], "subtitles": [], "hook_title": None, "end_card": None}
    with pytest.raises(ValueError, match="sparkle"):
        run(make_video(2), tmp_path / "bad", {**edl, "stickers": [sticker("sparkle", 0, 1)]})
    (fake_stickers / "heart.png").unlink()
    with pytest.raises(FileNotFoundError):
        run(make_video(2), tmp_path / "missing", {**edl, "stickers": [sticker("heart", 0, 1)]})


def test_render_sticker_with_real_ffmpeg(tmp_path, fake_stickers):
    src = tmp_path / "black.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=black:s=640x360:r=10:d=2",
                    "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(src)],
                   check=True, capture_output=True)
    out = tmp_path / "out"
    run(src, out, {"version": 1, "cuts": [{"start": 0, "end": 2}], "subtitles": [],
                   "stickers": [sticker("heart", 0, 1)]})
    import numpy as np

    def red_at(t):
        rgb = np.frombuffer(frame_rgb(out / "shorts/short-1.mp4", t), np.uint8).reshape(1920, 1080, 3).astype(int)
        return rgb[614, 864, 0] - rgb[614, 864, 1], rgb[614, 300, 0]  # 스티커 가운데의 빨강 우세, 왼쪽 화면 빨강

    (center_on, left_on), (center_off, _) = red_at(0.5), red_at(1.5)
    assert center_on > 150 and left_on < 40  # 스티커 자리만 빨갛다
    assert center_off < 40  # 스티커 구간이 끝나면 사라진다
