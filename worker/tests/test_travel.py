"""여행일지 compose 테스트: EXIF·도시 이름·정렬·흐림·EXIF 지우기·좌표 기계 검사. 가짜 claude 실행기·가짜 검출기를 쓴다.

GPS EXIF를 심은 사진으로 좌표(소수점 2~6자리 문자열)가 LLM 입력, 결과 JSON, meta.json, 로그에 없는지 본다.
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
from llm import caption
from llm.caption import TRAVEL_SYSTEM as POST_SYSTEM
from llm.caption import travel_headings, write_travel_post
from llm.claude_cli import LlmOutputError, _add_cost
from llm.compose import TRAVEL_SYSTEM, compose_storyboard
from media import exif, geo
from media.privacy import PrivacyError, assert_no_coords, guard_runner
from media.sanitize import blur_photos
from runner.handlers.compose import handle_compose
from runner.jobs import Context, Job

HAEUNDAE = (35.158712, 129.160384)  # 부산 해운대 근처
CITIES = [(35.1796, 129.0756, "부산"), (37.5665, 126.9780, "서울")]


def _dms(value):
    value = abs(value)
    d = int(value)
    m = int((value - d) * 60)
    return (float(d), float(m), round((value - d - m / 60) * 3600, 4))


def gps_photo(path, coords=HAEUNDAE, taken="2026:12:03 14:05:00", size=(64, 48), color="red", fmt=None):
    img = Image.new("RGB", size, color)
    data = Image.Exif()
    data[0x0110] = "Phone"  # 기기 이름(PNG는 기본 IFD가 비면 EXIF를 쓰지 않는다)
    if coords:
        gps = data.get_ifd(exif.GPS_IFD)
        gps[1], gps[2] = ("N" if coords[0] >= 0 else "S"), _dms(coords[0])
        gps[3], gps[4] = ("E" if coords[1] >= 0 else "W"), _dms(coords[1])
    if taken:
        data.get_ifd(exif.EXIF_IFD)[exif.DATETIME_ORIGINAL] = taken
    img.save(path, fmt, exif=data)
    return path


def coord_strings(coords=HAEUNDAE):
    out = set()
    for v in coords:
        for d in range(2, 7):
            out.add(f"{v:.{d}f}")
    return out


def assert_clean_text(text: str, coords=HAEUNDAE):
    leaked = [s for s in coord_strings(coords) if s in text]
    assert leaked == [], leaked


def storyboard(photos=(1, 2, 3), seconds=4.0):
    return {"hook_title": "바다 보러 간 날",
            "scenes": [{"photo": p, "motion": "zoom_in", "caption": "파도 소리 들려요", "caption_at": "bottom",
                        "seconds": seconds} for p in photos],
            "end_card": {"title": "부산 2박 3일", "cta": "", "seconds": 3.0},
            "music": "calm"}


def travel_post(sections=1):
    return {"title": "부산에서 바다 보고 왔어요", "caption": "파도 소리 들으며 걸었어요.", "hashtags": ["#부산여행", "바다"],
            "body": "첫날은 바다 앞에서 오래 걸었어요. 둘째 날은 시장 구경을 했어요.",
            "sections": [{"heading": "아무거나", "text": "바다 앞을 걸었어요."} for _ in range(sections)]}


class FakeRun:
    """claude -p 대신 시스템 프롬프트로 구성표·글을 골라 답하고, 넣은 명령과 stdin을 남긴다."""

    def __init__(self, board=None, post=None):
        self.boards = [board or storyboard()]
        self.post = post or travel_post()
        self.inputs: list[str] = []
        self.commands: list[list[str]] = []
        self.board_inputs: list[dict] = []
        self.post_inputs: list[str] = []

    def __call__(self, command, **kwargs):
        self.commands.append(command)
        self.inputs.append(kwargs["input"])
        system = command[command.index("--system-prompt") + 1]
        if system == POST_SYSTEM:
            self.post_inputs.append(kwargs["input"])
            answer = self.post
        else:
            assert system == TRAVEL_SYSTEM
            self.board_inputs.append(json.loads(kwargs["input"]))
            answer = self.boards[min(len(self.board_inputs), len(self.boards)) - 1]
        stdout = json.dumps({"type": "result", "subtype": "success", "is_error": False,
                             "result": json.dumps(answer, ensure_ascii=False)})
        return subprocess.CompletedProcess(command, 0, stdout=stdout, stderr="")


def places_loader():
    return geo.Places(CITIES)


class FakeDetectors:
    def __init__(self):
        self.seen = 0

    def faces(self):
        def detect(img):
            self.seen += 1
            return []
        return detect, lambda img, det: np.ones(4, np.float32) / 2

    def plates(self):
        return lambda img: []


def store_with(tmp_path, photos):
    store = tmp_path / "store"
    (store / "inputs").mkdir(parents=True)
    names = []
    for n, src in enumerate(photos, 1):
        name = f"inputs/{n}{src.suffix}"
        (store / name).write_bytes(src.read_bytes())
        names.append(name)
    return store, names


def travel_job(store, names, prompt="친구 민수랑 부산 바다 보러 감", show_place=True, blur=True):
    job = Job("j1", "p1", "compose", 1, {"prompt": prompt, "photos": names, "mode": "travel",
                                         "travel": {"show_place": show_place, "blur": blur}},
              source_url=None)

    def urls(put, get):
        return {"put": {n: (store / n).as_uri() for n in put}, "get": {n: (store / n).as_uri() for n in get}}
    return job, Context(job, urls)


@pytest.fixture
def three(tmp_path):
    src = tmp_path / "src"
    src.mkdir()
    return [gps_photo(src / "a.jpg", taken="2026:12:04 09:00:00", color="red"),
            gps_photo(src / "b.png", taken=None, color="green", fmt="PNG"),
            gps_photo(src / "c.webp", taken="2026:12:03 18:30:00", color="blue", fmt="WEBP")]


def run_travel(tmp_path, photos, *, run=None, show_place=True, blur=True, prompt="친구 민수랑 부산 바다 보러 감",
               detectors=None):
    store, names = store_with(tmp_path, photos)
    job, ctx = travel_job(store, names, prompt=prompt, show_place=show_place, blur=blur)
    run = run or FakeRun(post=travel_post(sections=2))
    d = detectors or FakeDetectors()
    out = handle_compose(job, ctx, run=run, face_loader=d.faces, plate_loader=d.plates, places_loader=places_loader)
    return out, store, names, run


# --- EXIF·도시 이름 ---

def test_reads_taken_at_and_gps(tmp_path):
    taken, coords = exif.read_photo_meta(gps_photo(tmp_path / "a.jpg"))
    assert taken == "2026-12-03T14:05:00"
    assert coords == pytest.approx(HAEUNDAE, abs=1e-5)
    south = exif.read_photo_meta(gps_photo(tmp_path / "s.jpg", coords=(-33.8688, -151.2093)))[1]
    assert south == pytest.approx((-33.8688, -151.2093), abs=1e-5)


def test_missing_or_bad_exif_is_none(tmp_path):
    assert exif.read_photo_meta(gps_photo(tmp_path / "n.jpg", coords=None, taken=None)) == (None, None)
    assert exif.read_photo_meta(gps_photo(tmp_path / "b.jpg", coords=None, taken="0000:00:00 00:00:00")) == (None, None)
    plain = tmp_path / "p.jpg"
    Image.new("RGB", (8, 8)).save(plain)
    assert exif.read_photo_meta(plain) == (None, None)


def test_nearest_city_name_within_limit():
    places = geo.Places(CITIES)
    assert places.nearest(*HAEUNDAE) == "부산"
    assert places.nearest(37.55, 126.99) == "서울"
    assert places.nearest(33.0, 131.0) is None  # 바다 한가운데: 50km 안에 도시가 없다


def test_build_table_prefers_short_korean_name(tmp_path):
    cities = ["1838524\tBusan\tBusan\tPusan\t35.10168\t129.03004\tP\tPPLA\tKR\n",
              "2988507\tParis\tParis\t\t48.85341\t2.3488\tP\tPPLC\tFR\n"]
    alt = ["1\t1838524\tko\t부산광역시\t1\t\t\t\t\t\n", "2\t1838524\tko\t부산\t\t1\t\t\t\t\n",
           "3\t1838524\tko\t동래\t\t\t\t1\t\t\n", "4\t1838524\ten\tPusan\t\t\t\t\t\t\n",
           "5\t9999\tko\t없는곳\t\t\t\t\t\t\n"]
    rows = geo.build_table(cities, alt)
    assert rows == ["35.1017\t129.0300\t부산", "48.8534\t2.3488\tParis"]
    table = tmp_path / "cities.tsv"
    table.write_text("\n".join(rows) + "\n", encoding="utf-8")
    assert geo.load_places(table).nearest(35.1, 129.0) == "부산"
    assert geo.load_places(tmp_path / "없음.tsv") is None


# --- 좌표 기계 검사 ---

@pytest.mark.parametrize("digits", range(2, 7))
def test_assert_no_coords_catches_each_precision(digits):
    lat, lon = HAEUNDAE
    with pytest.raises(PrivacyError):
        assert_no_coords({"text": f"위치 {lat:.{digits}f}"}, [HAEUNDAE])
    with pytest.raises(PrivacyError):
        assert_no_coords([f"{lon:.{digits}f}"], [HAEUNDAE])
    with pytest.raises(PrivacyError):  # 반올림이 아니라 잘라 쓴 값
        assert_no_coords(f"{int(lat * 10 ** digits) / 10 ** digits:.{digits}f}", [HAEUNDAE])


def test_assert_no_coords_passes_clean_values_and_message_has_no_coords():
    assert_no_coords({"seconds": 4.0, "text": "135.16과 1235.158은 다른 수"}, [HAEUNDAE])
    assert_no_coords({"text": "35.16"}, [])
    with pytest.raises(PrivacyError) as e:
        assert_no_coords("35.1587", [HAEUNDAE])
    assert_clean_text(str(e.value))


def test_guard_runner_blocks_before_calling():
    called = []
    guarded = guard_runner(lambda command, **kw: called.append(1), [HAEUNDAE])
    with pytest.raises(PrivacyError):
        guarded(["claude", "--system-prompt", "x"], input="좌표 129.1604")
    assert called == []


# --- 흐림 ---

def checker(size=400):
    yy, xx = np.mgrid[0:size, 0:size]
    return np.where(((yy // 4) + (xx // 4)) % 2 == 0, 255, 0).astype(np.uint8)[..., None].repeat(3, 2)


def face(x, y, label, side=80):
    pts = (x + 20, y + 25, x + 60, y + 25, x + 40, y + 45, x + 25, y + 60, x + 55, y + 60)
    return Det(float(x), float(y), float(side), float(side), 0.95, label, tuple(map(float, pts)))


VECS = {"A": np.array([1, 0, 0, 0], np.float32), "B": np.array([0, 1, 0, 0], np.float32),
        "C": np.array([0, 0, 1, 0], np.float32)}


def run_blur(layout, plates=None):
    images = [checker() for _ in layout]
    by_id = {id(img): dets for img, dets in zip(images, layout)}
    plate_by_id = {id(img): (plates or {}).get(k, []) for k, img in enumerate(images)}
    before = [img.copy() for img in images]
    counts = blur_photos(images, lambda img: by_id[id(img)], lambda img, det: VECS[det.extra],
                         lambda img: plate_by_id[id(img)])
    changed = lambda k, x, y: not np.array_equal(images[k][y:y + 80, x:x + 80], before[k][y:y + 80, x:x + 80])  # noqa: E731
    return counts, changed


def test_protagonist_in_two_photos_stays_sharp_others_blur():
    layout = [[face(40, 40, "A"), face(250, 250, "B")], [face(40, 40, "A")], [face(150, 150, "C")]]
    counts, changed = run_blur(layout, plates={2: [(0.0, 0.0, 0.1, 0.05, 0.9)]})
    assert not changed(0, 40, 40) and not changed(1, 40, 40)
    assert changed(0, 250, 250) and changed(2, 150, 150)
    assert changed(2, 0, 0)  # 번호판
    assert counts == {"faces": 4, "protagonist_faces": 2, "blurred_faces": 2, "plates": 1}


def test_without_repeated_face_every_face_blurs():
    counts, changed = run_blur([[face(40, 40, "A")], [face(40, 40, "B")], [face(40, 40, "C")]])
    assert all(changed(k, 40, 40) for k in range(3))
    assert counts["protagonist_faces"] == 0


def test_unclear_face_of_protagonist_still_blurs():
    small = Det(300.0, 300.0, 20.0, 20.0, 0.95, "A", (305.0, 305, 315, 305, 310, 310, 306, 315, 314, 315))
    counts, changed = run_blur([[face(40, 40, "A"), small], [face(40, 40, "A")], []])
    assert not changed(0, 40, 40)
    assert counts["blurred_faces"] == 1


# --- 처리기 ---

def test_travel_compose_end_to_end_without_coordinates(tmp_path, three, caplog):
    with caplog.at_level(logging.DEBUG):
        out, store, names, run = run_travel(tmp_path, three)
    meta = json.loads((store / "travel/meta.json").read_text(encoding="utf-8"))
    assert meta == {"version": 1, "photos": [
        {"index": 1, "taken_at": "2026-12-04T09:00:00", "place": "부산"},
        {"index": 2, "taken_at": None, "place": "부산"},
        {"index": 3, "taken_at": "2026-12-03T18:30:00", "place": "부산"}]}
    # 정렬: 12/3 저녁(c, 파랑) → 12/4 아침(a, 빨강) → 시각 없음(b, 초록)
    colors = [Image.open(store / f"clean/{n}.jpg").getpixel((5, 5)) for n in (1, 2, 3)]
    assert [max(range(3), key=lambda i: c[i]) for c in colors] == [2, 0, 1]
    for n in (1, 2, 3):
        data = (store / f"clean/{n}.jpg").read_bytes()
        assert b"Exif" not in data and not Image.open(io.BytesIO(data)).getexif()
    for name in names:  # 덮어쓴 원본: 같은 형식, EXIF(GPS·시각) 없음
        with Image.open(store / name) as img:
            assert img.format == {".jpg": "JPEG", ".png": "PNG", ".webp": "WEBP"}[Path(name).suffix]
            assert not img.getexif() and not dict(img.getexif().get_ifd(exif.GPS_IFD))
        assert exif.read_photo_meta(store / name) == (None, None)
    assert set(out) == {"storyboard", "post"}
    # 좌표: LLM 입력(명령·stdin), 결과, meta.json, 로그 어디에도 없다
    for text in [*run.inputs, *(" ".join(c) for c in run.commands), json.dumps(out, ensure_ascii=False),
                 (store / "travel/meta.json").read_text(encoding="utf-8"), caplog.text]:
        assert_clean_text(text)
    # Claude에 보낸 이미지에 EXIF가 없다
    content = run.board_inputs[0]["message"]["content"]
    images = [base64.b64decode(b["source"]["data"]) for b in content if b["type"] == "image"]
    assert len(images) == 3
    assert all(b"Exif" not in d and not Image.open(io.BytesIO(d)).getexif() for d in images)
    # 사진 정보는 날짜·도시만(시각·좌표 없음)
    block = json.loads(content[-1]["text"].split("<prompt_json>\n")[1].split("\n</prompt_json>")[0])
    assert block["photos"] == [{"photo": 1, "date": "2026-12-03", "place": "부산"},
                               {"photo": 2, "date": "2026-12-04", "place": "부산"},
                               {"photo": 3, "date": None, "place": "부산"}]


def test_travel_post_sections_follow_dates_and_places(tmp_path, three):
    run = FakeRun(post=travel_post(sections=2))
    out, *_ = run_travel(tmp_path, three, run=run)
    assert out["post"]["sections"] == [{"heading": "12월 3일 · 부산", "text": "바다 앞을 걸었어요."},
                                       {"heading": "12월 4일 · 부산", "text": "바다 앞을 걸었어요."}]
    assert out["post"]["body"].startswith("첫날은")
    assert out["post"]["hashtags"] == ["부산여행", "바다"]
    post_block = run.post_inputs[0]
    assert "data:image" not in post_block and '"type": "image"' not in post_block  # 글에는 이미지를 넣지 않는다


def test_show_place_false_drops_place_everywhere(tmp_path, three):
    run = FakeRun(post=travel_post(sections=2))
    out, store, _, run = run_travel(tmp_path, three, run=run, show_place=False)
    meta = json.loads((store / "travel/meta.json").read_text(encoding="utf-8"))
    assert all(p["place"] is None for p in meta["photos"])
    assert [s["heading"] for s in out["post"]["sections"]] == ["12월 3일", "12월 4일"]
    block = run.board_inputs[0]["message"]["content"][-1]["text"]
    assert [p["place"] for p in json.loads(block.split("<prompt_json>\n")[1].split("\n</prompt_json>")[0])["photos"]] \
        == [None, None, None]


def test_travel_blur_without_models_fails_closed(tmp_path, three):
    store, names = store_with(tmp_path, three)
    job, ctx = travel_job(store, names)
    with pytest.raises(RuntimeError, match="모델이 없어"):
        handle_compose(job, ctx, run=FakeRun(), face_loader=lambda: None, plate_loader=lambda: (lambda img: []),
                       places_loader=places_loader)
    d = FakeDetectors()
    with pytest.raises(RuntimeError, match="모델이 없어"):
        handle_compose(job, ctx, run=FakeRun(), face_loader=d.faces, plate_loader=lambda: None,
                       places_loader=places_loader)
    assert not (store / "clean").exists()


def test_travel_blur_off_does_not_need_models(tmp_path, three):
    store, names = store_with(tmp_path, three)
    job, ctx = travel_job(store, names, blur=False)
    out = handle_compose(job, ctx, run=FakeRun(), face_loader=lambda: None, plate_loader=lambda: None,
                         places_loader=places_loader)
    assert "storyboard" in out


def test_travel_blur_runs_detectors_on_every_clean_photo(tmp_path, three):
    d = FakeDetectors()
    run_travel(tmp_path, three, detectors=d)
    assert d.seen == 3


def test_rerun_reads_meta_json_instead_of_exif(tmp_path, three):
    store, names = store_with(tmp_path, three)
    (store / "travel").mkdir()
    (store / "travel/meta.json").write_text(json.dumps({"version": 1, "photos": [
        {"index": 1, "taken_at": "2026-12-01T10:00:00", "place": "서울"},
        {"index": 2, "taken_at": "2026-12-02T10:00:00", "place": "서울"},
        {"index": 3, "taken_at": None, "place": None}]}), encoding="utf-8")
    job, ctx = travel_job(store, names)
    run = FakeRun()
    d = FakeDetectors()
    handle_compose(job, ctx, run=run, face_loader=d.faces, plate_loader=d.plates, places_loader=places_loader)
    block = run.board_inputs[0]["message"]["content"][-1]["text"]
    photos = json.loads(block.split("<prompt_json>\n")[1].split("\n</prompt_json>")[0])["photos"]
    assert photos == [{"photo": 1, "date": "2026-12-01", "place": "서울"}, {"photo": 2, "date": "2026-12-02", "place": "서울"},
                      {"photo": 3, "date": None, "place": None}]


def test_coordinates_in_memo_stop_before_llm(tmp_path, three):
    run = FakeRun()
    with pytest.raises(PrivacyError):
        run_travel(tmp_path, three, run=run, prompt="숙소 35.1587, 129.1604")
    assert run.inputs == []


def test_coordinates_in_llm_answer_fail_without_retry(tmp_path, three):
    board = storyboard()
    board["hook_title"] = "35.1587에서"
    with pytest.raises(PrivacyError):
        run_travel(tmp_path, three, run=FakeRun(board=board))


def test_travel_post_failure_keeps_video(tmp_path, three):
    out, *_ = run_travel(tmp_path, three, run=FakeRun(post={"title": "문의 010-1234-5678"}))
    assert set(out) == {"storyboard"}


def test_travel_rejects_wrong_photo_count_or_mode(tmp_path, three):
    store, names = store_with(tmp_path, three[:2])
    job, ctx = travel_job(store, names)
    with pytest.raises(ValueError, match="3~20장"):
        handle_compose(job, ctx, run=FakeRun(), places_loader=places_loader)
    job.payload["mode"] = "video"
    with pytest.raises(ValueError, match="mode"):
        handle_compose(job, ctx, run=FakeRun())


# --- 여행 구성표·글 ---

def travel_photos(tmp_path, n):
    out = []
    for k in range(n):
        p = tmp_path / f"t{k}.jpg"
        Image.new("RGB", (32, 32), (k * 10 % 255, 0, 0)).save(p)
        out.append(p)
    return out


def info(n):
    return [{"photo": k, "date": None, "place": None} for k in range(1, n + 1)]


def test_travel_storyboard_allows_20_scenes_up_to_60_seconds(tmp_path):
    board = storyboard(photos=range(1, 21), seconds=2.75)
    board["end_card"]["seconds"] = 3.5  # 1.5 + 55 + 3.5 = 60
    run = FakeRun(board=board)
    assert compose_storyboard("메모", travel_photos(tmp_path, 20), run=run, travel=info(20)) == board


def reversed_board():  # 시간순이 아니다
    board = storyboard()
    board["scenes"].reverse()
    return board


def too_long_board():  # 1.5 + 8×8 + 3 = 68.5초
    return storyboard(photos=(1, 1, 1, 2, 2, 2, 3, 3), seconds=8.0)


@pytest.mark.parametrize("make", [reversed_board, too_long_board])
def test_travel_storyboard_rules(tmp_path, make):
    board = make()
    run = FakeRun(board=board)
    with pytest.raises(LlmOutputError):
        compose_storyboard("메모", travel_photos(tmp_path, 3), run=run, travel=info(3))
    assert len(run.board_inputs) == 2  # 한 번 다시 물었다


def test_travel_storyboard_needs_3_to_20_photos(tmp_path):
    with pytest.raises(ValueError):
        compose_storyboard("메모", travel_photos(tmp_path, 2), run=FakeRun(), travel=info(2))


def test_travel_headings():
    photos = [{"date": "2026-12-03", "place": "부산"}, {"date": "2026-12-03", "place": "경주"},
              {"date": "2026-12-04", "place": None}, {"date": None, "place": "서울"}]
    assert travel_headings(photos) == [{"heading": "12월 3일 · 부산, 경주", "photos": 2},
                                       {"heading": "12월 4일", "photos": 1}]
    many = [{"date": f"2026-12-{d:02d}", "place": None} for d in range(1, 13)]
    heads = [h["heading"] for h in travel_headings(many)]
    assert len(heads) <= caption.MAX_SECTIONS and heads[0] == "12월 1일~2일"
    assert travel_headings([{"date": None, "place": None}]) == []


def test_travel_post_without_dates_has_no_sections():
    run = FakeRun(post=travel_post(sections=2))
    post = write_travel_post("메모", storyboard(), info(3), run=run)
    assert post["sections"] is None and post["body"]


def test_travel_post_wrong_section_count_is_rejected():
    run = FakeRun(post=travel_post(sections=1))
    photos = [{"photo": 1, "date": "2026-12-03", "place": None}, {"photo": 2, "date": "2026-12-04", "place": None}]
    assert write_travel_post("메모", storyboard(), photos, run=run) is None
    assert len(run.post_inputs) == 2


def test_travel_post_skips_when_budget_would_be_exceeded(monkeypatch):
    monkeypatch.setenv("CUTPICK_LLM_MAX_BUDGET_USD", "0.25")
    _add_cost({"total_cost_usd": 0.3})  # 0.3 + 0.25 > 0.5
    run = FakeRun()
    assert write_travel_post("메모", storyboard(), info(3), run=run) is None
    assert run.post_inputs == []


def test_twenty_photos_keep_each_artifact_url_request_within_backend_limit(tmp_path):
    """백엔드 artifact-urls는 요청 하나에 50개까지다(MAX_ARTIFACT_URLS). 20장이면 받기 20 + meta 1 + clean 20 + 덮어쓰기
    20 = 61개라 한 번에 묻지 않고 나눠야 한다."""
    src = tmp_path / "src"
    src.mkdir()
    photos = [gps_photo(src / f"{k}.jpg", taken=f"2026:12:{k % 3 + 1:02d} 1{k % 10}:00:00") for k in range(20)]
    store, names = store_with(tmp_path, photos)
    job, ctx = travel_job(store, names)
    sizes, asked = [], set()

    def urls(put, get):
        sizes.append(len(put) + len(get))
        asked.update(put)
        return ctx.artifact_urls(put, get)
    board = storyboard(photos=range(1, 21), seconds=2.5)
    d = FakeDetectors()
    out = handle_compose(job, Context(job, urls), run=FakeRun(board=board, post=travel_post(sections=3)),
                         face_loader=d.faces, plate_loader=d.plates, places_loader=places_loader)
    assert len(out["storyboard"]["scenes"]) == 20
    assert max(sizes) <= 50
    assert asked == {"travel/meta.json", *(f"clean/{n}.jpg" for n in range(1, 21)), *names}


# --- QA 보강: 올리는 순서, Claude에 가는 사진, 좌표 검사 층별, 다시 돌림, 오탐, 도시 표 없음 ---

def test_upload_order_is_meta_then_clean_then_originals(tmp_path, three):
    store, names = store_with(tmp_path, three)
    job, ctx = travel_job(store, names)
    puts = []

    def urls(put, get):
        puts.extend(put)
        return ctx.artifact_urls(put, get)
    d = FakeDetectors()
    handle_compose(job, Context(job, urls), run=FakeRun(post=travel_post(2)), face_loader=d.faces,
                   plate_loader=d.plates, places_loader=places_loader)
    assert puts == ["travel/meta.json", "clean/1.jpg", "clean/2.jpg", "clean/3.jpg", *names]


def checker_photo(path, color, taken):
    """8px 칸 체크무늬(color와 검정). 흐리면 칸이 섞여 분산이 크게 준다."""
    yy, xx = np.mgrid[0:240, 0:240]
    mask = (((yy // 8) + (xx // 8)) % 2 == 0)[..., None]
    pixels = np.where(mask, np.array(color, np.uint8), np.zeros(3, np.uint8)).astype(np.uint8)
    data = Image.Exif()
    data[0x0110] = "Phone"
    data.get_ifd(exif.EXIF_IFD)[exif.DATETIME_ORIGINAL] = taken
    Image.fromarray(pixels).save(path, "JPEG", quality=95, exif=data)
    return path


class CenterFace:
    """사진마다 가운데에 얼굴 하나(서로 다른 사람)를 알린다. 주인공이 없어 모두 흐린다."""

    def faces(self):
        vecs = iter(np.eye(8, dtype=np.float32))
        return (lambda img: [face(80, 80, "x")]), (lambda img, det: next(vecs))

    def plates(self):
        return lambda img: []


def test_claude_gets_blurred_clean_photos_in_time_order(tmp_path):
    src = tmp_path / "src"
    src.mkdir()
    # 올린 순서: 초록(12/5), 빨강(12/3), 파랑(12/4) → 시간순은 빨강, 파랑, 초록
    photos = [checker_photo(src / "g.jpg", (0, 255, 0), "2026:12:05 10:00:00"),
              checker_photo(src / "r.jpg", (255, 0, 0), "2026:12:03 10:00:00"),
              checker_photo(src / "b.jpg", (0, 0, 255), "2026:12:04 10:00:00")]
    run = FakeRun(post=travel_post(3))
    run_travel(tmp_path, photos, run=run, detectors=CenterFace())
    content = run.board_inputs[0]["message"]["content"]
    sent = [np.asarray(Image.open(io.BytesIO(base64.b64decode(b["source"]["data"]))).convert("RGB"), np.float32)
            for b in content if b["type"] == "image"]
    assert [int(np.argmax(img.reshape(-1, 3).mean(0))) for img in sent] == [0, 2, 1]
    for img in sent:  # 얼굴 자리(가운데)는 흐려 칸이 섞이고, 구석은 그대로 체크무늬다(색 채널 하나로 잰다)
        c = int(np.argmax(img.reshape(-1, 3).mean(0)))
        center, corner = img[110:130, 110:130, c].std(), img[0:40, 0:40, c].std()
        assert corner > 80 and center < corner / 3


@pytest.fixture
def no_guard(monkeypatch):
    import runner.handlers.compose as handler
    monkeypatch.setattr(handler, "guard_runner", lambda run, coords: run)


@pytest.fixture
def no_handler_checks(monkeypatch):
    import runner.handlers.compose as handler
    monkeypatch.setattr(handler, "assert_no_coords", lambda obj, coords: None)


def test_precheck_alone_stops_coordinates_in_memo(tmp_path, three, no_guard):
    run = FakeRun()
    with pytest.raises(PrivacyError):
        run_travel(tmp_path, three, run=run, prompt="숙소 35.1587, 129.1604")
    assert run.inputs == []


def test_guard_runner_alone_stops_coordinates_in_memo(tmp_path, three, no_handler_checks):
    run = FakeRun()
    with pytest.raises(PrivacyError):
        run_travel(tmp_path, three, run=run, prompt="숙소 35.1587, 129.1604")
    assert run.inputs == []


def test_result_check_alone_stops_coordinates_in_answer(tmp_path, three, no_guard):
    board = storyboard()
    board["hook_title"] = "35.1587에서"
    run = FakeRun(board=board, post=travel_post(2))
    with pytest.raises(PrivacyError):
        run_travel(tmp_path, three, run=run)
    assert len(run.post_inputs) == 1  # 입력 검사 없이 글까지 갔고, 결과 검사가 막았다


def test_rerun_with_show_place_false_clears_places_from_meta(tmp_path, three):
    store, names = store_with(tmp_path, three)
    (store / "travel").mkdir()
    (store / "travel/meta.json").write_text(json.dumps({"version": 1, "photos": [
        {"index": n, "taken_at": f"2026-12-0{n}T10:00:00", "place": "서울"} for n in (1, 2, 3)]}), encoding="utf-8")
    job, ctx = travel_job(store, names, show_place=False)
    run = FakeRun(post=travel_post(3))
    d = FakeDetectors()
    handle_compose(job, ctx, run=run, face_loader=d.faces, plate_loader=d.plates, places_loader=places_loader)
    meta = json.loads((store / "travel/meta.json").read_text(encoding="utf-8"))
    assert [p["place"] for p in meta["photos"]] == [None, None, None]
    assert "서울" not in "".join(run.inputs)


@pytest.mark.parametrize("text", ['{"seconds": 2.75, "end": 3.5}', "35.1599", "135.16", "35.165", "1129.16"])
def test_coordinate_pattern_has_no_false_positive(text):
    assert_no_coords(text, [HAEUNDAE])
    assert_no_coords(text, [(2.75, 3.5)])  # 적도 근처 좌표여도 짧은 수(구성표 seconds)는 잡지 않는다


@pytest.mark.parametrize("text", ["35.16", "35.16초", "129.160", "35.15871234", "2.751"])
def test_coordinate_pattern_still_catches(text):
    with pytest.raises(PrivacyError):
        assert_no_coords(text, [HAEUNDAE, (2.7512, 3.5)])


def test_missing_city_table_with_show_place_retries_before_any_upload(tmp_path, three):
    from runner.jobs import Retryable

    store, names = store_with(tmp_path, three)
    job, ctx = travel_job(store, names)
    before = {n: (store / n).read_bytes() for n in names}
    d = FakeDetectors()
    with pytest.raises(Retryable, match="도시 표"):
        handle_compose(job, ctx, run=FakeRun(), face_loader=d.faces, plate_loader=d.plates,
                       places_loader=lambda: None)
    assert not (store / "travel").exists() and not (store / "clean").exists()
    assert {n: (store / n).read_bytes() for n in names} == before  # 원본 GPS를 지우지 않았다
    job.payload["travel"]["show_place"] = False  # 장소를 끄면 표 없이 된다
    out = handle_compose(job, ctx, run=FakeRun(post=travel_post(2)), face_loader=d.faces, plate_loader=d.plates,
                         places_loader=lambda: None)
    assert "storyboard" in out
