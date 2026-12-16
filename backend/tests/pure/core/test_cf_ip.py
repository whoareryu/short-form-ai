"""cf_ip(docs/design/admin-dashboard.md 6.5): 실제 IP는 CF-Connecting-IP가 먼저, 앞자리는 IPv4 /24·IPv6 /48."""

import hashlib
import hmac
import logging

from starlette.datastructures import Headers

from core.matrix.grid_keymaker_secret_manager import Settings
from core.matrix.grid_operator_access_log_manager import (
    client_ip,
    email_detail,
    ip_hash,
    ip_prefix,
    warn_missing_ip_key,
)


def test_cf_header_wins_over_client_host():
    headers = Headers({"cf-connecting-ip": " 203.0.113.9 "})
    assert client_ip(headers, "172.18.0.5") == "203.0.113.9"


def test_falls_back_to_client_host_without_header():
    assert client_ip(Headers({}), "127.0.0.1") == "127.0.0.1"
    assert client_ip(Headers({}), None) is None


def test_prefix_cuts_ipv4_to_24_and_ipv6_to_48():
    assert ip_prefix("203.0.113.77") == "203.0.113.0/24"
    assert ip_prefix("2001:db8:abcd:12:34::1") == "2001:db8:abcd::/48"
    assert ip_prefix("::ffff:203.0.113.77") == "203.0.113.0/24"  # IPv4가 담긴 IPv6는 IPv4로 본다
    assert ip_prefix("testclient") is None and ip_prefix(None) is None


def test_hash_is_keyed_hmac_first_32_chars():
    expected = hmac.new(b"key", b"203.0.113.77", hashlib.sha256).hexdigest()[:32]
    assert ip_hash("203.0.113.77", "key") == expected
    assert ip_hash("203.0.113.77", "other") != expected
    assert ip_hash("203.0.113.77", "") is None  # 키가 없으면 남기지 않는다(키 없는 해시는 되돌릴 수 있다)
    assert ip_hash(None, "key") is None


def test_email_detail_has_hash_and_mask_but_not_email():
    detail = email_detail(" Someone@Example.com", "key")
    assert detail == {
        "email_hash": hmac.new(b"key", b"someone@example.com", hashlib.sha256).hexdigest()[:32],
        "email_masked": "So***@Example.com",
    }
    assert email_detail("ab@x.com", "")["email_hash"] is None
    assert email_detail(None, "key") is None


def test_warns_once_when_ip_key_missing(caplog):
    with caplog.at_level(logging.WARNING):
        warn_missing_ip_key(Settings(access_log_ip_key="k"))
        assert caplog.text == ""
        warn_missing_ip_key(Settings(access_log_ip_key=""))
    assert "ACCESS_LOG_IP_KEY" in caplog.text
