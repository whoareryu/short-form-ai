"""권리 기록 검사 테스트: 기록이 모두 맞으면 통과, 기록 없는 자산·규칙 위반 기록이 하나라도 있으면 실패."""

import json
from datetime import date

import pytest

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


# 변형 폴더(studio.variants 결과): 편별 meta.json의 rights 칸
def variant(root, *, bad=None):
    """root/v/b1/p-mug__bg-cafe 편 하나와 기준 사진, 그 기준 사진의 rights.json 기록을 만든다."""
    import hashlib

    from PIL import Image

    sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()  # noqa: E731
    folder = root / "v/b1/p-mug__bg-cafe"
    (folder / "bg").mkdir(parents=True)
    (root / "v/products").mkdir(parents=True)
    photo = root / "v/products/p-mug.png"
    Image.new("RGB", (8, 8), "white").save(photo)
    (folder / "product.png").write_bytes(photo.read_bytes())
    (folder / "bg/spec.json").write_text(json.dumps({"seed": 1, "prompts": ["a table, no people"]}), encoding="utf-8")
    Image.new("RGB", (8, 8), "gray").save(folder / "bg/shot-1.png")
    Image.new("RGB", (8, 8), "red").save(folder / "scene-1.png")
    made = [{"path": f"v/b1/p-mug__bg-cafe/{name}", "kind": kind, "source": "FLUX 배경", "prompt_ref": "bg/spec.json#0",
             "license": "ai_generated", "model": "FLUX.1-schnell", "contains_person": False, "real_brand": False,
             "sha256": sha(folder / name)} for name, kind in (("bg/shot-1.png", "background"), ("scene-1.png", "generated"))]
    product = {"path": "v/products/p-mug.png", "sha256": sha(photo), "license": "ai_generated", "kind": "product_photo",
               "source": "studio/rights.json 기록", "contains_person": False, "real_brand": False}
    meta = {"row": {"product": "p-mug", "background": "bg-cafe"}, "created_at": "2026-12-16T03:00:00+09:00",
            "rights": made + [product]}
    if bad:
        bad(meta, folder)
    (folder / "meta.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    manifest = [{"id": "gen-p-mug", "kind": "product_photo", "path": "v/products/p-mug.png", "source": "FLUX 기준 사진",
                 "license": "ai_generated", "recorded_at": "2026-12-16", "sha256": sha(photo)}]
    return folder, manifest


def test_variant_folder_passes(tmp_path):
    folder, manifest = variant(tmp_path)
    for target in (folder, folder.parent):  # 편 폴더, 배치 폴더
        r = rc.check(manifest, [target], TODAY, root=tmp_path)
        assert r["passed"], r["problems"]
        assert r["metrics"]["rights_manifest"]["assets"] == 3


def _set(i, **kv):
    def bad(meta, folder):
        meta["rights"][i].update(kv)
    return bad


def _drop(i, key):
    def bad(meta, folder):
        del meta["rights"][i][key]
    return bad


def _write(name, data=b"changed"):
    def bad(meta, folder):
        (folder / name).write_bytes(data)
    return bad


def _unlink(name):
    def bad(meta, folder):
        (folder / name).unlink()
    return bad


@pytest.mark.parametrize("bad, expect", [
    (_write("scene-1.png"), "sha256 다름"),  # 기록 뒤 파일이 바뀜(sha 불일치)
    (lambda m, f: m.pop("rights"), "rights 칸 없음"),
    (lambda m, f: m.update(rights=[]), "rights 칸 없음"),
    (_unlink("scene-1.png"), "파일 없음"),  # 파일 누락
    (_write("extra.png"), "기록 없음"),  # 기록 없는 그림
    (_drop(0, "source"), "source 없음"),
    (_drop(0, "model"), "model(생성 모델) 없음"),
    (_drop(1, "prompt_ref"), "prompt_ref 없음"),
    (_set(0, prompt_ref="bg/spec.json#5"), "프롬프트 없음"),
    (_set(0, prompt_ref="bg/nope.json#0"), "파일 없음"),
    (_drop(0, "sha256"), "sha256 없음"),
    (_drop(1, "contains_person"), "contains_person 칸 없음"),
    (_set(1, contains_person=True), "사람 있음"),
    (_set(1, real_brand=True), "서면 동의"),
    (_set(2, sha256="0" * 64), "rights.json에 같은 path·sha256 기록 없음"),
])
def test_variant_violations_fail(tmp_path, bad, expect):
    folder, manifest = variant(tmp_path, bad=bad)
    r = rc.check(manifest, [folder.parent], TODAY, root=tmp_path)
    assert not r["passed"]
    assert any(expect in why for whys in r["problems"].values() for why in whys), r["problems"]
