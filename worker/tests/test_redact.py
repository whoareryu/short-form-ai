"""fail 보고 전에 서명 주소의 쿼리를 지우는지."""

from runner.redact import redact_urls

SIGNED = ("https://acct.r2.cloudflarestorage.com/cutpick/projects/p1/source?X-Amz-Algorithm=AWS4-HMAC-SHA256"
          "&X-Amz-Credential=AKIAEXAMPLE%2F20261221%2Fauto%2Fs3%2Faws4_request&X-Amz-Date=20261221T000000Z"
          "&X-Amz-Expires=3600&X-Amz-SignedHeaders=host&X-Amz-Signature=deadbeefcafe")


def test_url_query_is_removed_and_path_kept():
    text = redact_urls(f"Client error '403 Forbidden' for url '{SIGNED}'")
    assert "X-Amz" not in text and "deadbeefcafe" not in text and "AKIAEXAMPLE" not in text
    assert "https://acct.r2.cloudflarestorage.com/cutpick/projects/p1/source?" in text


def test_stray_signed_params_are_removed():
    text = redact_urls("서명 X-Amz-Signature=deadbeef&X-Amz-Credential=AKIA1 token=abc")
    assert "deadbeef" not in text and "AKIA1" not in text and "abc" not in text


def test_plain_text_is_kept():
    assert redact_urls("RuntimeError: ffmpeg 실패(코드 1)") == "RuntimeError: ffmpeg 실패(코드 1)"
