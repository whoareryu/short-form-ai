"""권리 기록 규칙과 표시 문구 테스트."""

import hashlib
from datetime import date

import pytest

from studio import rights as rg

TODAY = date(2026, 12, 16)
CONSENT = {"document": "studio/library/consent/kim.pdf", "scope": "인스타 릴스, 1년", "expires": "2027-12-31"}


def rec(**kw) -> dict:
    return {"id": "a1", "kind": "product_photo", "source": "직접 촬영", "license": "own", "recorded_at": "2026-12-16"} | kw


def test_committed_manifest_is_valid():
    assert all(not rg.problems(r, TODAY) for r in rg.load_manifest())


@pytest.mark.parametrize("record", [
    rec(),
    rec(license="cc0", source_url="https://example.org/x"),
    rec(license="cc_by", attribution="홍길동, 제목 · CC BY", source_url="https://example.org/x"),
    rec(kind="character_ref", license="ai_generated", contains_person=True),  # AI 가상 캐릭터
    rec(contains_person=True, consent=CONSENT),
    rec(license="permission", real_brand=True, consent=CONSENT),
])
def test_valid_records(record):
    assert rg.problems(record, TODAY) == []


@pytest.mark.parametrize("record,why", [
    ({"id": "a1"}, "source 없음"),
    (rec(license="unknown"), "license unknown 모름"),
    (rec(kind="photo"), "kind photo 모름"),
    (rec(license="cc_by"), "CC BY는 attribution·source_url 필요"),
    (rec(contains_person=True), "서면 동의 document, scope, expires 없음"),  # 실존 인물은 동의 없이 못 쓴다
    (rec(license="permission", consent={"document": "x"}), "서면 동의 scope, expires 없음"),
    (rec(real_brand=True, consent=CONSENT | {"expires": "2026-12-01"}), "동의 기한 2026-12-01 지남"),
])
def test_invalid_records(record, why):
    assert why in rg.problems(record, TODAY)


def test_sha256_mismatch(tmp_path):
    f = tmp_path / "p.jpg"
    f.write_bytes(b"original")
    good = hashlib.sha256(b"original").hexdigest()
    assert rg.problems(rec(path="p.jpg", sha256=good), TODAY, tmp_path) == []
    f.write_bytes(b"changed")
    assert "sha256 다름(기록 뒤 파일이 바뀜)" in rg.problems(rec(path="p.jpg", sha256=good), TODAY, tmp_path)


def test_disclosure():
    assert rg.disclosure(ai=False, ad=False, affiliate=False) == ([], [])
    badges, lines = rg.disclosure(ai=True, ad=False, affiliate=True)
    assert badges == [rg.AD_BADGE, rg.AI_BADGE]
    assert lines == [rg.AFFILIATE_CAPTION, rg.AI_CAPTION]  # 경제적 이해관계가 캡션 맨 앞
    assert all(hasattr(rg, name) for name in rg.NEEDS_REVIEW)
