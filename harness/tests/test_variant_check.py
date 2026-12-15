"""variant_check 테스트: 통과하는 변형과 위반 사례(다른 제품, 다른 얼굴, 모르는 얼굴). 가짜 임베딩으로 모델 없이 돈다."""

import json

import numpy as np
import pytest
from PIL import Image

from harness.checks import variant_check
from harness.checks.variant_check import CROP, check, color_distance, color_hist, eer, lab, square_crop

from faces.models import Det  # studio가 worker 경로를 넣은 뒤에

SIZE = 200
A, B = np.array([1.0, 0.0], np.float32), np.array([0.0, 1.0], np.float32)  # 기준 제품·캐릭터 / 다른 제품·사람
TAU = 0.5
COLOR_TAU = 0.3


def image_embed(shots):
    """기준 사진은 A, 샷은 주어진 순서의 벡터."""
    def embed(crops):
        assert len(crops) == len(shots) + 1 and all(c.size == (CROP, CROP) for c in crops)
        vecs = np.stack([A, *shots])
        return {"dino": vecs, "clip_i": vecs}
    return embed


def face(n):
    """화면 안 또렷한 얼굴(faces.tracks.is_clear 통과) n번째 자리."""
    x = 20 + n * 90
    return Det(x, 60, 60, 60, 0.95, None, (x + 15, 80, x + 45, 80, x + 30, 95, x + 20, 105, x + 40, 105))


def frame(*people):
    """얼굴마다 사람 번호(1=A, 2=B)를 화소에 적은 프레임."""
    rgb = np.zeros((SIZE, SIZE, 3), np.uint8)
    for n, p in enumerate(people):
        rgb[70, 30 + n * 90] = p
    return rgb


def detect(rgb):
    return [face(n) for n in range(2) if rgb[70, 30 + n * 90, 0]]


def embed(rgb, det):
    return {1: A, 2: B}[int(rgb[70, int(det.x) + 10, 0])]


@pytest.fixture
def variant(tmp_path):
    def make(shots=10, characters=True, spans=None, shot_color="white"):
        Image.new("RGB", (300, 400), "white").save(tmp_path / "product.png")
        for i in range(shots):
            Image.new("RGB", (300, 400), shot_color).save(tmp_path / f"shot-{i}.png")
        Image.fromarray(frame(1)).save(tmp_path / "face.png")
        doc = {"product": {"image": "product.png", "box": [0.2, 0.2, 0.5, 0.6]},
               "shots": [{"image": f"shot-{i}.png", "box": [0.1, 0.5, 0.3, 0.4]} for i in range(shots)],
               "video": "variant.mp4", "characters": ["face.png"] if characters else []}
        if spans:
            doc["character_spans"] = spans
        path = tmp_path / "variant.json"
        path.write_text(json.dumps(doc), encoding="utf-8")
        return path
    return make


def full_matte(crop):
    """가짜 배경 제거: 상자 전체가 제품."""
    return Image.new("L", crop.size, 255)


def run(path, shots, frames, thresholds=None):
    return check(path, {"product_tau": TAU, "color_tau": COLOR_TAU} | (thresholds or {}), image_embed=image_embed(shots),
                 faces=(detect, embed), frames=lambda video: [(n / 5, f) for n, f in enumerate(frames)], matte=full_matte)


def test_passing_variant(variant):
    r = run(variant(), [A] * 9 + [B], [frame(1)] * 9 + [frame()])
    assert r["passed"], r
    assert r["metrics"]["product_fidelity"]["value"] == 0.9
    assert r["metrics"]["face_consistency"]["value"] == 0.9  # 얼굴이 안 보인 캐릭터 구간 프레임도 분모에 든다
    assert r["metrics"]["unknown_faces"]["value"] == 0
    assert r["shots"][-1] == {"image": "shot-9.png", "dino": 0.0, "color": 0.0, "clip_i": 0.0, "passed": False}


def test_other_product_fails(variant):
    r = run(variant(), [B] * 10, [frame(1)] * 10)
    assert r["failed"] == ["product_fidelity"]
    assert r["metrics"]["product_fidelity"]["value"] == 0.0
    assert len(r["problems"]["product"]) == 10


def test_threshold_is_cosine_tau(variant):
    near = np.array([0.6, 0.8], np.float32)  # A와 코사인 0.6
    assert run(variant(), [near] * 10, [frame(1)])["passed"]
    assert run(variant(), [near] * 10, [frame(1)], {"product_tau": 0.61})["failed"] == ["product_fidelity"]


def test_same_shape_other_color_fails(variant):
    """DINOv2는 같다고 봐도(A) 제품 영역 색이 다르면(흰색 기준, 밤색 샷) 실패한다."""
    r = run(variant(shot_color=(110, 30, 40)), [A] * 10, [frame(1)])
    assert r["failed"] == ["product_fidelity"]
    assert all(s["dino"] == 1.0 and s["color"] == 1.0 and not s["passed"] for s in r["shots"])
    assert r["problems"]["product"][0] == "shot-0.png: DINOv2 1.0, 색 거리 1.0"


def test_color_ignores_pixels_outside_the_mask(variant, tmp_path):
    """제품 마스크 밖(배경)의 색은 거리에 들지 않는다."""
    path = variant(shot_color=(110, 30, 40))
    def matte(crop):  # 흰 화소만 제품
        return Image.fromarray(((np.asarray(crop).min(axis=2) > 200) * 255).astype(np.uint8))
    for i in range(10):
        im = Image.open(tmp_path / f"shot-{i}.png")
        im.paste("white", (0, 0, 150, 400))
        im.save(tmp_path / f"shot-{i}.png")
    r = check(path, {"product_tau": TAU, "color_tau": COLOR_TAU}, image_embed=image_embed([A] * 10), faces=(detect, embed),
              frames=lambda v: [(0.0, frame(1))], matte=matte)
    assert r["passed"] and r["shots"][0]["color"] == pytest.approx(0.0, abs=1e-3)


def test_no_product_shots_fails(variant):
    r = run(variant(shots=0), [], [frame(1)])
    assert "product_fidelity" in r["failed"] and r["problems"]["product"] == ["제품 샷 없음"]


def test_other_face_fails_consistency_and_unknown(variant):
    r = run(variant(), [A] * 10, [frame(1)] * 5 + [frame(2)] * 5)
    assert set(r["failed"]) == {"face_consistency", "unknown_faces"}
    assert r["metrics"]["face_consistency"]["value"] == 0.5
    assert r["metrics"]["unknown_faces"]["value"] == 5


def test_unknown_face_next_to_character_fails(variant):
    r = run(variant(), [A] * 10, [frame(1, 2)] + [frame(1)] * 9)
    assert r["failed"] == ["unknown_faces"]
    assert r["metrics"]["face_consistency"]["value"] == 1.0
    assert r["problems"]["faces"] == ["0.0초: 모르는 얼굴(최고 코사인 0.000)"]


def test_any_face_is_unknown_without_characters(variant):
    r = run(variant(characters=False), [A] * 10, [frame()] * 3 + [frame(1)])
    assert r["failed"] == ["unknown_faces"]
    assert r["metrics"]["face_consistency"] == {"value": None, "threshold": 0.9, "passed": True}
    assert run(variant(characters=False), [A] * 10, [frame()] * 4)["passed"]


def test_character_spans_limit_the_denominator(variant):
    r = run(variant(spans=[[0.0, 0.2]]), [A] * 10, [frame(1)] * 2 + [frame()] * 8)
    assert r["passed"] and r["character_frames"] == 2


def test_reference_without_face_fails(variant, tmp_path):
    path = variant()
    Image.new("RGB", (SIZE, SIZE)).save(tmp_path / "face.png")
    r = run(path, [A] * 10, [frame(1)] * 10)
    assert "face_consistency" in r["failed"] and "face.png: 또렷한 기준 얼굴 없음" in r["problems"]["faces"]


def test_square_crop_keeps_aspect_and_stays_inside():
    im = Image.new("RGB", (400, 200), "white")
    im.paste((255, 0, 0), (360, 0, 400, 200))  # 오른쪽 끝 빨간 띠
    crop = square_crop(im, [0.9, 0.0, 0.1, 1.0])  # 화면 끝 상자: 정사각형이 화면 안으로 밀려 들어온다
    assert crop.size == (CROP, CROP)
    px = np.asarray(crop)
    assert (px[:, -1] == [255, 0, 0]).all() and (px[:, 0] == [255, 255, 255]).all()


def test_eer_separable_sets_split_in_the_gap():
    t, rate = eer([0.8, 0.9, 0.95], [0.1, 0.2, 0.3])
    assert rate == 0.0 and 0.3 < t < 0.8


def test_eer_overlapping_sets():
    t, rate = eer([0.4, 0.6, 0.7, 0.9], [0.1, 0.2, 0.5, 0.65])
    assert rate == 0.25 and 0.5 < t <= 0.6  # 같은 제품 0.4 하나 놓치고 다른 제품 0.65 하나 받는다


def test_cli_exit_code(variant, monkeypatch, tmp_path):
    monkeypatch.setattr(variant_check, "check", lambda path, t: {"passed": False})
    assert variant_check.main([str(variant()), "--json", str(tmp_path / "r.json")]) == 1
    assert json.loads((tmp_path / "r.json").read_text()) == {"passed": False}


def test_lab_reference_colors():
    got = lab(np.array([[255, 255, 255], [0, 0, 0], [255, 0, 0]], np.float64))
    assert got[0] == pytest.approx([100, 0, 0], abs=0.5) and got[1] == pytest.approx([0, 0, 0], abs=0.5)
    assert got[2] == pytest.approx([53.2, 80.1, 67.2], abs=0.5)  # sRGB 빨강의 Lab(D65)


def test_color_distance_range():
    white, red = Image.new("RGB", (10, 10), "white"), Image.new("RGB", (10, 10), "red")
    full = Image.new("L", (10, 10), 255)
    assert color_distance(color_hist(white, full), color_hist(white, full)) == pytest.approx(0.0, abs=1e-6)
    assert color_distance(color_hist(white, full), color_hist(red, full)) == 1.0
    vivid = Image.new("RGB", (10, 10), (0, 255, 0))  # a* 약 -86: 범위 밖도 끝 칸에 든다
    assert color_hist(vivid, full).sum() == pytest.approx(1.0)
