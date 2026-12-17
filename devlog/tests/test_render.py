"""실제 FFmpeg로 짧게 만들어 길이·크기·오디오를 확인한다. 장면 카드와 캡션도 확인한다."""

import json
import subprocess
from datetime import date

import pytest
from PIL import Image

from devlog import frames, music, video
from devlog.sources import Commit

COMMITS = [Commit(f"c{i}", f"0{i}:00", f"feat(worker): 기능 {i}을 넣는다", 3, 1) for i in range(10)]


def _probe(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height:format=duration",
                          "-of", "json", str(path)], check=True, capture_output=True, text=True).stdout
    return json.loads(out)


def test_short_render_has_size_length_and_audio(tmp_path):
    wide = Image.new("RGB", (1600, 900), (40, 120, 200))
    tall = Image.new("RGB", (1080, 1920), (200, 80, 40))
    stills = [frames.scene_still(wide, "오늘 뭐가 바뀌었을까?", "얼굴이 자동으로\n흐려져요", ["얼굴이"], tmp_path, "s1"),
              frames.scene_still(tall, "오늘 뭐가 바뀌었을까?", "", [], tmp_path, "s2")]
    stills.append(frames.end_still(stills[-1], 10, tmp_path))
    song = tmp_path / "song.mp3"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=440:duration=6", str(song)],
                   check=True)
    out = tmp_path / "devlog.mp4"
    durations = [1.0, 1.0, 1.2]
    subprocess.run(video.build_command(stills, durations, 0.4, song, 0.5, out), check=True)

    info = _probe(out)
    kinds = {s["codec_type"]: s for s in info["streams"]}
    assert (kinds["video"]["width"], kinds["video"]["height"]) == (1080, 1920)
    assert "audio" in kinds
    assert abs(float(info["format"]["duration"]) - video.total(durations, 0.4)) < 0.15


def test_wide_picture_sits_between_hook_band_and_subtitles():
    placed = frames.place(Image.new("RGB", (1600, 900), (255, 0, 0)))
    assert placed.size == (1080, 1920)
    assert placed.getpixel((540, 960)) == (255, 0, 0)
    assert placed.getpixel((540, 400)) != (255, 0, 0)  # 훅 띠 자리는 흐린 배경
    assert placed.getpixel((540, 1400)) != (255, 0, 0)  # 자막 자리도


@pytest.mark.parametrize("scale", [1, 0.5])
def test_our_shorts_frame_keeps_only_the_middle_picture(scale):
    short = Image.new("RGB", (1080, 1920), (0, 0, 255))
    short.paste((255, 0, 0), (0, 460, 1080, 1280))  # 가운데 화면만 빨강, 훅 띠·자막 자리는 파랑
    placed = frames.place(short.resize((int(1080 * scale), int(1920 * scale)), Image.Resampling.NEAREST))
    assert placed.getpixel((540, 470)) == (255, 0, 0)
    assert placed.getpixel((540, 1270)) == (255, 0, 0)


def test_cards_fill_the_picture_area():
    for card in (frames.stats_card(COMMITS, 10), frames.log_card(COMMITS), frames.text_card("색이 살아나요", 3)):
        assert card.size == (frames.FG_W, frames.FG_H)


def test_long_hook_is_split_near_the_middle():
    assert frames.balance("짧은 제목") == "짧은 제목"
    assert frames.balance("CutPick, 하루 만에 달라진 것?") == "CutPick, 하루\n만에 달라진 것?"


def test_music_pick_is_stable_and_covers_tracks():
    days = [date(2026, 12, d) for d in range(1, 9)]
    assert music.pick(days[0]) == music.pick(days[0])
    assert {music.pick(d) for d in days} == set(music.TRACKS)
    assert all(t.license == "CC0" for t in music.TRACKS)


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
