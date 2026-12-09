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
    "계정은 @cutpick.devlog",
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
