"""개인정보 거름: 비밀처럼 보이는 문자열은 빼고 보통 글은 그대로 둔다."""

import pytest

from devlog.privacy import inside, redact


@pytest.mark.parametrize("secret", [
    "me@example.com",
    "sk-ant-api03-abcdefghijklmnop",
    "ghp_" + "a1" * 15,
    "AKIA" + "ABCDEFGHIJKLMNOP",
    "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.sig",
    "token=abc123",
    "Bearer abcdefghijkl",
    "https://r2.example/x.mp4?X-Amz-Signature=deadbeef",
    "84db72387b14fa51294ba76a0bb3f72f39172527e5eb7964da8567596561ae72",
    "EAA" + "BwzLixnjYBOabcdefghijkl",  # Meta 토큰(숫자 없어도)
    "IGAA" + "QkhZaBcDeFgHiJkLmNoPqRs",  # 인스타그램 토큰(숫자 없어도)
    "xoxb-1234567890-abcdefghij",
    "xoxp-abcdefghij-klmnop",
])
def test_secret_is_removed(secret):
    text, found = redact(f"오늘 고친 것 {secret} 끝")
    assert secret not in text
    assert found
    assert text.startswith("오늘 고친 것") and text.endswith("끝")


@pytest.mark.parametrize("plain", [
    "fix(worker): 받아쓰기가 무음·음악에서 지어내는 문구뿐인 문장을 뺀다",
    "worker/tests/fixtures/iphone-hlg 조각으로 검증한다",
    "커밋 be4a301에서 HDR→SDR 변환",
    "계정은 @cutpick.ai",
])
def test_plain_text_is_kept(plain):
    assert redact(plain) == (plain, [])


def test_inside_follows_symlinks(tmp_path):
    allowed = tmp_path / "allowed"
    allowed.mkdir()
    secret = tmp_path / "secret.png"
    secret.write_bytes(b"x")
    (allowed / "link.png").symlink_to(secret)
    (allowed / "ok.png").write_bytes(b"x")
    assert inside(allowed / "ok.png", [allowed])
    assert not inside(allowed / "link.png", [allowed])


def test_blur_faces_blurs_detected_boxes_with_margin(tmp_path):
    import numpy as np
    from PIL import Image

    from devlog.privacy import blur_faces
    from faces.models import Det

    pic = tmp_path / "f.jpg"
    arr = np.zeros((200, 200, 3), np.uint8)
    arr[::2, :, :] = 255  # 줄무늬: 흐리면 회색으로 섞인다
    Image.fromarray(arr).save(pic, quality=100)
    found = blur_faces(pic, detect=lambda frame: [Det(80, 80, 40, 40, 0.9)])
    out = np.asarray(Image.open(pic).convert("L"), dtype=float)
    assert found == 1
    assert out[95:105, 95:105].std() < 30  # 얼굴 상자 안은 흐려졌다
    assert out[0:20, 0:20].std() > 100  # 먼 곳은 그대로


def test_blur_faces_without_faces_keeps_file(tmp_path):
    from PIL import Image

    from devlog.privacy import blur_faces

    pic = tmp_path / "f.jpg"
    Image.new("RGB", (50, 50), "white").save(pic)
    before = pic.read_bytes()
    assert blur_faces(pic, detect=lambda frame: []) == 0
    assert pic.read_bytes() == before
