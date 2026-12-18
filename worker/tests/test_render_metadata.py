"""/video 숏폼 결과에 원본 폰 영상의 위치 좌표·촬영 시각·챕터가 남지 않는지(-map_metadata -1 -map_chapters -1).

FFmpeg는 기본으로 첫 입력의 전역 메타데이터를 옮긴다. mp4는 위치를 글자가 아니라 `loci` 상자(고정소수점)로 쓰므로
ffprobe JSON과 원 바이트(좌표 문자열, loci·©xyz 상자, Apple 키) 둘 다 본다. CI처럼 ffmpeg가 있다고 전제한다.
"""

import json
import subprocess
from pathlib import Path

import pytest

from media.probe import MediaInfo
from plan.silent import extract_frames
from render.compose import build_command, build_encode_command
from runner.handlers.render import handle_render
from runner.jobs import Context, Job

COORD = "+37.5665+126.9780/"
APPLE_KEY = "com.apple.quicktime.location.ISO6709"
SHOT_AT = "2026-01-01T09:00:00.000000Z"
LEAKS = (b"37.5665", b"126.978", b"loci", b"\xa9xyz", b"ISO6709", b"com.apple.quicktime.location", b"2026-01-01")
FACES = {"version": 1, "sample_fps": 5, "tracks": [
    {"track_id": "t2", "person_id": "p2", "boxes": [[t / 5, 0.4, 0.4, 0.2, 0.2] for t in range(16)]}]}


def ffprobe(path) -> dict:
    return json.loads(subprocess.run(["ffprobe", "-v", "error", "-print_format", "json", "-show_format",
                                      "-show_streams", "-show_chapters", str(path)],
                                     check=True, capture_output=True, text=True).stdout)


def assert_clean(path):
    probed = ffprobe(path)
    assert not probed.get("chapters"), f"{path.name}에 챕터가 남았다"
    tags = json.dumps([probed["format"].get("tags", {})] + [s.get("tags", {}) for s in probed["streams"]],
                      ensure_ascii=False)
    for word in ("location", "37.5665", "ISO6709", "creation_time"):
        assert word not in tags, f"{path.name}의 태그에 {word}가 남았다: {tags}"
    raw = path.read_bytes()
    for leak in LEAKS:
        assert leak not in raw, f"{path.name}의 바이트에 {leak!r}가 남았다"


@pytest.fixture(params=["mov", "mp4"])
def phone_video(request, tmp_path):
    """폰 원본처럼 위치·촬영 시각·챕터를 심은 3초 영상. mov는 Apple 키를 글자로, mp4는 loci 상자로 쓴다."""
    meta = tmp_path / "chapters.txt"
    meta.write_text(";FFMETADATA1\n[CHAPTER]\nTIMEBASE=1/1000\nSTART=0\nEND=1500\ntitle=챕터\n", encoding="utf-8")
    src = tmp_path / f"phone.{request.param}"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=s=640x360:r=10:d=3",
                    "-f", "lavfi", "-i", "sine=frequency=440:duration=3", "-i", str(meta), "-map", "0:v", "-map", "1:a",
                    "-map_chapters", "2", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac",
                    "-shortest", "-metadata", f"location={COORD}", "-metadata", f"{APPLE_KEY}={COORD}",
                    "-metadata", f"creation_time={SHOT_AT}",
                    *(["-movflags", "use_metadata_tags"] if request.param == "mov" else []), str(src)],
                   check=True, capture_output=True)
    probed = ffprobe(src)
    assert probed["format"]["tags"].get("location") == COORD  # 원본에는 좌표가 있어야 시험이 뜻이 있다
    assert probed["chapters"]
    return src


def render(video, out, *, blur):
    if blur:
        (out / "analysis").mkdir(parents=True, exist_ok=True)
        (out / "analysis/faces.json").write_text(json.dumps(FACES), encoding="utf-8")
    edl = {"version": 1, "cuts": [{"start": 0.2, "end": 1.4}, {"start": 1.8, "end": 2.8}], "hook_title": "훅",
           "subtitles": [{"start": 0, "end": 1, "text": "자막", "emphasis_words": []}], "end_card": "끝"}
    payload = {"protagonist_person_ids": [], "blur_enabled": blur,
               "shorts": [{"short_id": "s1", "index": 0, "title": "t", "style": "highlight", "start": 0, "end": 3,
                           "edl": edl}]}
    job = Job(job_id="j1", project_id="p1", kind="render", attempt=1, payload=payload, source_url=video.as_uri())
    urls = lambda put, get: {"put": {n: (out / n).as_uri() for n in put},  # noqa: E731
                             "get": {n: (out / n).as_uri() for n in get}}
    handle_render(job, Context(job=job, artifact_urls=urls))
    return out / "shorts/s1.mp4"


@pytest.mark.parametrize("blur", [False, True], ids=["one-pass", "two-pass-blur"])
def test_render_output_has_no_location_or_chapters(phone_video, tmp_path, blur):
    out = render(phone_video, tmp_path / "out", blur=blur)
    assert ffprobe(out)["streams"]  # 영상은 만들어졌다
    assert_clean(out)


def test_scene_frames_have_no_location(phone_video, tmp_path):
    for jpg in extract_frames(phone_video, [(0.0, 1.0), (1.0, 3.0)], tmp_path):
        assert_clean(jpg)


INFO = MediaInfo(duration=3, width=640, height=360, fps=10, has_audio=True, rotation=0)
EDL = {"version": 1, "cuts": [{"start": 0, "end": 1}]}


@pytest.mark.parametrize("command", [
    build_command(Path("src.mov"), INFO, EDL, [], Path("out.mp4")),
    build_encode_command(Path("src.mov"), INFO, EDL, [], Path("out.mp4")),
], ids=["one-pass", "encode"])
def test_commands_drop_metadata_and_map_only_filter_outputs(command):
    assert command[-1] == "out.mp4"
    tail = command[command.index("-filter_complex"):]
    assert ["-map_metadata", "-1"] == tail[tail.index("-map_metadata"):tail.index("-map_metadata") + 2]
    assert ["-map_chapters", "-1"] == tail[tail.index("-map_chapters"):tail.index("-map_chapters") + 2]
    # 데이터 스트림(위치 트랙 등)이 따라오지 않도록 내보내는 스트림은 필터 결과뿐이다
    maps = [tail[i + 1] for i, a in enumerate(tail) if a == "-map"]
    assert maps == ["[vout]", "[ac]"]
