"""마지막 안내 화면 값 객체 테스트."""

import pytest

from apps.editing.domain.errors import InvalidValue
from apps.editing.domain.value_objects.end_card import EndCard


def test_blank_values_become_none():
    assert EndCard.of("  ", "") == EndCard(None, None)
    assert EndCard.of(None, None) == EndCard(None, None)


def test_values_are_trimmed():
    assert EndCard.of(" 채널 ", " https://a.com/x ") == EndCard("채널", "https://a.com/x")


@pytest.mark.parametrize("url", ["javascript:alert(1)", "data:text/html,x", "ftp://a.com", "https://",
                                 "//a.com", "http://[", "https://[::1", "https://a.com:abc/x", "https://a.com:99999/x", "https://a.com/a b", "https://" + "a" * 195 + ".com"])
def test_bad_urls_rejected(url):
    with pytest.raises(InvalidValue):
        EndCard.of(None, url)


@pytest.mark.parametrize("name", ["가" * 31, "채널😀", "a\nb"])
def test_bad_channel_names_rejected(name):
    with pytest.raises(InvalidValue):
        EndCard.of(name, None)
