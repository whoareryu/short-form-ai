"""promo_render 테스트. 단색 사진과 실제 FFmpeg로 홍보 영상 시간표·화면 크기·문구 위치를 확인한다."""

import logging
import math
import shutil
import subprocess
import wave

import pytest
from PIL import Image

from media.probe import probe
from render.overlays import HOOK_BAND, SUB_TOP, H, W
import render.promo as promo
from render.reelstyle import BOTTOM_CENTER, HOOK_TOP_MIN, MARGIN, RIGHT_SAFE, TOP_CENTER
from render.promo import (MOTIONS, build_promo_command, hook_band_top, narration_plan, promo_overlays,
                          scene_frame)
from runner.handlers import HANDLERS
from runner.handlers.promo_render import handle_promo_render
from runner.jobs import Context, Job
from tts.fit import fit_storyboard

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
    result = HANDLERS["promo_render"](job, Context(job=job, artifact_urls=urls), voice_loader=lambda: None)
    assert result == {"outputs": [{"short_id": "promo-1", "output_name": "shorts/promo-1.mp4", "duration": 16.0}]}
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
    assert text_center_y(tmp_path / "caption-0.png") == pytest.approx(TOP_CENTER, abs=80)  # 훅 뒤라 top
    assert text_center_y(tmp_path / "caption-1.png") == pytest.approx(BOTTOM_CENTER, abs=80)  # bottom
    with Image.open(tmp_path / "caption-1.png") as img:
        left, top, right, bottom = img.getchannel("A").getbbox()
    assert bottom <= H - 380 and right <= W - RIGHT_SAFE + 20 and left < MARGIN  # 인스타 아래 UI·버튼 열 밖, 왼쪽 정렬
    board["scenes"][1]["caption_at"] = "top"
    promo_overlays(board, tmp_path)
    assert text_center_y(tmp_path / "caption-1.png") == pytest.approx(TOP_CENTER, abs=80)
    for text in ("장면 2", "구간 고르기부터 자막까지 알아서 해 드리는 서비스예요"):  # 한 줄, 두 줄 모두
        board["scenes"][1]["caption"] = text
        promo_overlays(board, tmp_path)
        with Image.open(tmp_path / "caption-1.png") as img:
            box = img.getchannel("A").getbbox()
        assert HOOK_BAND[0] <= box[1] and box[3] <= HOOK_BAND[1]  # 사진 자리(훅 띠 아래)를 가리지 않는다



BAND = HOOK_BAND[1] - HOOK_BAND[0]


def covers(top, span):
    return min(span[1], top + BAND) > max(span[0], top)


@pytest.mark.parametrize("motion", MOTIONS)
def test_hook_band_stays_up_without_faces_in_the_way(motion):
    assert hook_band_top([], motion) == HOOK_BAND[0]
    low = ((1000.0, 1150.0), (1000.0, 1040.0))  # 띠 한참 아래 얼굴
    assert hook_band_top([low], motion) == HOOK_BAND[0]


@pytest.mark.parametrize("motion", MOTIONS)
def test_hook_band_avoids_eyes_of_close_up(motion):
    """화면을 채운 얼굴(가상 영화 스틸 run3 question 편): 어디에 둬도 얼굴은 덮지만 눈은 덮지 않는다."""
    close_up, eyes = (100.0, 970.0), (100.0, 540.0)
    small = ((960.0, 1150.0), (960.0, 1050.0))  # 손에 든 사진 속 얼굴
    top = hook_band_top([(close_up, eyes), small], motion)
    assert top != HOOK_BAND[0] and top + BAND <= SUB_TOP
    assert not covers(top, eyes) and not covers(top, small[0])


def test_promo_overlays_moves_hook_off_first_scene_face(tmp_path, monkeypatch):
    board = storyboard(["static"] * 3)
    seen = []
    monkeypatch.setattr(promo, "face_spans", lambda frame: seen.append(frame) or [((200.0, 400.0), (200.0, 260.0))])
    first = photo(tmp_path / "first.png")
    promo_overlays(board, tmp_path, first_frame=first)
    with Image.open(tmp_path / "hook.png") as img:
        box = img.getchannel("A").getbbox()
    assert seen == [first] and box[1] >= 400  # 얼굴(200~400) 아래로
    promo_overlays(board, tmp_path)  # 첫 장면 화면을 주지 않으면 기본 자리
    with Image.open(tmp_path / "hook.png") as img:
        assert img.getchannel("A").getbbox()[1] == HOOK_TOP_MIN  # 인스타 위 UI를 피한 첫 줄 자리

def test_end_card_blurs_scene_behind(tmp_path):
    board = storyboard(["static"] * 2)
    overlays = promo_overlays(board, tmp_path)
    cmd = build_promo_command(board, [tmp_path / "f.png"] * 3, overlays, None, tmp_path / "o.mp4")
    graph = cmd[cmd.index("-filter_complex") + 1]
    end_start = next(start for png, start, _ in overlays if png.name == "end.png")
    assert f"boxblur=20:enable='gte(t,{end_start:.3f})'" in graph


class FakeVoice:
    """길이는 글자 수/4.5초, wav는 그 길이의 1kHz 사인파."""

    def seconds(self, text):
        return len(text) / 4.5

    def synth(self, text, dest):
        rate = 24000
        n = round(self.seconds(text) * rate)
        with wave.open(str(dest), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(rate)
            w.writeframes(b"".join(round(8000 * math.sin(2 * math.pi * 1000 * i / rate)).to_bytes(2, "little",
                                                                                                  signed=True)
                                   for i in range(n)))
        return dest


def test_narration_plan_times():
    board = storyboard(["static"] * 3, seconds=3.0)
    board["scenes"][1]["caption"] = " "
    board["scenes"][2]["seconds"] = 5.0
    board["end_card"]["seconds"] = 4.0
    plan = narration_plan(board)
    assert len(plan) == 4
    assert plan[0] == ("말차 라떼, 오늘부터 시작", 0.0, pytest.approx(0.05), 1.5)  # 훅 문구를 먼저 읽는다
    assert plan[1] == ("장면 1", 1.5, pytest.approx(1.55), 4.5)
    text, caption_start, voice_start, slot_end = plan[2]
    assert (text, caption_start, slot_end) == ("장면 3", 1.5 + 3.0 + 3.0, 12.5)
    assert voice_start == pytest.approx(caption_start + 0.05)
    assert plan[3] == ("카페 소소. 지금 확인해 보세요.", 12.5, pytest.approx(12.55), 16.5)  # 끝 카드는 두 문장으로 읽는다
    board["hook_seconds"] = 2.4
    assert narration_plan(board)[0][3] == 2.4 and narration_plan(board)[1][1:] == (2.4, pytest.approx(2.45), 5.4)


@pytest.mark.parametrize("voice", [None, FakeVoice()])
def test_first_scene_caption_after_hook(tmp_path, voice):
    board = storyboard(["static"] * 3, caption_at="top")
    board["hook_seconds"] = 2.4
    overlays = promo_overlays(board, tmp_path, voice.seconds if voice else None)
    assert [(s, e) for png, s, e in overlays if png.name == "hook.png"] == [(0.0, 2.4)]
    first = [(png, start, end) for png, start, end in overlays if png.name.startswith("caption-0")]
    assert first[0][1] == 2.4
    assert all(text_center_y(png) == pytest.approx(TOP_CENTER, abs=80) for png, _, _ in first)


def test_voice_caption_chunks_fill_slot(tmp_path):
    board = storyboard(["static"] * 3)
    board["scenes"][1]["caption"] = "오늘 새로 나온 말차 라떼를 소개합니다 진하고 부드러운 맛을 매장에서 직접 느껴 보세요"
    board = fit_storyboard(board, FakeVoice().seconds)  # 48자 → 10.67초 + 0.2 → 10.9초
    # 훅 "말차 라떼, 오늘부터 시작" 14자 → 3.11 + 0.2 → 3.4초, 장면 1 "장면 1" 4자 → 0.89 + 0.2 → 하한 1.5초
    assert (board["hook_seconds"], board["scenes"][0]["seconds"]) == (3.4, 1.5)
    overlays = promo_overlays(board, tmp_path, FakeVoice().seconds)
    chunks = [(start, end) for png, start, end in overlays if png.name.startswith("caption-1")]
    assert len(chunks) > 1
    assert chunks[0][0] == pytest.approx(4.9) and chunks[-1][1] == pytest.approx(4.9 + 10.9)
    assert all(start < end for start, end in chunks)
    assert all(a[1] == pytest.approx(b[0]) for a, b in zip(chunks, chunks[1:]))


def test_overlays_have_ai_badge_only_with_voice(tmp_path):
    board = storyboard(["static"] * 3)
    without = promo_overlays(board, tmp_path)
    with_voice = promo_overlays(board, tmp_path, FakeVoice().seconds)
    assert not any(png.name == "ai-voice.png" for png, _, _ in without)
    assert [(s, e) for png, s, e in with_voice if png.name == "ai-voice.png"] == [(0.0, 16.0)]


def test_command_mixes_narration_with_ducking(tmp_path):
    board = storyboard(["static"] * 3)
    narration = [(tmp_path / "v0.wav", 0.2), (tmp_path / "v1.wav", 5.7)]
    cmd = " ".join(build_promo_command(board, [tmp_path / "f.png"] * 3, [], (tmp_path / "m.mp3", 0.0),
                                       tmp_path / "o.mp4", narration))
    assert "adelay=delays=200:all=1" in cmd and "adelay=delays=5700:all=1" in cmd
    assert "sidechaincompress" in cmd
    assert "loudnorm=I=-16" in cmd
    voice_only = " ".join(build_promo_command(board, [tmp_path / "f.png"] * 3, [], None, tmp_path / "o.mp4",
                                              narration))
    assert "sidechaincompress" not in voice_only and "loudnorm=I=-16" in voice_only
    assert "anullsrc" not in voice_only


def render(tmp_path, board, voice_loader):
    inputs, out = tmp_path / "in", tmp_path / "out"
    inputs.mkdir()
    for n, color in enumerate(COLORS, 1):
        photo(inputs / f"{n}.jpg", color=color)
    payload = {"storyboard": board, "photos": [f"inputs/{n}.jpg" for n in (1, 2, 3)]}
    job = Job(job_id="j1", project_id="p1", kind="promo_render", attempt=1, payload=payload,
              source_url="https://example.invalid/source")
    urls = lambda put, get: {"put": {n: (out / n).as_uri() for n in put},  # noqa: E731
                             "get": {n: (inputs / n.removeprefix("inputs/")).as_uri() for n in get}}
    result = handle_promo_render(job, Context(job=job, artifact_urls=urls), voice_loader=voice_loader)
    return result, probe(out / "shorts/promo-1.mp4")


def test_render_with_fake_voice(tmp_path):
    board = storyboard(["zoom_in", "pan_left", "static"], seconds=3.0)
    board["scenes"][0]["caption"] = "말차 라떼가 새로 나왔어요 한 번 드셔 보세요"  # 25자 → 5.56초 + 0.2 → 5.8초
    result, info = render(tmp_path, board, FakeVoice)
    # 훅(14자 → 3.11 + 0.2 → 3.4) + 5.8 + "장면 2"·"장면 3"(하한 1.5씩, Claude의 3초는 줄인다)
    # + 끝 카드("카페 소소. 지금 확인해 보세요." 18자 → 4.0 + 0.5 → 4.5, 두 문장으로 읽는다)
    expected = 16.7
    assert result["outputs"][0]["duration"] == expected
    assert (info.width, info.height) == (1080, 1920)
    assert info.has_audio
    assert info.duration == pytest.approx(expected, abs=0.2)


def test_render_leaves_voice_track_only_when_asked(tmp_path):
    board = storyboard(["zoom_in", "pan_left", "static"], seconds=3.0)
    inputs, out = tmp_path / "in", tmp_path / "out"
    inputs.mkdir()
    for n, color in enumerate(COLORS, 1):
        photo(inputs / f"{n}.jpg", color=color)
    job = Job(job_id="j1", project_id="p1", kind="promo_render", attempt=1,
              payload={"storyboard": board, "photos": [f"inputs/{n}.jpg" for n in (1, 2, 3)]})
    urls = lambda put, get: {"put": {n: (out / n).as_uri() for n in put},  # noqa: E731
                             "get": {n: (inputs / n.removeprefix("inputs/")).as_uri() for n in get}}
    track = tmp_path / "voice.wav"
    result = handle_promo_render(job, Context(job=job, artifact_urls=urls), voice_loader=FakeVoice, voice_track=track)
    assert set(result) == {"outputs"} and set(result["outputs"][0]) == {"short_id", "output_name", "duration"}
    with wave.open(str(track)) as w:  # 영상과 같은 길이, 음악 없이 음성만
        assert w.getnframes() / w.getframerate() == pytest.approx(result["outputs"][0]["duration"], abs=0.05)
    cmd = build_promo_command(board, [tmp_path / "f.png"] * 3, [], None, tmp_path / "o.mp4",
                              [(tmp_path / "v0.wav", 0.05)])
    assert "[vtrack]" not in " ".join(cmd)  # 주지 않으면 지금 명령 그대로


def test_render_old_storyboard_long_after_fit(tmp_path):
    board = storyboard(["static", "zoom_in"])
    for scene in board["scenes"]:
        scene["caption"] = "가" * 30 + " " + "나" * 29  # 60자 → 13.3초 + 0.6
    assert "seconds" not in board["end_card"]
    result, info = render(tmp_path, board, FakeVoice)
    assert result["outputs"][0]["duration"] > 30
    assert info.duration == pytest.approx(result["outputs"][0]["duration"], abs=0.2)


def test_render_over_60_seconds_after_fit_drops_voice(tmp_path, caplog, monkeypatch):
    import runner.handlers.promo_render as handler

    overlays = []
    monkeypatch.setattr(handler, "promo_overlays", lambda *a: overlays.extend(promo_overlays(*a)) or overlays)
    board = storyboard(["static"] * 4)  # 원래 1.5 + 4×4 + 2.5 = 20초
    for scene in board["scenes"]:
        scene["caption"] = "가" * 30 + " " + "나" * 29  # 맞추면 장면마다 14초 → 60초를 넘는다
    with caplog.at_level(logging.WARNING):
        result, info = render(tmp_path, board, FakeVoice)
    assert result["outputs"][0]["duration"] == 20.0
    assert info.duration == pytest.approx(20.0, abs=0.2)
    assert "60초를 넘어 AI 음성 없이" in caplog.text
    assert not any(png.name == "ai-voice.png" for png, _, _ in overlays)


def test_render_without_model_has_no_voice(tmp_path, caplog):
    board = storyboard(["static"] * 3)
    with caplog.at_level(logging.WARNING):
        result, info = render(tmp_path, board, lambda: None)
    assert result["outputs"][0]["duration"] == 16.0
    assert info.duration == pytest.approx(16.0, abs=0.2)
    assert "음성 모델" in caplog.text


def _gray(path, t):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(t), "-i", str(path), "-frames:v", "1", "-vf",
                          "scale=90:160,format=gray", "-f", "rawvideo", "-"], check=True, capture_output=True).stdout
    return [float(b) for b in raw]


def _diff(a, b):
    return sum(abs(x - y) for x, y in zip(a, b)) / len(a)


def test_first_scene_cuts_to_new_framing_by_1_5_seconds(tmp_path):
    """첫 장면 사진이 훅부터 3초 넘게 같은 구도로 머물지 않는다. 앞 장면과 같은 사진인 장면도 구도를 바꾼다."""
    img = Image.new("RGB", (1080, 1920), "white")
    for y in range(0, 1920, 160):  # 구도가 바뀌면 줄 위치가 달라진다
        img.paste((20, 20, 20), (0, y, 1080, y + 60))
    img.save(tmp_path / "p1.png")
    photo(tmp_path / "p2.png", (1080, 1920), "green")
    board = storyboard(["static"] * 3, seconds=2.0)
    board["hook_seconds"] = 1.4
    for scene, n in zip(board["scenes"], (1, 1, 2)):
        scene["photo"] = n
    out = tmp_path / "o.mp4"
    subprocess.run(build_promo_command(board, [tmp_path / "p1.png", tmp_path / "p2.png"], [], None, out), check=True,
                   capture_output=True)
    assert probe(out).duration == pytest.approx(1.4 + 6.0 + 2.5, abs=0.2)
    assert _diff(_gray(out, 0.2), _gray(out, 1.2)) < 1  # 훅 동안은 한 구도(static)
    assert _diff(_gray(out, 1.2), _gray(out, 1.6)) > 10  # 1.5초 안에 다른 구도로 자른다
    assert _diff(_gray(out, 1.6), _gray(out, 4.2)) > 10  # 같은 사진을 쓰는 둘째 장면은 첫 장면 끝과 다른 구도


def _row(path, t, y):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(t), "-i", str(path), "-frames:v", "1", "-vf",
                          f"crop={W}:1:0:{y},format=rgb24", "-f", "rawvideo", "-"], check=True, capture_output=True).stdout
    return [tuple(raw[i:i + 3]) for i in range(0, len(raw), 3)]


def test_landscape_photo_new_framing_keeps_both_edges(tmp_path):
    """가로 사진(바탕 위에 통째로 둔 장면)은 다른 구도로 바꿀 때 키우지 않고 줄여서 좌우 끝이 잘리지 않는다."""
    img = Image.new("RGB", (1600, 900), (240, 160, 0))
    img.paste((230, 20, 20), (0, 0, 40, 900))  # 왼쪽 끝 빨강
    img.paste((20, 40, 230), (1560, 0, 1600, 900))  # 오른쪽 끝 파랑
    img.save(tmp_path / "land.png")
    frame = scene_frame(tmp_path / "land.png", tmp_path / "f-land.png")
    photo(tmp_path / "p2.png", (1080, 1920), "green")
    board = storyboard(["static"] * 2, seconds=2.5)
    board["hook_seconds"] = 1.4
    board["scenes"][0]["photo"], board["scenes"][1]["photo"] = 1, 2
    out = tmp_path / "o.mp4"
    subprocess.run(build_promo_command(board, [frame, tmp_path / "p2.png"], [], None, out), check=True,
                   capture_output=True)
    before, after = _row(out, 1.0, 960), _row(out, 1.8, 960)
    red = lambda px: px[0] > 150 and px[1] < 90 and px[2] < 90  # noqa: E731
    blue = lambda px: px[2] > 150 and px[0] < 90  # noqa: E731
    for row in (before, after):
        assert any(red(px) for px in row[:120]) and any(blue(px) for px in row[-120:])
    assert sum(map(red, before)) > sum(map(red, after)) > 0  # 다른 구도(줄임)로 바뀌었다


def test_recut_waits_for_hook_end_when_new_framing_puts_hook_on_a_face(tmp_path, monkeypatch):
    frame = photo(tmp_path / "tall.png", (1080, 1920), "red")
    board = storyboard(["static"] * 3, seconds=3.0)
    board["hook_seconds"] = 2.0
    monkeypatch.setattr(promo, "hook_band_top", lambda faces, motion: HOOK_BAND[0])  # 훅 글자 300~600
    monkeypatch.setattr(promo, "face_spans", lambda f: [((610.0, 650.0), (615.0, 625.0))])  # 다시 잡으면 591~643
    cmd = " ".join(build_promo_command(board, [frame] * 3, [], None, tmp_path / "o.mp4"))
    assert "d=60:" in cmd.split("[a0]")[0]  # 훅이 끝나는 2.0초에 바꾼다
    monkeypatch.setattr(promo, "face_spans", lambda f: [])
    cmd = " ".join(build_promo_command(board, [frame] * 3, [], None, tmp_path / "o.mp4"))
    assert "d=45:" in cmd.split("[a0]")[0]  # 얼굴이 없으면 1.5초에 바꾼다


def _tagged_music(path):
    """위치·제목 태그를 단 곡(출력에 옮겨지면 안 된다)."""
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=frequency=440:duration=40",
                    "-metadata", "location=+35.1587+129.1604/", "-metadata", "title=곡", str(path)],
                   check=True, capture_output=True)
    return path


def _tags(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format_tags:stream_tags", "-of", "json",
                          str(path)], check=True, capture_output=True, text=True).stdout
    return out


def test_voice_false_uses_music_only_and_never_loads_voice(tmp_path, monkeypatch):
    import runner.handlers.promo_render as handler

    music = _tagged_music(tmp_path / "music.m4a")
    monkeypatch.setattr(handler, "track_for", lambda mood, key=None: (music, 0.0))
    overlays = []
    monkeypatch.setattr(handler, "promo_overlays", lambda *a: overlays.extend(promo_overlays(*a)) or overlays)

    def no_voice():
        raise AssertionError("voice:false면 음성 모델을 부르지 않는다")
    board = storyboard(["zoom_in", "pan_left", "static"])
    inputs, out = tmp_path / "in", tmp_path / "out"
    inputs.mkdir()
    for n, color in enumerate(COLORS, 1):
        photo(inputs / f"{n}.jpg", color=color)
    names = [f"clean/{n}.jpg" for n in (1, 2, 3)]
    job = Job(job_id="j1", project_id="p1", kind="promo_render", attempt=1,
              payload={"storyboard": board, "photos": names, "voice": False})
    urls = lambda put, get: {"put": {n: (out / n).as_uri() for n in put},  # noqa: E731
                             "get": {n: (inputs / n.removeprefix("clean/")).as_uri() for n in get}}
    result = handle_promo_render(job, Context(job=job, artifact_urls=urls), voice_loader=no_voice)
    assert result["outputs"][0]["duration"] == 16.0
    info = probe(out / "shorts/promo-1.mp4")
    assert info.has_audio and info.duration == pytest.approx(16.0, abs=0.2)
    assert not any(png.name == "ai-voice.png" for png, _, _ in overlays)
    tags = _tags(out / "shorts/promo-1.mp4")
    assert "location" not in tags and "35.15" not in tags and "곡" not in tags


def test_voice_false_without_music_fails_closed(tmp_path, monkeypatch):
    import runner.handlers.promo_render as handler

    monkeypatch.setattr(handler, "track_for", lambda mood, key=None: None)
    job = Job(job_id="j1", project_id="p1", kind="promo_render", attempt=1,
              payload={"storyboard": storyboard(["static"] * 3), "photos": ["clean/1.jpg"] * 3, "voice": False})
    with pytest.raises(RuntimeError, match="배경음악"):
        handle_promo_render(job, Context(job=job, artifact_urls=lambda put, get: {}), voice_loader=lambda: None)


def test_promo_without_voice_key_still_renders_silent_track_without_music(tmp_path, monkeypatch):
    """voice 키가 없는 사진 홍보 영상은 지금처럼 곡이 없어도 무음 트랙으로 만든다."""
    import runner.handlers.promo_render as handler

    monkeypatch.setattr(handler, "track_for", lambda mood, key=None: None)
    result, info = render(tmp_path, storyboard(["static"] * 3), lambda: None)
    assert result["outputs"][0]["duration"] == 16.0 and info.has_audio


def test_output_drops_input_metadata(tmp_path):
    cmd = build_promo_command(storyboard(["static"] * 3), [tmp_path / "f.png"] * 3, [], None, tmp_path / "o.mp4")
    assert cmd[cmd.index("-map_metadata") + 1] == "-1"
    assert cmd.index("-map_metadata") < cmd.index(str(tmp_path / "o.mp4"))


def test_promo_render_picks_music_by_project_and_credits_cc_by_on_end_card(tmp_path, monkeypatch):
    """곡은 프로젝트 id로 돌려 고르고, CC BY 곡이면 끝 카드 PNG 아래 줄에 출처를 그린다."""
    import runner.handlers.promo_render as handler

    track = _tagged_music(tmp_path / "day-bird.mp3")
    keys, credits = [], []
    monkeypatch.setattr(handler, "track_for", lambda mood, key=None: keys.append(key) or (track, 0.0))
    monkeypatch.setattr(handler, "promo_overlays",
                        lambda *a: credits.append(a[4]) or promo_overlays(*a))
    render(tmp_path, storyboard(["static"] * 3), lambda: None)
    assert keys == ["p1"] and credits[0].startswith('음악 "Day Bird" by Broke For Free (CC BY 3.0')
    board = storyboard(["static"] * 3)
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    plain = promo_overlays(board, tmp_path / "a")[-1][0]
    credited = promo_overlays(board, tmp_path / "b", None, None, credits[0])[-1][0]
    assert Image.open(plain).tobytes() != Image.open(credited).tobytes()
