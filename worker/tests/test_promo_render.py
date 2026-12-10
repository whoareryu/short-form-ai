"""promo_render 테스트. 단색 사진과 실제 FFmpeg로 홍보 영상 시간표·화면 크기·문구 위치를 확인한다."""

import shutil
import subprocess

import pytest
from PIL import Image

from media.probe import probe
from render.overlays import CAPTION_TOP_CENTER
from render.promo import MOTIONS, build_promo_command, promo_overlays, scene_frame
from runner.handlers import HANDLERS
from runner.handlers.promo_render import handle_promo_render
from runner.jobs import Context, Job

pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg 없음")

COLORS = ["red", "green", "blue"]


def photo(path, size=(600, 800), color="red", mode="RGB"):
    Image.new(mode, size, color).save(path)
    return path


def storyboard(motions, seconds=4.0, caption_at="bottom"):
    return {"hook_title": "말차 라떼, 오늘부터 시작",
            "scenes": [{"photo": i % 3 + 1, "motion": m, "caption": f"장면 {i + 1}", "caption_at": caption_at,
                        "seconds": seconds} for i, m in enumerate(motions)],
            "end_card": {"title": "카페 소소", "cta": "지금 확인해 보세요"},
            "music": "bright"}


def test_handler_renders_promo(tmp_path):
    inputs, out = tmp_path / "in", tmp_path / "out"
    inputs.mkdir()
    for n, color in enumerate(COLORS, 1):
        photo(inputs / f"{n}.jpg", color=color)
    payload = {"storyboard": storyboard(["zoom_in", "pan_left", "static"]),
               "photos": [f"inputs/{n}.jpg" for n in (1, 2, 3)]}
    job = Job(job_id="j1", project_id="p1", kind="promo_render", attempt=1, payload=payload,
              source_url="https://example.invalid/source")  # 사진 프로젝트의 원본은 없다. 쓰지 않는다
    urls = lambda put, get: {"put": {n: (out / n).as_uri() for n in put},  # noqa: E731
                             "get": {n: (tmp_path / "in" / n.removeprefix("inputs/")).as_uri() for n in get}}
    result = HANDLERS["promo_render"](job, Context(job=job, artifact_urls=urls))
    assert result == {"outputs": [{"short_id": "promo-1", "output_name": "shorts/promo-1.mp4"}]}
    info = probe(out / "shorts/promo-1.mp4")
    assert (info.width, info.height) == (1080, 1920)
    assert info.duration == pytest.approx(16.0, abs=0.2)  # 훅 1.5 + 4×3 + 끝 카드 2.5
    assert info.has_audio
    assert HANDLERS["promo_render"] is handle_promo_render


def test_silent_track_when_no_music(tmp_path):
    cmd = build_promo_command(storyboard(["static"] * 3), [tmp_path / "f.png"] * 3, [], None, tmp_path / "o.mp4")
    assert "anullsrc=r=48000:cl=stereo" in cmd


def test_all_motions_with_music(tmp_path):
    frames = [scene_frame(photo(tmp_path / f"{c}.jpg", color=c), tmp_path / f"{c}.png") for c in COLORS]
    music = tmp_path / "music.wav"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=frequency=440:duration=30",
                    str(music)], check=True, capture_output=True)
    board = storyboard(MOTIONS, seconds=2.0)
    out = tmp_path / "all.mp4"
    cmd = build_promo_command(board, frames, promo_overlays(board, tmp_path), (music, 1.0), out)
    assert all(f"[{i}:v]" in " ".join(cmd) for i in range(len(MOTIONS)))
    assert subprocess.run(cmd, capture_output=True).returncode == 0
    info = probe(out)
    assert info.duration == pytest.approx(1.5 + 2.0 * len(MOTIONS) + 2.5, abs=0.2)
    assert info.has_audio


def test_scene_frame_applies_exif_rotation(tmp_path):
    # 가로로 저장된 세로 사진: 저장 화소 왼쪽 절반 빨강, EXIF 6(시계 방향 90°) → 화면에서는 빨강이 위
    img = Image.new("RGB", (400, 300), "blue")
    img.paste((255, 0, 0), (0, 0, 200, 300))
    exif = Image.Exif()
    exif[0x0112] = 6
    src = tmp_path / "rot.jpg"
    img.save(src, exif=exif)
    with Image.open(scene_frame(src, tmp_path / "rot.png")) as frame:
        assert frame.size == (1080, 1920)
        top = frame.crop((0, 0, 1080, 900)).resize((1, 1)).getpixel((0, 0))
        bottom = frame.crop((0, 1020, 1080, 1920)).resize((1, 1)).getpixel((0, 0))
    assert top[0] > 200 and top[2] < 60
    assert bottom[2] > 200 and bottom[0] < 60


@pytest.mark.parametrize("size", [(300, 200), (4000, 800), (300, 400), (1080, 1920)])
def test_scene_frame_any_size(tmp_path, size):
    with Image.open(scene_frame(photo(tmp_path / "p.jpg", size=size), tmp_path / "f.png")) as frame:
        assert frame.size == (1080, 1920)


def test_scene_frame_transparent_on_white(tmp_path):
    src = photo(tmp_path / "clear.png", size=(300, 400), color=(0, 0, 0, 0), mode="RGBA")
    with Image.open(scene_frame(src, tmp_path / "f.png")) as frame:
        assert frame.getpixel((540, 960))[:3] == (255, 255, 255)


def text_center_y(png):
    with Image.open(png) as img:
        box = img.getchannel("A").point(lambda a: 255 if a > 200 else 0).getbbox()
    return (box[1] + box[3]) / 2


def test_caption_positions(tmp_path):
    board = storyboard(["static"] * 3)
    board["scenes"][0]["caption_at"] = "top"
    board["scenes"][2]["caption"] = ""
    overlays = promo_overlays(board, tmp_path)
    times = {png.name: (start, end) for png, start, end in overlays}
    assert times == {"hook.png": (0.0, 1.5), "caption-0.png": (1.5, 5.5), "caption-1.png": (5.5, 9.5),
                     "end.png": (13.5, 16.0)}
    assert text_center_y(tmp_path / "caption-0.png") == pytest.approx(CAPTION_TOP_CENTER, abs=80)
    assert text_center_y(tmp_path / "caption-1.png") > 1300  # bottom은 지금 자막 위치
