"""권리 기록 검사 테스트: 기록이 모두 맞으면 통과, 기록 없는 자산·규칙 위반 기록이 하나라도 있으면 실패."""

import json
from datetime import date

from harness.checks import rights_check as rc

TODAY = date(2026, 12, 16)
OWN = {"id": "p-001", "kind": "product_photo", "path": "assets/p-001.jpg", "source": "직접 촬영",
       "license": "own", "recorded_at": "2026-12-16"}
PERSON = {"id": "ref-1", "kind": "reference_video", "path": "assets/ref-1.mp4", "source": "지인 촬영",
          "license": "own", "recorded_at": "2026-12-16", "contains_person": True}  # 동의 기록 없음


def files(root, *names):
    for n in names:
        (root / n).parent.mkdir(parents=True, exist_ok=True)
        (root / n).write_bytes(b"x")
    return root


def test_all_recorded_assets_pass(tmp_path):
    files(tmp_path, "assets/p-001.jpg")
    r = rc.check([OWN], [tmp_path / "assets"], TODAY, root=tmp_path)
    assert r["passed"] and r["metrics"]["rights_manifest"]["value"] == 1.0


def test_unrecorded_asset_fails(tmp_path):
    files(tmp_path, "assets/p-001.jpg", "assets/stolen.mp4", "assets/.hidden")
    r = rc.check([OWN], [tmp_path / "assets"], TODAY, root=tmp_path)
    assert not r["passed"] and r["metrics"]["rights_manifest"]["value"] == 0.5
    assert r["problems"] == {str(tmp_path / "assets/stolen.mp4"): ["기록 없음"]}


def test_person_without_consent_fails(tmp_path):
    r = rc.check([OWN, PERSON], None, TODAY, root=tmp_path)
    assert r["failed"] == ["rights_manifest"]
    assert "서면 동의 document, scope, expires 없음" in r["problems"]["ref-1"]


def test_duplicate_ids_fail(tmp_path):
    r = rc.check([OWN, OWN | {"path": "assets/other.jpg"}], None, TODAY, root=tmp_path)
    assert not r["passed"] and r["problems"]["p-001"] == ["id 중복"]


def test_main_reads_manifest(tmp_path):
    manifest = tmp_path / "rights.json"
    manifest.write_text(json.dumps({"version": 1, "assets": [OWN, PERSON]}), encoding="utf-8")
    assert rc.main(["--manifest", str(manifest), "--json", str(tmp_path / "o.json")], today=TODAY) == 1
    manifest.write_text(json.dumps({"version": 1, "assets": [OWN]}), encoding="utf-8")
    assert rc.main(["--manifest", str(manifest), "--json", str(tmp_path / "o.json")], today=TODAY) == 0


def test_committed_manifest_passes():
    assert rc.main(["--json", "/dev/null"]) == 0
