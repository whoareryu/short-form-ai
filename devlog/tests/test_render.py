"""실제 FFmpeg로 짧게 만들어 길이·크기·오디오를 확인한다. 장면 카드와 캡션도 확인한다."""

import json
import subprocess

import numpy as np
import pytest
from PIL import Image

from devlog import frames, video
from render import sfx
from devlog.sources import Commit

COMMITS = [Commit(f"c{i}", f"0{i}:00", f"feat(worker): 기능 {i}을 넣는다", 3, 1) for i in range(10)]


def _probe(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height:format=duration",
                          "-of", "json", str(path)], check=True, capture_output=True, text=True).stdout
    return json.loads(out)


def _tone(path, freq, seconds, amp=0.5):
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
                    f"sine=frequency={freq}:duration={seconds}:sample_rate=48000", "-af", f"volume={amp}", str(path)],
                   check=True)
    return path


def fake_sfx(folder):
    """진짜 효과음 대신 3 kHz 소리(음성 대신 쓰는 220 Hz와 구별된다). 잘라 쓰는 구간보다 길게."""
    folder.mkdir()
    for s in sfx.SFX.values():
        _tone(folder / s.file, 3000, s.start + s.length + 0.2)
    return folder


def _band_db(path, start, end, low, high):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-ss", str(start), "-to", str(end), "-ac", "1",
                          "-ar", "48000", "-f", "f32le", "-"], check=True, capture_output=True).stdout
    x = np.frombuffer(raw, "<f4")
    spec = np.abs(np.fft.rfft(x)) ** 2
    f = np.fft.rfftfreq(len(x), 1 / 48000)
    return 10 * np.log10(spec[(f >= low) & (f <= high)].sum() / len(x) ** 2 + 1e-12)


def test_short_render_has_voice_sfx_no_music_and_loudness(tmp_path):
    """실제 FFmpeg: 크기·길이, 음성(220 Hz) 위치, 효과음(3 kHz) 위치, 아무것도 없는 곳은 조용함(배경음악 없음), −14 LUFS."""
    wide = Image.new("RGB", (1600, 900), (40, 120, 200))
    tall = Image.new("RGB", (1080, 1920), (200, 80, 40))
    stills = [frames.scene_still(wide, "오늘 뭐가 바뀌었을까?", "얼굴이 자동으로\n흐려져요", ["얼굴이"], tmp_path, "s1"),
              frames.scene_still(tall, "오늘 뭐가 바뀌었을까?", "", [], tmp_path, "s2")]
    stills.append(frames.end_still(stills[-1], 10, tmp_path))
    voice = _tone(tmp_path / "voice.wav", 220, 0.8)
    durations = [3.0, 3.0, 2.0]
    raw, out = tmp_path / "raw.mp4", tmp_path / "devlog.mp4"
    subprocess.run(video.build_command(stills, durations, 0.4, [(voice, 0.1)], raw), check=True)
    total = video.total(durations, 0.4)
    begins = video.starts(durations, 0.4)
    cues = sfx.cues([b + 0.2 for b in begins[1:-1]], begins[-1] + 0.2, total)
    assert [n for n, _ in cues] == ["pop", "whoosh", "ding"]
    sfx.finish(raw, out, cues, total, True, folder=fake_sfx(tmp_path / "sfx"))

    info = _probe(out)
    kinds = {s["codec_type"]: s for s in info["streams"]}
    assert (kinds["video"]["width"], kinds["video"]["height"]) == (1080, 1920)
    assert abs(float(info["format"]["duration"]) - total) < 0.15
    assert abs(sfx.loudness(out)["lufs"] - sfx.LOUDNESS) <= 1.0
    voice_db = _band_db(out, 0.2, 0.8, 150, 300)
    whoosh_at = begins[1] + 0.2
    assert _band_db(out, whoosh_at - 0.3, whoosh_at + 0.3, 2800, 3200) > -60  # 효과음이 있다
    assert _band_db(out, whoosh_at - 0.3, whoosh_at + 0.3, 2800, 3200) < voice_db  # 음성보다 작다
    quiet = _band_db(out, 3.4, 4.6, 20, 20000)  # 음성·효과음이 없는 구간
    assert quiet < voice_db - 40  # 배경음악이 없다


def test_wide_picture_sits_between_hook_band_and_subtitles():
    placed = frames.place(Image.new("RGB", (1600, 900), (255, 0, 0)))
    assert placed.size == (1080, 1920)
    assert placed.getpixel((540, 710)) == (255, 0, 0)  # 무대 460~960 가운데
    assert placed.getpixel((540, 400)) != (255, 0, 0)  # 훅 띠 자리는 흐린 배경
    assert placed.getpixel((540, 1050)) != (255, 0, 0)  # 자막 띠(980~1120) 자리도


@pytest.mark.parametrize("scale", [1, 0.5])
def test_our_shorts_frame_keeps_only_the_middle_picture(scale):
    short = Image.new("RGB", (1080, 1920), (0, 0, 255))
    short.paste((255, 0, 0), (0, 460, 1080, 1280))  # 가운데 화면만 빨강, 훅 띠·자막 자리는 파랑
    placed = frames.place(short.resize((int(1080 * scale), int(1920 * scale)), Image.Resampling.NEAREST))
    assert placed.getpixel((540, 470)) == (255, 0, 0)
    assert placed.getpixel((540, frames.STAGE_BOTTOM - 10)) == (255, 0, 0)
    assert placed.getpixel((540, frames.STAGE_BOTTOM + 10)) != (255, 0, 0)  # 무대 아래(자막 띠)는 비운다


def test_cards_fill_the_picture_area():
    for card in (frames.stats_card(COMMITS, 10), frames.log_card(COMMITS), frames.text_card("색이 살아나요", 3)):
        assert card.size == (frames.FG_W, frames.FG_H)


def test_long_hook_is_split_near_the_middle():
    assert frames.balance("짧은 제목") == "짧은 제목"
    assert frames.balance("CutPick, 하루 만에 달라진 것?") == "CutPick, 하루\n만에 달라진 것?"


def _frame(path, t):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(t), "-i", str(path), "-frames:v", "1", "-vf",
                          "scale=270:480,format=gray", "-f", "rawvideo", "-"], check=True, capture_output=True).stdout
    return np.frombuffer(raw, np.uint8).astype(float)


def test_first_scene_pushes_in_and_later_scenes_hold(tmp_path):
    """첫 장면만 처음 2초 동안 움직이고(밀어 들어가기) 그 뒤와 둘째 장면은 멈춰 있다."""
    pic = Image.new("RGB", (1600, 900), (40, 120, 200))
    for x in range(0, 1600, 80):  # 움직임이 보이도록 줄무늬
        pic.paste((250, 250, 250), (x, 0, x + 20, 900))
    stills = [frames.scene_still(pic, "같은 사람이 둘로 나뉘던 문제 고쳤어요", "자막이에요", [], tmp_path, "s1", lead=True),
              frames.scene_still(pic, "같은 사람이 둘로 나뉘던 문제 고쳤어요", "둘째 자막이에요", [], tmp_path, "s2")]
    out = tmp_path / "v.mp4"
    subprocess.run(video.build_command(stills, [3.0, 3.0], 0.4, [], out), check=True)
    assert np.abs(_frame(out, 0.05) - _frame(out, 1.9)).mean() > 2  # 첫 2초에 움직인다
    assert np.abs(_frame(out, 2.1) - _frame(out, 2.5)).mean() < 1  # 그 뒤 멈춘다
    assert np.abs(_frame(out, 3.5) - _frame(out, 5.0)).mean() < 1  # 둘째 장면은 정지


@pytest.mark.parametrize("text", ["같은 사람이 둘로 나뉘던 문제, 오늘 고쳤어요",
                                  "얼굴이 조금만 돌아가도 다른 사람으로 봤던 인물 묶기를 오늘 처음부터 다시 고쳐 썼어요"])
def test_hook_head_and_subtitle_stay_in_instagram_safe_area(text):
    from PIL import ImageDraw

    def drawn(paint):
        img = Image.new("RGBA", (frames.W, frames.H), (0, 0, 0, 0))
        paint(img)
        return img.getchannel("A").getbbox()

    hook = drawn(lambda img: frames._hook(img, text))
    head = drawn(lambda img: frames._running_head(ImageDraw.Draw(img), text))
    sub = drawn(lambda img: frames._subtitle(ImageDraw.Draw(img), text, []))
    assert hook[1] >= 220 and head[1] >= 220  # 인스타 위 UI 아래
    assert sub[3] <= 1540  # 인스타 아래 UI(약 380px) 위
    assert max(hook[2], head[2], sub[2]) <= frames.W - frames.RIGHT_SAFE
