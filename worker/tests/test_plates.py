"""번호판 찾기·트랙 테스트. 합성 이미지와 가짜 검출기로 돈다. 실제 모델 테스트는 모델 파일이 있을 때만 돈다."""

import builtins

import numpy as np
import pytest

from faces import models, plates
from faces.plates import (PlateTracks, decode_rtdetr, decode_yolox, gate, load_plate_detector, make_detector, nms,
                          squares, tiled)


def blobs(rgb: np.ndarray, color: tuple[int, int, int]) -> list[tuple[float, float, float, float, float]]:
    """한 가지 색으로 칠한 사각형 하나의 상자(화면 비율). 없으면 빈 목록."""
    ys, xs = np.nonzero(np.all(rgb == color, axis=2))
    if len(xs) == 0:
        return []
    h, w = rgb.shape[:2]
    return [(xs.min() / w, ys.min() / h, (xs.max() - xs.min() + 1) / w, (ys.max() - ys.min() + 1) / h, 0.9)]


GRAY, WHITE, YELLOW = (128, 128, 128), (255, 255, 255), (255, 255, 0)


def street(width=640, height=360, car=True, plate_x=200, subtitle=True):
    """회색 차(150×80) 아래쪽에 흰 번호판(40×10), 차 밖 아래에 흰 자막 상자."""
    rgb = np.zeros((height, width, 3), np.uint8)
    if car:
        rgb[150:230, plate_x - 50:plate_x + 100] = GRAY
    rgb[210:220, plate_x:plate_x + 40] = WHITE
    if subtitle:
        rgb[320:340, 400:600] = YELLOW  # 자막: 번호판 모델은 잡지만 차 밖이다
    return rgb


def fake_plates(rgb):
    return blobs(rgb, WHITE) + blobs(rgb, YELLOW)


def fake_vehicles(rgb):
    return blobs(rgb, GRAY)


def test_squares_split_long_side_into_overlapping_squares():
    assert squares(1280, 720) == [(0, 0, 720), (560, 0, 720)]
    assert squares(720, 1280) == [(0, 0, 720), (0, 560, 720)]  # 세로 원본은 위아래
    assert squares(640, 600) == [(0, 0, 0)]  # 정사각형에 가까우면 프레임 전체 한 장
    assert squares(2560, 720)[-1] == (1840, 0, 720) and len(squares(2560, 720)) == 4


def test_tiled_maps_boxes_back_and_merges_overlap_duplicates():
    rgb = np.zeros((720, 1280, 3), np.uint8)
    rgb[400:420, 600:680] = WHITE  # 두 조각이 겹치는 곳(560~720)
    rgb[100:120, 1100:1180] = WHITE  # 오른쪽 조각에만
    seen = []

    def find(tile):
        seen.append(tile.shape[:2])
        out, mask = [], tile[:, :, 0] == 255
        for y0, y1 in ((0, 360), (360, 720)):  # 위·아래에서 하나씩
            ys, xs = np.nonzero(mask[y0:y1])
            if len(xs):
                out.append((xs.min() / 720, (ys.min() + y0) / 720, (xs.max() - xs.min() + 1) / 720,
                            (ys.max() - ys.min() + 1) / 720, 0.5))
        return out

    boxes = tiled(find)(rgb)
    assert seen == [(720, 720), (720, 720)]
    assert sorted((round(b[0] * 1280), round(b[1] * 720), round(b[2] * 1280)) for b in boxes) == [
        (600, 400, 80), (1100, 100, 80)]


def test_nms_keeps_best_of_overlapping():
    kept = nms([(0.1, 0.1, 0.2, 0.1, 0.3), (0.11, 0.1, 0.2, 0.1, 0.5), (0.6, 0.6, 0.1, 0.1, 0.2)])
    assert [b[4] for b in kept] == [0.5, 0.2]


def test_gate_keeps_plates_centered_in_grown_vehicle_box():
    car = (0.2, 0.2, 0.4, 0.4, 0.9)  # x 0.2~0.6, y 0.2~0.6, 10% 키우면 y 0.64까지
    inside = (0.3, 0.5, 0.1, 0.04, 0.1)
    below_bumper = (0.3, 0.61, 0.1, 0.04, 0.1)  # 중심 y 0.63
    far = (0.3, 0.8, 0.1, 0.04, 0.1)
    assert gate([inside, below_bumper, far], [car]) == [inside, below_bumper]
    assert gate([inside], []) == []


def test_detector_keeps_plate_on_car_drops_subtitle():
    detect = make_detector(fake_vehicles, fake_plates)
    [box] = detect(street())
    assert (round(box[0] * 640), round(box[1] * 360), round(box[2] * 640), round(box[3] * 360)) == (200, 210, 40, 10)


def test_detector_skips_plate_model_without_vehicles():
    calls = []
    detect = make_detector(fake_vehicles, lambda rgb: calls.append(1) or fake_plates(rgb))
    assert detect(street(car=False)) == [] and calls == []


def test_tracks_follow_moving_plate_every_sample():
    seen = []
    detect = make_detector(fake_vehicles, fake_plates)
    tracker = PlateTracks(lambda rgb: seen.append(1) or detect(rgb))
    frames = [street(plate_x=200 + 4 * i) for i in range(10)]  # 초당 5장, 2초
    assert len(list(tracker.watch(iter(frames)))) == 10  # 얼굴 찾기에 프레임을 그대로 흘려보낸다
    assert len(seen) == 10
    [track] = tracker.doc()
    assert track["track_id"] == "plate-1"
    assert [b[0] for b in track["boxes"]] == pytest.approx([k / 5 for k in range(10)])
    assert track["boxes"][-1][1] == pytest.approx((200 + 36) / 640, abs=1e-3)


def test_tracks_every_other_sample_when_configured(monkeypatch):
    monkeypatch.setattr(plates, "EVERY", 2)
    seen = []
    tracker = PlateTracks(lambda rgb: seen.append(1) or [(0.3, 0.6, 0.04, 0.02, 0.1)])
    list(tracker.watch([np.zeros((4, 4, 3), np.uint8)] * 10))
    assert len(seen) == 5
    assert [b[0] for b in tracker.doc()[0]["boxes"]] == pytest.approx([0.0, 0.4, 0.8, 1.2, 1.6])


def test_tracks_link_plate_moving_more_than_its_width_but_not_far_ones():
    # 표본마다 번호판 폭(0.04)의 1.5배씩 움직이는 번호판은 한 트랙, 멀리 떨어진 다른 번호판은 다른 트랙
    xs = iter([0.30 + 0.06 * k for k in range(8)])
    tracker = PlateTracks(lambda rgb: [(next(xs), 0.6, 0.04, 0.02, 0.1), (0.8, 0.2, 0.04, 0.02, 0.1)])
    list(tracker.watch([np.zeros((4, 4, 3), np.uint8)] * 8))
    assert [len(t["boxes"]) for t in tracker.doc()] == [8, 8]


def test_tracks_bridge_two_missed_samples_not_three():
    present = {0, 3, 7}  # 0과 3 사이 두 장 놓침(이음), 3과 7 사이 세 장 놓침(끊음)
    tracker = PlateTracks(lambda rgb: [(0.3, 0.6, 0.06, 0.03, 0.1)] if rgb[0, 0, 0] else [])
    frames = [np.full((4, 4, 3), 255 if k in present else 0, np.uint8) for k in range(10)]
    list(tracker.watch(frames))
    assert [[b[0] for b in t["boxes"]] for t in tracker.doc()] == [[0.0, 0.6], [1.4]]


def test_decode_yolox_keeps_vehicle_classes_in_frame_ratio():
    out = np.zeros((8400, 85), np.float32)
    # 칸 0(stride 8, 격자 0,0): 오프셋 (1, 1) → 중심 (8, 8), 크기 exp(ln 4)·8 = 32. 입력 비율 0.5로 되돌린다
    out[0, :4] = [1, 1, np.log(4), np.log(4)]
    out[0, 4], out[0, 5 + 2] = 0.9, 0.9  # 차, 점수 0.81
    out[1, :4] = [0, 0, 0, 0]
    out[1, 4], out[1, 5 + 0] = 0.9, 0.9  # 사람은 버린다
    out[2, 4], out[2, 5 + 7] = 0.4, 0.4  # 트럭이지만 점수 0.16 < 0.25
    [box] = decode_yolox(out, ratio=0.5, w=1280, h=720)
    x, y, w, h, s = box
    assert (x * 1280, y * 720, w * 1280, h * 720) == pytest.approx(((8 - 16) / 0.5, (8 - 16) / 0.5, 64, 64))
    assert s == pytest.approx(0.81)


def test_decode_rtdetr_sigmoid_threshold_and_corner_boxes():
    logits = np.array([[np.log(0.1 / 0.9)], [np.log(0.04 / 0.96)]], np.float32)  # 0.04는 기준(0.05) 아래
    boxes = np.array([[0.5, 0.5, 0.2, 0.1], [0.1, 0.1, 0.1, 0.1]], np.float32)
    [b] = decode_rtdetr(logits, boxes)
    assert b == pytest.approx((0.4, 0.45, 0.2, 0.1, 0.1), abs=1e-5)


def test_load_plate_detector_none_without_model_files(tmp_path, monkeypatch, caplog):
    monkeypatch.setattr(models, "MODEL_DIR", tmp_path)
    assert load_plate_detector() is None
    (tmp_path / plates.VEHICLE_MODEL).write_bytes(b"x")
    caplog.clear()
    assert load_plate_detector() is None  # 둘 다 있어야 한다
    [record] = caplog.records  # 어떤 파일이 없는지 경고 한 줄
    assert record.levelname == "WARNING" and plates.PLATE_MODEL in record.getMessage()
    assert plates.VEHICLE_MODEL not in record.getMessage()


def test_load_plate_detector_none_without_onnxruntime(tmp_path, monkeypatch, caplog):
    for name in plates.MODELS:
        (tmp_path / name).write_bytes(b"x")
    monkeypatch.setattr(models, "MODEL_DIR", tmp_path)
    real = builtins.__import__

    def no_ort(name, *a, **k):
        if name == "onnxruntime":
            raise ImportError(name)
        return real(name, *a, **k)

    monkeypatch.setattr(builtins, "__import__", no_ort)
    assert load_plate_detector() is None
    assert any("onnxruntime" in r.getMessage() for r in caplog.records if r.levelname == "WARNING")


needs_models = pytest.mark.skipif(not all((models.MODEL_DIR / n).is_file() for n in plates.MODELS),
                                  reason="번호판 모델 없음(scripts/fetch_models.sh)")


@needs_models
def test_real_models_find_nothing_in_plain_frames():
    detect = load_plate_detector()
    assert detect is not None and detect.cache_id.startswith("plates:")
    assert detect(np.zeros((720, 1280, 3), np.uint8)) == []
    assert detect(street(1280, 720)) == []  # 색 상자는 차로 보지 않는다
