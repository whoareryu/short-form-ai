"""리프레이밍(주인공 얼굴을 따라가는 9:16 크롭) 테스트. 계산은 손으로 쓴 faces.json, 적용은 밝기 띠 합성 영상으로 확인한다."""

import shutil
import subprocess

import numpy as np
import pytest

from faces.reframe import (DEAD_ZONE, MAX_SPEED, cx_at, crop_ratio, judge, reframe_keys)
from media.probe import probe
from render.compose import crop_xs
from runner.handlers.render import render_short

W, H = 1920, 1080
CW = crop_ratio(W, H)  # 606 / 1920(1080×9/16 = 607.5를 짝수로)


def track(person, centers, start=0.0, w=0.1):
    """0.2초 간격 상자. centers는 표본마다 얼굴 중심 x."""
    return {"track_id": f"t-{person}-{start}", "person_id": person,
            "boxes": [[round(start + k * 0.2, 4), cx - w / 2, 0.3, w, 0.3] for k, cx in enumerate(centers)]}


def doc(*tracks):
    return {"version": 1, "sample_fps": 5, "tracks": list(tracks)}


def one_cut(seconds):
    return [{"start": 0.0, "end": seconds}]


def test_jitter_inside_dead_zone_is_one_key():
    jitter = [0.6 + (0.01 if k % 2 else -0.01) for k in range(51)]
    keys = reframe_keys(doc(track("p1", jitter)), ["p1"], one_cut(10), W, H)
    assert len(keys) == 1 and keys[0]["t"] == 0 and keys[0]["cy"] == 0.5
    assert keys[0]["cx"] == pytest.approx(0.59, abs=0.001)


def test_follow_respects_max_speed_and_reaches_target():
    centers = [0.3] * 25 + [0.7] * 26  # 5초에 얼굴이 오른쪽으로 옮겨 간다(같은 트랙)
    keys = reframe_keys(doc(track("p1", centers)), ["p1"], one_cut(10), W, H)
    times = np.arange(0, 10.001, 0.05)
    xs = [cx_at(keys, t) for t in times]
    speed = max(abs(b - a) / 0.05 for a, b in zip(xs, xs[1:]))
    assert speed <= MAX_SPEED * CW + 1e-6
    assert xs[0] == pytest.approx(0.3, abs=1e-3)
    assert abs(xs[-1] - 0.7) <= DEAD_ZONE * CW + 1e-3  # 데드존 경계까지 따라왔다
    assert len({k["t"] for k in keys}) == len(keys)  # 한 컷 안의 이동은 순간 이동이 아니다
    assert len(keys) < 30  # 0.2초 표본 50개를 줄였다


def test_cut_boundary_jumps_with_two_keys_at_same_t():
    face = track("p1", [0.3] * 25 + [0.7] * 26)  # 0~5초 왼쪽, 5~10초 오른쪽
    cuts = [{"start": 1.0, "end": 3.0}, {"start": 7.0, "end": 9.0}]
    keys = reframe_keys(doc(face), ["p1"], cuts, W, H)
    at2 = [k["cx"] for k in keys if k["t"] == pytest.approx(2.0)]
    assert at2 == [pytest.approx(0.3, abs=1e-3), pytest.approx(0.7, abs=1e-3)]
    assert cx_at(keys, 2.0) == pytest.approx(0.7, abs=1e-3)  # 같은 t는 뒤 값
    assert cx_at(keys, 1.99) == pytest.approx(0.3, abs=1e-3)
    assert all(k["t"] <= 4.0 + 1e-6 for k in keys)
    assert [k["t"] for k in keys] == sorted(k["t"] for k in keys)


def test_scene_change_inside_cut_jumps_when_new_track_starts_soon():
    a = track("p1", [0.3] * 21)  # 0~4초
    b = track("p1", [0.7] * 25, start=4.2)  # 0.2초 뒤 다른 트랙(장면 전환)
    keys = reframe_keys(doc(a, b), ["p1"], one_cut(9), W, H)
    same_t = [k for i, k in enumerate(keys[1:]) if k["t"] == keys[i]["t"]]
    assert len(same_t) == 1 and same_t[0]["cx"] == pytest.approx(0.7, abs=1e-3)


def test_crop_stays_inside_source():
    keys = reframe_keys(doc(track("p1", [0.02] * 51)), ["p1"], one_cut(10), W, H)
    assert keys == [{"t": 0.0, "cx": round(CW / 2, 4), "cy": 0.5}]


def test_no_protagonist_or_portrait_source_is_empty():
    face = doc(track("p1", [0.5] * 51))
    assert reframe_keys(face, [], one_cut(10), W, H) == []
    assert reframe_keys(face, ["p1"], one_cut(10), 1080, 1920) == []
    assert reframe_keys(face, ["p9"], one_cut(10), W, H) == []  # 주인공 얼굴이 나오지 않는다


def test_protagonist_must_be_visible_60_percent():
    cut = one_cut(10)  # 표본 50개
    seen_55 = doc(track("p1", [0.5] * 28))  # 0~5.4초: 28개 = 56%
    seen_64 = doc(track("p1", [0.5] * 32))  # 0~6.2초: 32개 = 64%
    assert judge(seen_55, ["p1"], cut, W, H)[0] == pytest.approx(0.56)
    assert reframe_keys(seen_55, ["p1"], cut, W, H) == []
    assert reframe_keys(seen_64, ["p1"], cut, W, H) != []


def test_two_people_apart_more_than_20_percent_turns_off():
    me = track("p1", [0.25] * 51)
    far_25 = track("p2", [0.75] * 13)  # 크롭 폭(0.32)보다 멀리, 13/50 = 26%
    far_16 = track("p2", [0.75] * 8)  # 16%
    near = track(None, [0.4] * 51)  # 크롭 폭 안의 다른 얼굴은 세지 않는다
    assert judge(doc(me, far_25), ["p1"], one_cut(10), W, H)[1] == pytest.approx(0.26)
    assert reframe_keys(doc(me, far_25), ["p1"], one_cut(10), W, H) == []
    assert reframe_keys(doc(me, far_16, near), ["p1"], one_cut(10), W, H) != []


def test_near_protagonist_track_counts_as_protagonist():
    cut_face = track(None, [0.7] * 51)
    cut_face["near_person_id"] = "p1"
    keys = reframe_keys(doc(cut_face), ["p1"], one_cut(10), W, H)
    assert keys and keys[0]["cx"] == pytest.approx(0.7, abs=1e-3)


def test_split_track_ids_choose_which_p1_track_to_follow():
    left, right = track("p1", [0.3] * 51), track("p1", [0.7] * 51)
    left["track_id"], right["track_id"] = "t1", "t2"
    # 인물을 나눠 t2만 주인공: person_id가 p1인 t1은 다른 얼굴로 본다(멀리 함께 나와 리프레이밍을 끈다)
    assert judge(doc(left, right), [], one_cut(10), W, H, ["t2"]) == (pytest.approx(1.0), pytest.approx(1.0))
    assert reframe_keys(doc(left, right), [], one_cut(10), W, H, ["t2"]) == []
    assert judge(doc(left, right), ["p1"], one_cut(10), W, H) == (pytest.approx(1.0), 0.0)  # 나누기 전: 둘 다 주인공
    keys = reframe_keys(doc(right), [], one_cut(10), W, H, ["t2"])
    assert keys and keys[0]["cx"] == pytest.approx(0.7, abs=1e-3)
    assert reframe_keys(doc(right), [], one_cut(10), W, H) == []  # 예전 payload(트랙 id 없음)는 주인공 없음


# --- 적용: 실제 FFmpeg로 크롭이 x를 따라 움직이는지 ---

ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg 없음")
KEYS = [{"t": 0.0, "cx": 0.2, "cy": 0.5}, {"t": 1.0, "cx": 0.2, "cy": 0.5}, {"t": 2.0, "cx": 0.5, "cy": 0.5},
        {"t": 2.0, "cx": 0.8, "cy": 0.5}]  # 1초 머묾 → 2초까지 직선 이동 → 순간 이동


@pytest.fixture
def band_video(tmp_path):
    """640×360 3초, 밝기가 왼쪽 0에서 오른쪽 255로 고르게 커지는 띠(화면 가운데 밝기 = 크롭 위치)."""
    src = tmp_path / "band.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi",
                    "-i", "nullsrc=s=640x360:r=10:d=3,geq=lum='X*255/W':cb=128:cr=128",
                    "-c:v", "libx264", "-preset", "ultrafast", "-qp", "0", "-pix_fmt", "yuv420p", str(src)],
                   check=True, capture_output=True)
    return src


def gray(path, seconds, w, h):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(seconds), "-i", str(path), "-frames:v", "1",
                          "-f", "rawvideo", "-pix_fmt", "gray", "-"], check=True, capture_output=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(h, w).astype(float)


@ffmpeg
def test_render_moving_crop_follows_keys(band_video, tmp_path):
    info = probe(band_video)
    edl = {"version": 1, "cuts": [{"start": 0.0, "end": 3.0}], "reframe": KEYS}
    out = render_short(band_video, info, edl, tmp_path / "w")
    assert (probe(out).width, probe(out).height) == (1080, 1920)
    xs = crop_xs(edl, info)
    assert xs[0] == xs[10] == 26 and xs[20] == 410 and all(x % 2 == 0 for x in xs)  # 0.2×640−101 → 짝수
    column = gray(band_video, 0, 640, 360).mean(axis=0)  # 원본 열별 밝기
    values = {}
    for t in (0.5, 1.5, 2.5):
        x = xs[round(t * 10)] + 101  # 크롭(202폭) 가운데 열
        values[t] = gray(out, t, 1080, 1920)[900:1020, 530:550].mean()  # 출력 화면 가운데(20열 ≈ 원본 4열)
        assert values[t] == pytest.approx(column[x - 2:x + 2].mean(), abs=3)
    assert values[0.5] < values[1.5] - 30 and values[1.5] < values[2.5] - 60
