"""영상 여행일지·브이로그(diary_compose·diary_render) 테스트. 가짜 claude 실행기·가짜 검출기를 쓰고 영상은 ffmpeg로 만든다.

좌표는 location·ISO6709 태그를 심은 mov로 실제로 확인한다: LLM 입력·결과 JSON·meta.json·로그·clean 장면·덮어쓴 원본·
결과 mp4(ffprobe JSON과 원 바이트) 어디에도 소수점 2~6자리 좌표 문자열이 없다.
"""

import base64
import io
import json
import logging
import subprocess
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from faces.models import Det
from llm import diary as diary_llm
from llm.caption import DIARY_SYSTEMS, part_headings, write_diary_post
from llm.claude_cli import LlmOutputError
from llm.diary import Candidate, assemble, check_storyboard, compose_diary
from media import geo, video_meta
from media.sanitize import blur_photos, pick_protagonist
from runner.handlers import diary_compose as handler
from runner.handlers import diary_render as render_handler
from runner.handlers.diary_compose import handle_diary_compose
from runner.handlers.diary_render import handle_diary_render
from runner.handlers.render import render_short
from runner.jobs import Context, Job, Rejected
from runner.loop import DEADLINES
from tests.test_travel import HAEUNDAE, assert_clean_text, gps_photo

CITIES = [(35.1796, 129.0756, "부산", "Asia/Seoul"), (37.5665, 126.9780, "서울", "Asia/Seoul"),
          (35.6895, 139.6917, "도쿄", "Asia/Tokyo")]
ISO = f"+{HAEUNDAE[0]:.6f}+{HAEUNDAE[1]:.6f}+012.000/"
LOCATION = f"+{HAEUNDAE[0]:.4f}+{HAEUNDAE[1]:.4f}/"


def make_clip(path: Path, seconds: float, *, audio: str = "tone", rotate: int = 0, tags: dict | None = None,
              coords_subtitle: bool = False, size: str = "320x180") -> Path:
    """lavfi 영상. tags는 형식 태그, rotate는 표시 회전, coords_subtitle이면 좌표 글이 든 자막 스트림을 더한다."""
    raw = path.with_name(path.stem + "-raw.mp4")
    cmd = ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc2=size={size}:rate=10:duration={seconds}"]
    if audio == "tone":
        cmd += ["-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}"]
    elif audio == "silence":
        cmd += ["-f", "lavfi", "-i", f"anullsrc=r=44100:cl=mono:d={seconds}"]
    cmd += ["-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-threads", "2"]
    cmd += (["-c:a", "aac", "-shortest"] if audio else []) + [str(raw)]
    subprocess.run(cmd, check=True, capture_output=True)
    cmd = ["ffmpeg", "-v", "error", "-y", *(["-display_rotation", str(rotate)] if rotate else []), "-i", str(raw)]
    if coords_subtitle:
        srt = path.with_name(path.stem + ".srt")
        srt.write_text(f"1\n00:00:00,000 --> 00:00:02,000\n{HAEUNDAE[0]:.6f},{HAEUNDAE[1]:.6f}\n", encoding="utf-8")
        cmd += ["-i", str(srt), "-map", "0", "-map", "1", "-c:s", "mov_text"]
    cmd += ["-c:v", "copy", "-c:a", "copy"]
    for k, v in (tags or {}).items():
        cmd += ["-metadata", f"{k}={v}"]
    subprocess.run(cmd + ["-movflags", "use_metadata_tags", str(path)], check=True, capture_output=True)
    return path


def ffprobe_json(path: Path) -> str:
    return subprocess.run(["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams",
                           str(path)], check=True, capture_output=True, text=True).stdout


def assert_no_coord_bytes(path: Path):
    data = path.read_bytes()
    for v in HAEUNDAE:
        for d in range(2, 7):
            assert f"{v:.{d}f}".encode() not in data, (path.name, d)


def board_answer(candidates=(1, 2, 3)):
    return {"hook_title": "바다 보러 간 날",
            "scenes": [{"candidate": c, "caption": "파도 소리 들려요", "caption_at": "bottom"} for c in candidates],
            "end_card": {"title": "부산 여행", "cta": "", "seconds": 3.0}, "music": "calm"}


class FakeRun:
    """claude -p 대신 시스템 프롬프트로 구성표·글을 골라 답하고 넣은 명령과 stdin을 남긴다."""

    def __init__(self, answer=None, post=None):
        self.answer = answer or board_answer()
        self.post = post or {"title": "x"}  # 기본은 틀린 글: 글 없이 완료
        self.inputs, self.commands, self.board_inputs, self.post_inputs = [], [], [], []

    def __call__(self, command, **kwargs):
        self.commands.append(command)
        self.inputs.append(kwargs["input"])
        system = command[command.index("--system-prompt") + 1]
        if system in DIARY_SYSTEMS.values():
            self.post_inputs.append(kwargs["input"])
            answer = self.post
        else:
            assert system in diary_llm.SYSTEMS.values()
            self.board_inputs.append(json.loads(kwargs["input"]))
            answer = self.answer
        stdout = json.dumps({"type": "result", "subtype": "success", "is_error": False,
                             "result": json.dumps(answer, ensure_ascii=False)})
        return subprocess.CompletedProcess(command, 0, stdout=stdout, stderr="")


class FakeDetectors:
    """얼굴·번호판을 찾지 않고 몇 번 불렸는지만 센다."""

    def __init__(self):
        self.calls = 0

    def faces(self):
        def detect(img):
            self.calls += 1
            return []
        return detect, lambda img, det: np.ones(4, np.float32) / 2

    def plates(self):
        return lambda img: []


def store_with(root: Path, files: list[Path]) -> tuple[Path, list[dict]]:
    store = root / "store"
    (store / "inputs").mkdir(parents=True)
    items = []
    for n, src in enumerate(files, 1):
        name = f"inputs/{n}{src.suffix}"
        (store / name).write_bytes(src.read_bytes())
        items.append({"name": name, "kind": "clip" if src.suffix in (".mp4", ".mov") else "photo"})
    return store, items


def diary_job(store: Path, items: list[dict], *, style="travel", show_place=True, blur=True, puts=None,
              prompt="친구 민수랑 부산 바다 보러 감"):
    job = Job("j1", "p1", "diary_compose", 1, {"style": style, "prompt": prompt, "items": items,
                                               "show_place": show_place, "blur": blur})

    def urls(put, get):
        if puts is not None:
            puts.extend(put)
        return {"put": {n: (store / n).as_uri() for n in put}, "get": {n: (store / n).as_uri() for n in get}}
    return job, Context(job, urls)


def places_loader():
    return geo.Places(CITIES)


# --- 끝에서 끝: 한 번 돌리고 여러 테스트가 결과를 본다 ---

class Captured(logging.Handler):
    def __init__(self):
        super().__init__(logging.DEBUG)
        self.lines = []

    def emit(self, record):
        self.lines.append(self.format(record))


@pytest.fixture(scope="module")
def e2e(tmp_path_factory):
    root = tmp_path_factory.mktemp("diary")
    src = root / "src"
    src.mkdir()
    files = [make_clip(src / "a.mov", 8, rotate=90, coords_subtitle=True,
                       tags={"location": LOCATION, "com.apple.quicktime.location.ISO6709": ISO,
                             "com.apple.quicktime.creationdate": "2026-12-03T14:05:00+0900",
                             "creation_time": "2026-12-03T05:05:00Z"}),
             make_clip(src / "b.mp4", 4, audio="silence", tags={"creation_time": "2026-12-03T00:00:00Z"}),
             gps_photo(src / "c.jpg", taken=None)]
    original_a = ffprobe_json(files[0])
    store, items = store_with(root, files)
    puts: list[str] = []
    job, ctx = diary_job(store, items, puts=puts)
    run, det = FakeRun(), FakeDetectors()
    captured = Captured()
    logging.getLogger().addHandler(captured)
    level = logging.getLogger().level
    logging.getLogger().setLevel(logging.DEBUG)
    env = pytest.MonkeyPatch()  # 모듈 범위라 conftest의 함수 범위 설정(가짜 키, claude 경로)을 직접 둔다
    env.setenv("ANTHROPIC_API_KEY", "sk-test")
    env.setenv("CUTPICK_LLM_ROUTE", "claude")
    env.delenv("CUTPICK_DEFAULT_TZ", raising=False)
    try:
        out = handle_diary_compose(job, ctx, run=run, face_loader=det.faces, plate_loader=det.plates,
                                   places_loader=places_loader)
        music = root / "music.wav"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=frequency=220:duration=70",
                        str(music)], check=True, capture_output=True)
        names = [f"clean/scenes/{k}.mp4" for k in range(1, len(out["storyboard"]["scenes"]) + 1)]
        rjob = Job("j2", "p1", "diary_render", 1, {"storyboard": out["storyboard"], "scenes": names})
        with pytest.MonkeyPatch.context() as mp:
            mp.setattr(render_handler, "track_for", lambda mood, key=None: (music, 0.0))
            rendered = handle_diary_render(rjob, Context(rjob, ctx.artifact_urls))
    finally:
        env.undo()
        logging.getLogger().removeHandler(captured)
        logging.getLogger().setLevel(level)
    return {"out": out, "store": store, "items": items, "puts": puts, "run": run, "det": det,
            "log": "\n".join(captured.lines), "rendered": rendered, "original_a": original_a}


def test_original_mov_really_carries_coordinates(e2e):
    """시험 입력이 정말로 좌표 태그와 좌표 자막을 갖고 있다(검사가 비어서 통과하지 않게)."""
    assert ISO in e2e["original_a"] and LOCATION in e2e["original_a"] and '"subtitle"' in e2e["original_a"]
    assert video_meta.read_clip_meta(Path(__file__)) == (None, None)  # 영상이 아니면 아무것도 읽지 않는다


def test_e2e_no_coordinates_anywhere(e2e):
    store, run = e2e["store"], e2e["run"]
    texts = [*run.inputs, *(" ".join(c) for c in run.commands), json.dumps(e2e["out"], ensure_ascii=False),
             json.dumps(e2e["rendered"]), (store / "diary/meta.json").read_text(encoding="utf-8"), e2e["log"]]
    for text in texts:
        assert_clean_text(text)
    videos = [*sorted((store / "clean/scenes").glob("*.mp4")), store / "shorts/diary-1.mp4",
              *(store / it["name"] for it in e2e["items"] if it["kind"] == "clip")]
    assert len(videos) == len(e2e["out"]["storyboard"]["scenes"]) + 3
    for path in videos:
        meta = ffprobe_json(path)
        assert_clean_text(meta)
        tags = [t for part in [json.loads(meta)["format"], *json.loads(meta)["streams"]]
                for t in part.get("tags", {})]
        assert not [t for t in tags if "location" in t.lower() or "creation" in t.lower()], (path.name, tags)
        assert_no_coord_bytes(path)
    photo = store / e2e["items"][2]["name"]
    assert_no_coord_bytes(photo)
    assert not Image.open(photo).getexif()


def test_e2e_overwritten_clip_has_only_video_audio_and_keeps_rotation(e2e):
    store, items = e2e["store"], e2e["items"]
    data = json.loads(ffprobe_json(store / items[0]["name"]))
    assert [s["codec_type"] for s in data["streams"]] == ["video", "audio"]  # 자막·데이터 스트림 없음
    rotation = [sd.get("rotation") for sd in data["streams"][0].get("side_data_list", [])]
    assert rotation == [90]
    assert "creation_time" not in json.dumps(data)


def test_e2e_meta_order_and_time_zones(e2e):
    meta = json.loads((e2e["store"] / "diary/meta.json").read_text(encoding="utf-8"))
    assert meta == {"version": 1, "items": [
        {"index": 1, "kind": "clip", "taken_at": "2026-12-03T14:05:00", "place": "부산", "duration": 8.0},
        {"index": 2, "kind": "clip", "taken_at": "2026-12-03T09:00:00", "place": None, "duration": 4.0},
        {"index": 3, "kind": "photo", "taken_at": None, "place": "부산"}]}
    # 시간순: b(09:00) → a(14:05) → 사진(시각 없음). LLM이 본 후보의 item·시간대가 그 순서다
    block = e2e["run"].board_inputs[0]["message"]["content"][-1]["text"]
    cands = json.loads(block.split("<prompt_json>\n")[1].split("\n</prompt_json>")[0])["candidates"]
    assert [c["item"] for c in cands] == sorted(c["item"] for c in cands)
    assert cands[0] | {"seconds": 0} == {"candidate": 1, "item": 1, "date": "2026-12-03", "part_of_day": "아침",
                                         "place": None, "seconds": 0, "speech": False}
    assert {c["item"]: c["part_of_day"] for c in cands} == {1: "아침", 2: "낮", 3: None}
    assert cands[-1]["place"] == "부산" and cands[-1]["speech"] is False
    assert set(cands[0]) == {"candidate", "item", "date", "part_of_day", "place", "seconds", "speech"}


def test_e2e_frames_sent_to_claude_are_small_jpegs_without_exif(e2e):
    content = e2e["run"].board_inputs[0]["message"]["content"]
    images = [base64.b64decode(b["source"]["data"]) for b in content if b["type"] == "image"]
    assert len(images) >= 3
    for data in images:
        img = Image.open(io.BytesIO(data))
        assert img.format == "JPEG" and max(img.size) <= 512 and not img.getexif() and b"Exif" not in data


def test_e2e_upload_order(e2e):
    n = len(e2e["out"]["storyboard"]["scenes"])
    assert e2e["puts"] == ["diary/meta.json", *(f"clean/scenes/{k}.mp4" for k in range(1, n + 1)),
                           *(it["name"] for it in e2e["items"]), "shorts/diary-1.mp4"]


def test_e2e_storyboard_and_clean_scene_format(e2e):
    board = e2e["out"]["storyboard"]
    assert set(e2e["out"]) == {"storyboard"}  # 글이 틀려도 영상은 완료
    check_storyboard(board, 3)
    assert 15 <= diary_llm.total_seconds(board) <= 60
    sounds = {s["item"]: s["sound"] for s in board["scenes"]}
    assert sounds.get(2) == "original" and sounds.get(1, "music") == "music" and sounds.get(3, "music") == "music"
    for s in board["scenes"]:
        assert (s["motion"] is None) == (s["item"] != 3)
    for k, scene in enumerate(board["scenes"], 1):
        data = json.loads(ffprobe_json(e2e["store"] / f"clean/scenes/{k}.mp4"))
        v, a = data["streams"]
        assert (v["width"], v["height"], v["avg_frame_rate"]) == (1080, 1920, "30/1")
        assert (a["codec_name"], a["sample_rate"], a["channels"]) == ("aac", "48000", 2)
        assert float(data["format"]["duration"]) == pytest.approx(scene["end"] - scene["start"], abs=0.1)
    assert e2e["det"].calls > 0  # 흐림 켬: 검출기를 실제로 돌렸다


def test_e2e_render_output(e2e):
    board = e2e["out"]["storyboard"]
    assert e2e["rendered"] == {"outputs": [{"short_id": "diary-1", "output_name": "shorts/diary-1.mp4",
                                            "duration": round(diary_llm.total_seconds(board), 1)}]}
    data = json.loads(ffprobe_json(e2e["store"] / "shorts/diary-1.mp4"))
    assert float(data["format"]["duration"]) == pytest.approx(diary_llm.total_seconds(board), abs=0.15)
    assert [s["codec_type"] for s in data["streams"]] == ["video", "audio"]


# --- 흐림 fail closed, 상한, 도시 표 ---

@pytest.fixture
def small_inputs(tmp_path):
    src = tmp_path / "src"
    src.mkdir()
    return [make_clip(src / "a.mp4", 3, tags={"location": LOCATION}), make_clip(src / "b.mp4", 3),
            gps_photo(src / "c.jpg")]


@pytest.mark.parametrize("missing", ["faces", "plates"])
def test_blur_without_models_fails_closed_before_any_upload(tmp_path, small_inputs, missing):
    store, items = store_with(tmp_path, small_inputs)
    before = {it["name"]: (store / it["name"]).read_bytes() for it in items}
    puts = []
    job, ctx = diary_job(store, items, puts=puts)
    d = FakeDetectors()
    with pytest.raises(RuntimeError, match="모델이 없어"):
        handle_diary_compose(job, ctx, run=FakeRun(), places_loader=places_loader,
                             face_loader=(lambda: None) if missing == "faces" else d.faces,
                             plate_loader=(lambda: None) if missing == "plates" else d.plates)
    assert puts == []
    assert {n: (store / n).read_bytes() for n in before} == before


@pytest.mark.parametrize("lengths", [[181.0, 3.0], [150.0, 150.0, 150.0, 151.0]])
def test_too_long_clips_are_rejected(tmp_path, monkeypatch, lengths):
    src = tmp_path / "src"
    src.mkdir()
    files = [make_clip(src / f"{k}.mp4", 1) for k in range(len(lengths))] + [gps_photo(src / "p.jpg")]
    store, items = store_with(tmp_path, files)
    durations = iter(lengths)
    real = handler.probe
    monkeypatch.setattr(handler, "probe", lambda p: real(p).__class__(**{**real(p).__dict__,
                                                                          "duration": next(durations)}))
    puts = []
    job, ctx = diary_job(store, items, puts=puts)
    d = FakeDetectors()
    with pytest.raises(Rejected) as e:
        handle_diary_compose(job, ctx, run=FakeRun(), face_loader=d.faces, plate_loader=d.plates,
                             places_loader=places_loader)
    assert e.value.reason == "clips_too_long" and puts == []


def test_missing_city_table_retries_before_any_upload(tmp_path, small_inputs):
    from runner.jobs import Retryable

    store, items = store_with(tmp_path, small_inputs)
    puts = []
    job, ctx = diary_job(store, items, puts=puts)
    d = FakeDetectors()
    with pytest.raises(Retryable, match="도시 표"):
        handle_diary_compose(job, ctx, run=FakeRun(), face_loader=d.faces, plate_loader=d.plates,
                             places_loader=lambda: None)
    assert puts == []


@pytest.mark.parametrize("change, message", [
    (lambda p: p.update(style="cooking"), "style"),
    (lambda p: p["items"].__setitem__(0, {"name": "inputs/1.heic", "kind": "photo"}), "클립"),
    (lambda p: p.update(items=[{"name": f"inputs/{k}.jpg", "kind": "photo"} for k in (1, 2, 3)]), "하나 이상"),
    (lambda p: p.update(items=p["items"][:2]), "3~20"),
])
def test_payload_checks(tmp_path, small_inputs, change, message):
    store, items = store_with(tmp_path, small_inputs)
    job, ctx = diary_job(store, items)
    change(job.payload)
    with pytest.raises(ValueError, match=message):
        handle_diary_compose(job, ctx, run=FakeRun(), face_loader=lambda: None, plate_loader=lambda: None)


def test_deadlines_and_handlers_are_registered():
    from runner.handlers import HANDLERS

    assert DEADLINES["diary_compose"] == 60 * 60 and DEADLINES["diary_render"] == 30 * 60
    assert {"diary_compose", "diary_render"} <= set(HANDLERS)


# --- 메타 우선순위·시간대 ---

def test_apple_creationdate_wins_over_utc_creation_time(tmp_path):
    clip = make_clip(tmp_path / "a.mov", 1, audio=None, tags={
        "com.apple.quicktime.creationdate": "2026-12-03T23:30:00+0900", "creation_time": "2026-12-01T00:00:00Z",
        "com.apple.quicktime.location.ISO6709": ISO})
    taken, coords = video_meta.read_clip_meta(clip, geo.Places(CITIES))
    assert taken == "2026-12-03T23:30:00"
    assert coords == pytest.approx(HAEUNDAE, abs=1e-6)


def test_utc_creation_time_uses_city_time_zone_then_default(tmp_path, monkeypatch):
    tokyo = make_clip(tmp_path / "t.mp4", 1, audio=None,
                      tags={"creation_time": "2026-12-03T15:30:00Z", "location": "+35.6895+139.6917/"})
    nowhere = make_clip(tmp_path / "n.mp4", 1, audio=None, tags={"creation_time": "2026-12-03T15:30:00Z"})
    places = geo.Places(CITIES)
    assert video_meta.read_clip_meta(tokyo, places)[0] == "2026-12-04T00:30:00"
    assert video_meta.read_clip_meta(nowhere, places) == ("2026-12-04T00:30:00", None)  # 기본 Asia/Seoul
    monkeypatch.setenv("CUTPICK_DEFAULT_TZ", "Europe/London")
    assert video_meta.read_clip_meta(nowhere, places)[0] == "2026-12-03T15:30:00"
    assert video_meta.read_clip_meta(tokyo, None)[0] == "2026-12-03T15:30:00"  # 도시 표가 없으면 기본 시간대
    old = geo.Places([(35.6895, 139.6917, "도쿄")])  # 시간대 열 없는 3열 표
    assert old.timezone(35.68, 139.69) is None


def test_iso6709_parsing():
    assert video_meta.parse_iso6709("+35.1587+129.1604/") == (35.1587, 129.1604)
    assert video_meta.parse_iso6709("-33.8688-151.2093+010.000/") == (-33.8688, -151.2093)
    assert video_meta.parse_iso6709("+00.0000+000.0000/") is None
    assert video_meta.parse_iso6709("garbage") is None


def test_geo_table_reads_time_zone_column_and_old_three_columns(tmp_path):
    cities = ["1838524\tBusan\tBusan\tPusan\t35.10168\t129.03004\tP\tPPLA\tKR\t\t10\t\t\t\t3678555\t\t19\t"
              "Asia/Seoul\t2024-01-01\n"]
    rows = geo.build_table(cities, ["2\t1838524\tko\t부산\t\t1\t\t\t\t\n"])
    assert rows == ["35.1017\t129.0300\t부산\tAsia/Seoul"]
    table = tmp_path / "cities.tsv"
    table.write_text(rows[0] + "\n35.6895\t139.6917\t도쿄\n", encoding="utf-8")
    places = geo.load_places(table)
    assert places.nearest(35.1, 129.0) == "부산" and places.timezone(35.1, 129.0) == "Asia/Seoul"
    assert places.timezone(35.68, 139.69) is None


# --- 주인공 ---

def test_pick_protagonist_rule():
    assert pick_protagonist([({1}, 50.0), ({1, 2}, 3.0), ({2, 3}, 4.0)]) == 2  # 입력 2개 이상 중 나온 초가 큰 쪽
    assert pick_protagonist([({1, 2}, 9.0), ({1, 2, 3}, 1.0)]) == 1  # 입력 수가 먼저
    assert pick_protagonist([({1, 2}, 3.0), ({2, 3}, 3.0)]) == 0  # 같으면 앞 묶음
    assert pick_protagonist([({1}, 99.0), ({2}, 1.0)]) is None


def face(x, y, label, side=80):
    pts = (x + 20, y + 25, x + 60, y + 25, x + 40, y + 45, x + 25, y + 60, x + 55, y + 60)
    return Det(float(x), float(y), float(side), float(side), 0.95, label, tuple(map(float, pts)))


def checker(size=400):
    yy, xx = np.mgrid[0:size, 0:size]
    return np.where(((yy // 4) + (xx // 4)) % 2 == 0, 255, 0).astype(np.uint8)[..., None].repeat(3, 2)


def test_blur_photos_keep_overrides_own_choice():
    images = [checker(), checker()]
    before = [i.copy() for i in images]
    faces = {0: [face(40, 40, "A"), face(250, 250, "B")], 1: [face(40, 40, "A")]}
    lookup = {id(img): faces[k] for k, img in enumerate(images)}
    counts = blur_photos(images, lambda img: lookup[id(img)], lambda img, det: np.ones(4, np.float32),
                         lambda img: [], keep=lambda i, det: i == 0 and det.extra == "B")
    assert counts["protagonist_faces"] == 1 and counts["blurred_faces"] == 2
    assert np.array_equal(images[0][250:330, 250:330], before[0][250:330, 250:330])  # 남긴 B
    assert not np.array_equal(images[0][40:120, 40:120], before[0][40:120, 40:120])
    assert not np.array_equal(images[1][40:120, 40:120], before[1][40:120, 40:120])


def test_clip_tracks_and_photo_faces_share_one_protagonist():
    from faces.tracks import Track

    def track(vec, n, start=0.0):
        t = Track(boxes=[(start + i / 5, 0.1, 0.1, 0.2, 0.2) for i in range(n)])
        t.embeds = [(0.95, np.asarray(vec, np.float32))]
        return t
    a, b = [1, 0, 0, 0], [0, 1, 0, 0]
    clips = {1: handler.ClipFaces(), 2: handler.ClipFaces()}
    clips[1].tracks = [track(a, 5), track(b, 50)]  # b는 클립 하나에만 오래 나온다
    clips[1].plates = [[[0.0, 0.5, 0.5, 0.1, 0.05]]]
    photo = checker()
    photos = {3: photo}
    vecs = {"A": a, "B": b}
    handler._choose_protagonist(clips, photos, lambda img: [face(40, 40, "A")],
                                lambda img, det: np.asarray(vecs[det.extra], np.float32), lambda img: [])
    assert len(clips[1].keep) == 1 and clips[1].keep[0][0][0] == 0.0  # a(클립 1·사진 3)가 주인공
    assert len(clips[1].blur) == 2  # b 트랙 + 번호판
    assert np.array_equal(photo[40:120, 40:120], checker()[40:120, 40:120])  # 사진의 주인공 얼굴은 그대로


# --- 2층: 프레임별 검출 ---

@pytest.fixture
def portrait_clip(tmp_path):
    return make_clip(tmp_path / "p.mp4", 1, audio=None, size="360x640")


def _frame_std(path: Path, box) -> float:
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", "0.5", "-i", str(path), "-frames:v", "1", "-f", "rawvideo",
                          "-pix_fmt", "gray", "-"], check=True, capture_output=True).stdout
    img = np.frombuffer(raw, np.uint8).reshape(1920, 1080).astype(np.float32)
    x0, y0, x1, y1 = box
    return float(img[y0:y1, x0:x1].std())


def _render(src, work, **kw):
    from media.probe import probe

    edl = {"cuts": [{"start": 0.0, "end": 1.0}], "subtitles": [], "reframe": [], "hook_title": None, "end_card": None,
           "filter": None}
    return render_short(src, probe(src), edl, work, None, **kw)


REGION = (300, 600, 700, 1000)  # 출력(=앞 화면) 화소


def test_per_frame_detection_blurs_face_missed_by_tracks(tmp_path, portrait_clip):
    plain = _render(portrait_clip, tmp_path / "plain")
    seen = []

    def detect(frame):
        seen.append(frame.shape)
        return [Det(320.0, 620.0, 360.0, 360.0, 0.95)]
    blurred = _render(portrait_clip, tmp_path / "blur", detect_each_frame=detect)
    assert seen and seen[0] == (1920, 1080, 3) and len(seen) == 10  # 모든 프레임(10fps 1초)
    assert _frame_std(blurred, REGION) < _frame_std(plain, REGION) / 2


def test_per_frame_detection_keeps_protagonist_box_sharp(tmp_path, portrait_clip):
    plain = _render(portrait_clip, tmp_path / "plain")
    # 주인공 트랙 상자(원본 화면 비율)가 검출과 같은 자리
    keep = [[[t / 5, 320 / 1080, 620 / 1920, 360 / 1080, 360 / 1920] for t in range(6)]]
    kept = _render(portrait_clip, tmp_path / "keep", keep=keep,
                   detect_each_frame=lambda f: [Det(320.0, 620.0, 360.0, 360.0, 0.95)])
    assert _frame_std(kept, REGION) == pytest.approx(_frame_std(plain, REGION), rel=0.1)


# --- 구성표 맞추기 ---

def clip(item, start, end, lo=None, hi=None, speech=(), edges=()):
    return Candidate(item, "clip", start, end, start if lo is None else lo, end if hi is None else hi,
                     list(speech), list(edges))


def test_assemble_grows_to_15_seconds_and_decides_sound():
    cands = [clip(1, 0, 3, 0, 6, speech=[(0, 6)]), clip(2, 1, 4, 0, 7), Candidate(3, "photo", 0, 3)]
    board = assemble(board_answer(), cands, 3)
    assert diary_llm.total_seconds(board) >= 15
    assert [s["sound"] for s in board["scenes"]] == ["original", "music", "music"]
    assert [s["motion"] for s in board["scenes"]][:2] == [None, None]
    assert board["scenes"][2]["motion"] in diary_llm.MOTIONS
    for s, c in zip(board["scenes"], cands):
        assert c.lo <= s["start"] and (c.kind == "photo" or s["end"] <= c.hi)


def test_assemble_snaps_to_silence_edges():
    cands = [clip(1, 2.0, 5.0, 0.5, 6.5, edges=[1.4, 5.6]), Candidate(2, "photo", 0, 3), Candidate(3, "photo", 0, 3)]
    board = assemble(board_answer(), cands, 3)
    assert board["scenes"][0]["start"] == 1.4


def test_assemble_adds_unused_candidates_when_too_short_and_fails_when_impossible():
    cands = [clip(1, 0, 2, 0, 2), clip(1, 2, 4, 2, 4), clip(2, 0, 2, 0, 2), clip(3, 0, 2, 0, 2),
             Candidate(4, "photo", 0, 3)]
    board = assemble(board_answer((1, 2, 3)), cands, 4)
    assert len(board["scenes"]) == 5 and board["scenes"][-1]["caption"] == ""
    with pytest.raises(ValueError, match="짧다"):
        assemble(board_answer((1, 2, 3)), cands[:4], 4)


def test_assemble_shrinks_to_60_seconds():
    cands = [Candidate(k, "photo", 0, 3) for k in range(1, 21)]
    answer = board_answer(range(1, 21))
    for c in cands:
        c.start, c.end = 0, 3.0
    board = assemble(answer, cands, 20)
    assert diary_llm.total_seconds(board) <= 60
    long = [clip(k, 0, 8, 0, 8) for k in range(1, 9)]
    board = assemble(board_answer(range(1, 9)), long, 8)
    assert diary_llm.total_seconds(board) <= 60
    assert all(1.5 <= s["end"] - s["start"] <= 8 for s in board["scenes"])


def test_check_storyboard_rejects_order_and_lengths():
    board = assemble(board_answer(), [Candidate(k, "photo", 0, 3) for k in (1, 2, 3)], 3)
    with pytest.raises(ValueError):
        check_storyboard({**board, "scenes": list(reversed(board["scenes"]))}, 3)
    with pytest.raises(ValueError):
        check_storyboard(board, 2)
    bad = json.loads(json.dumps(board))
    bad["scenes"][0]["end"] = 9.0
    with pytest.raises(ValueError):
        check_storyboard(bad, 3)


# --- LLM 구성표 ---

def frames(tmp_path, n):
    out = []
    for k in range(n):
        p = tmp_path / f"f{k}.jpg"
        Image.new("RGB", (32, 32), (k * 20, 0, 0)).save(p)
        out.append(p)
    return out


def cand_info(n):
    return [{"candidate": k, "item": k, "date": None, "part_of_day": None, "place": None, "seconds": 3.0,
             "speech": False} for k in range(1, n + 1)]


def test_compose_diary_sorts_and_dedupes_and_never_sends_sound(tmp_path):
    answer = board_answer((3, 1, 3, 2))
    run = FakeRun(answer=answer)
    out = compose_diary("vlog", "", frames(tmp_path, 4), cand_info(4), run=run)
    assert [s["candidate"] for s in out["scenes"]] == [1, 2, 3]
    sent = run.inputs[0]
    assert "audio" not in sent and "transcript" not in sent


@pytest.mark.parametrize("answer", [board_answer((1, 2, 9)), board_answer((1, 1, 1)),
                                    {**board_answer(), "hook_title": "바다 \U0001F30A"}])
def test_compose_diary_rejects_bad_answers_after_one_retry(tmp_path, answer):
    run = FakeRun(answer=answer)
    with pytest.raises(LlmOutputError):
        compose_diary("travel", "메모", frames(tmp_path, 4), cand_info(4), run=run)
    assert len(run.board_inputs) == 2


# --- 글 ---

def post(sections):
    return {"title": "바다 보고 왔어요", "caption": "파도 소리 들으며 걸었어요.", "hashtags": ["여행"],
            "body": "아침에 바다를 걸었어요.", "sections": [{"heading": "x", "text": "걸었어요."} for _ in range(sections)]}


def test_diary_post_travel_by_date_and_vlog_by_part_of_day():
    board = assemble(board_answer(), [Candidate(k, "photo", 0, 3) for k in (1, 2, 3)], 3)
    info = [{"date": "2026-12-03", "part_of_day": "아침", "place": "부산"},
            {"date": "2026-12-04", "part_of_day": "저녁", "place": None},
            {"date": "2026-12-04", "part_of_day": "아침", "place": None}]
    travel = write_diary_post("travel", "메모", board, info, run=FakeRun(post=post(2)))
    assert [s["heading"] for s in travel["sections"]] == ["12월 3일 · 부산", "12월 4일"]
    vlog = write_diary_post("vlog", "", board, info, run=FakeRun(post=post(2)))
    assert [s["heading"] for s in vlog["sections"]] == ["아침", "저녁"]
    assert part_headings([{"part_of_day": None}]) == []


def test_diary_post_failure_returns_none():
    board = assemble(board_answer(), [Candidate(k, "photo", 0, 3) for k in (1, 2, 3)], 3)
    assert write_diary_post("travel", "메모", board, [{"date": None, "part_of_day": None, "place": None}] * 3,
                            run=FakeRun(post={"title": "문의 010-1234-5678"})) is None


# --- 렌더: 곡 없음, 원래 소리 켜고 끄기 ---

def _scene(tmp_path, name, seconds):
    from render.diary import clean_scene_command

    raw = make_clip(tmp_path / f"{name}-src.mp4", seconds, size="360x640")
    out = tmp_path / f"{name}.mp4"
    subprocess.run(clean_scene_command(raw, seconds, True, out), check=True, capture_output=True)
    return out


def render_job(tmp_path, board, n, puts=None):
    store = tmp_path / "store"
    (store / "clean/scenes").mkdir(parents=True)
    for k in range(1, n + 1):
        (store / f"clean/scenes/{k}.mp4").write_bytes(_scene(tmp_path, f"s{k}", 6).read_bytes())
    job = Job("j", "p", "diary_render", 1, {"storyboard": board, "scenes": [f"clean/scenes/{k}.mp4"
                                                                           for k in range(1, n + 1)]})

    def urls(put, get):
        if puts is not None:
            puts.extend(put)
        return {"put": {x: (store / x).as_uri() for x in put}, "get": {x: (store / x).as_uri() for x in get}}
    return job, Context(job, urls), store


def sound_board():
    scenes = [{"item": k, "start": 0.0, "end": 5.0, "caption": "", "caption_at": "bottom",
               "sound": "original" if k == 1 else "music", "motion": None} for k in (1, 2, 3)]
    return {"hook_title": "소리 시험", "scenes": scenes, "end_card": {"title": "끝", "cta": "", "seconds": 2.5},
            "music": "calm"}


def test_render_without_music_fails_closed(tmp_path, monkeypatch):
    monkeypatch.setattr(render_handler, "track_for", lambda mood, key=None: None)
    puts = []
    job, ctx, _ = render_job(tmp_path, sound_board(), 3, puts)
    with pytest.raises(RuntimeError, match="배경음악"):
        handle_diary_render(job, ctx)
    assert puts == []


def _mean_volume(path: Path, start: float, end: float) -> float:
    err = subprocess.run(["ffmpeg", "-v", "info", "-ss", str(start), "-t", str(end - start), "-i", str(path),
                          "-af", "volumedetect", "-f", "null", "-"], check=True, capture_output=True, text=True).stderr
    line = next(x for x in err.splitlines() if "mean_volume" in x)
    return float(line.split("mean_volume:")[1].split("dB")[0])


def test_music_scenes_turn_original_sound_off(tmp_path, monkeypatch):
    silent = tmp_path / "silent.wav"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-t", "30",
                    str(silent)], check=True, capture_output=True)
    monkeypatch.setattr(render_handler, "track_for", lambda mood, key=None: (silent, 0.0))
    job, ctx, store = render_job(tmp_path, sound_board(), 3)
    out = handle_diary_render(job, ctx)
    assert out["outputs"][0]["duration"] == 17.5
    video = store / "shorts/diary-1.mp4"
    assert _mean_volume(video, 0.5, 4.5) > -40  # 원래 소리 장면: 클립의 소리가 들린다
    assert _mean_volume(video, 5.5, 9.5) < -70  # 음악 장면: 클립 소리를 끈다(음악은 무음 곡)
    data = json.loads(ffprobe_json(video))
    assert set(data["format"].get("tags", {})) <= {"major_brand", "minor_version", "compatible_brands", "encoder"}


# --- 흐림 연결선 e2e: 1층 트랙, 2층 프레임별 재검출, 대표 프레임, 주인공 ---

# 화면 비율 상자: 주인공 P(두 클립), 다른 사람 O(클립 1, 1층 표본에서만 보인다), 1층이 놓친 사람 M(렌더 프레임에서만 보인다)
BOXES = {"P": (0.08, 0.08, 0.34, 0.2), "O": (0.55, 0.4, 0.34, 0.2), "M": (0.08, 0.7, 0.34, 0.2)}
VEC = {"P": [1, 0, 0, 0], "O": [0, 1, 0, 0], "M": [0, 0, 1, 0]}


def det_at(label, w, h):
    x, y, bw, bh = BOXES[label]
    x, y, bw, bh = x * w, y * h, bw * w, bh * h
    pts = (x + .3 * bw, y + .35 * bh, x + .7 * bw, y + .35 * bh, x + .5 * bw, y + .55 * bh, x + .35 * bw,
           y + .75 * bh, x + .65 * bw, y + .75 * bh)
    return Det(x, y, bw, bh, 0.95, label, pts)


class PlacedFaces:
    """프레임 폭으로 어디서 불렸는지 가린다: 360(클립 1 표본·대표 프레임) P·O, 368(클립 2) P, 1080(렌더 앞 화면) P·M."""

    def faces(self):
        def detect(img):
            h, w = img.shape[:2]
            labels = {360: "PO", 368: "P", 1080: "PM"}.get(w, "")
            return [det_at(lab, w, h) for lab in labels]
        return detect, lambda img, det: np.asarray(VEC[det.extra], np.float32)

    def plates(self):
        return lambda img: []


def checker_clip(path: Path, seconds: float, size: str) -> Path:
    """6px 칸 체크무늬(멈춘 화면, 소리 있음). 흐리면 칸이 섞여 표준편차가 크게 준다."""
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"color=gray:s={size}:r=10:d={seconds}",
                    "-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}", "-vf",
                    "geq=lum='if(mod(floor(X/6)+floor(Y/6),2),230,20)':cb=128:cr=128", "-c:v", "libx264", "-crf", "12",
                    "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(path)],
                   check=True, capture_output=True)
    return path


def gray(path: Path, t: float, size: tuple[int, int], decode=None) -> np.ndarray:
    w, h = size
    if decode is not None:
        img = Image.open(io.BytesIO(decode)).convert("L")
        return np.asarray(img, np.float32)
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(t), "-i", str(path), "-frames:v", "1", "-vf",
                          f"scale={w}:{h}", "-f", "rawvideo", "-pix_fmt", "gray", "-"], check=True,
                         capture_output=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(h, w).astype(np.float32)


def region_std(img: np.ndarray, label: str) -> float:
    h, w = img.shape
    x, y, bw, bh = BOXES[label]
    x0, y0 = int((x + bw / 4) * w), int((y + bh / 4) * h)  # 상자 가운데 절반
    return float(img[y0:y0 + int(bh / 2 * h), x0:x0 + int(bw / 2 * w)].std())


def test_blur_layers_reach_clean_scenes_and_claude_frames(tmp_path):
    src = tmp_path / "src"
    src.mkdir()
    files = [checker_clip(src / "a.mp4", 8, "360x640"), checker_clip(src / "b.mp4", 4, "368x656"),
             gps_photo(src / "c.jpg", taken=None)]
    store, items = store_with(tmp_path, files)
    job, ctx = diary_job(store, items, show_place=False)
    run, faces = FakeRun(), PlacedFaces()
    out = handle_diary_compose(job, ctx, run=run, face_loader=faces.faces, plate_loader=faces.plates,
                               places_loader=places_loader)
    scene = out["storyboard"]["scenes"][0]
    assert scene["item"] == 1
    clean = gray(store / "clean/scenes/1.mp4", 1.0, (1080, 1920))
    ref = gray(files[0], scene["start"] + 1.0, (1080, 1920))
    ratio = {k: region_std(clean, k) / region_std(ref, k) for k in "POM"}
    assert ratio["O"] < 0.3, ratio  # (a) 1층 트랙이 흐린 다른 사람
    assert ratio["M"] < 0.3, ratio  # (b) 1층이 놓쳐 2층 프레임별 재검출이 흐린 사람
    assert ratio["P"] > 0.8, ratio  # (d) 주인공은 선명하다
    clean2 = gray(store / "clean/scenes/2.mp4", 1.0, (1080, 1920))
    assert region_std(clean2, "P") / region_std(ref, "P") > 0.8  # 다른 클립에서도 주인공은 선명하다
    # (c) Claude에 보낸 클립 1 대표 프레임: 다른 사람은 흐리고 주인공은 선명하다
    content = run.board_inputs[0]["message"]["content"]
    first = gray(None, 0, (0, 0), base64.b64decode(next(b for b in content if b["type"] == "image")["source"]["data"]))
    small_ref = gray(files[0], 4.0, first.shape[::-1])
    assert region_std(first, "O") / region_std(small_ref, "O") < 0.3
    assert region_std(first, "P") / region_std(small_ref, "P") > 0.8


# --- guard_runner: 처리기 안의 좌표 검사를 꺼도 두 LLM 호출이 막힌다 ---

@pytest.fixture
def no_handler_checks(monkeypatch):
    monkeypatch.setattr(handler, "assert_no_coords", lambda obj, coords: None)


def test_guard_runner_stops_compose_call_with_coordinates_in_memo(tmp_path, small_inputs, no_handler_checks):
    from media.privacy import PrivacyError

    store, items = store_with(tmp_path, small_inputs)
    job, ctx = diary_job(store, items, blur=False, prompt="숙소 35.1587, 129.1604")
    run = FakeRun()
    with pytest.raises(PrivacyError):
        handle_diary_compose(job, ctx, run=run, places_loader=places_loader)
    assert run.inputs == []


def test_guard_runner_stops_post_call_with_coordinates_from_answer(tmp_path, small_inputs, no_handler_checks):
    from media.privacy import PrivacyError

    store, items = store_with(tmp_path, small_inputs)
    job, ctx = diary_job(store, items, blur=False)
    answer = board_answer()
    answer["scenes"][0]["caption"] = "35.1587에서 본 바다"  # 구성표 답에 좌표가 섞였다: 글 호출 입력으로 간다
    run = FakeRun(answer=answer)
    with pytest.raises(PrivacyError):
        handle_diary_compose(job, ctx, run=run, places_loader=places_loader)
    assert len(run.board_inputs) == 1 and run.post_inputs == []


def test_render_picks_music_by_project_and_puts_cc_by_credit_on_end_card(tmp_path, monkeypatch):
    """곡은 프로젝트 id로 돌려 고르고, CC BY 곡이면 끝 카드에 출처 문구를 넘긴다."""
    from render.music import credit_for

    track = tmp_path / "enthusiast.mp3"  # 목록의 CC BY 곡 이름(내용은 무음)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-t", "30",
                    "-f", "wav", str(track)], check=True, capture_output=True)
    keys, credits = [], []
    monkeypatch.setattr(render_handler, "track_for", lambda mood, key=None: keys.append(key) or (track, 0.0))
    real = render_handler.diary_overlays
    monkeypatch.setattr(render_handler, "diary_overlays",
                        lambda sb, work, credit="": credits.append(credit) or real(sb, work, credit))
    job, ctx, _ = render_job(tmp_path, sound_board(), 3)
    handle_diary_render(job, ctx)
    assert keys == [job.project_id]
    assert credits == [credit_for(track)] and credits[0].startswith('음악 "Enthusiast" by Tours (CC BY 3.0')
