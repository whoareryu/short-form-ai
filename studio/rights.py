"""권리·표시 규칙(로드맵 1D, 원칙 1·2·4·5·6).

자산(레퍼런스 영상, 제품 사진, 배경, 캐릭터 기준 이미지, 음악, 생성물)마다 studio/rights.json에 출처·라이선스·동의를
적는다. 기록이 없거나 규칙에 어긋나는 자산은 다음 단계로 가지 않는다(검사 harness/checks/rights_check.py, `rights_manifest`).

rights.json 한 건:
    {"id": "ref-own-003", "kind": "reference_video", "path": "studio/library/refs/ref-own-003.mp4",
     "source": "직접 촬영 2026-12-16", "license": "own", "recorded_at": "2026-12-16",
     "contains_person": false, "real_brand": false}
- license: LICENSES 중 하나. cc_by·cc_by_sa는 attribution(표기 문구)과 source_url이 있어야 한다.
- permission(허락), 사람이 나오는 자산(contains_person, AI 생성 제외), 실존 브랜드 자산(real_brand)은
  consent {"document": 서면 위치, "scope": 쓸 수 있는 범위, "expires": YYYY-MM-DD}가 있어야 하고 기한이 남아 있어야 한다.
- sha256이 있으면 파일 내용이 그 값과 같아야 한다(기록한 뒤 바뀐 파일을 막는다).
"""

import hashlib
import json
from collections import Counter
from datetime import date
from pathlib import Path

from studio import ROOT

MANIFEST = ROOT / "studio" / "rights.json"
KINDS = ("reference_video", "product_photo", "background", "character_ref", "music", "generated", "other")
LICENSES = ("own", "cc0", "cc_by", "cc_by_sa", "permission", "ai_generated")
REQUIRED = ("id", "kind", "source", "license", "recorded_at")

# 표시 문구. AI 표시는 devlog 가상 상품 릴스(devlog/promoreel.py BADGE·DISCLOSURE)를 넓힌 것이다.
AI_BADGE = "AI 생성"  # 영상 내내
AI_CAPTION = "※ 이 영상은 AI로 만든 장면·인물이 들어 있습니다."  # 캡션 첫 줄
AI_CHARACTER_BADGE = "AI 캐릭터"  # 가상 캐릭터가 나오는 영상(2D)
VIRTUAL_BADGE = "가상 상품"  # 지어낸 브랜드·상품(2B 변형). 대가 없는 가상 상품 예시는 "광고"를 붙이지 않는다(2026-12-16, 사용자)
# 광고·대가 표시(공정위 「추천·보증 등에 관한 표시·광고 심사지침」). 실제 광고주 영상(대가 있음)에만 붙인다.
# 확인 필요: 지침 원문은 실제 광고주 영상을 만들 때 사람이 읽고 문구를 고정한다(2026-12-16, 사용자).
AD_BADGE = "광고"  # 영상 내내
AD_CAPTION = "[광고] 이 영상은 브랜드로부터 대가를 받고 만들었습니다."
AFFILIATE_CAPTION = "[광고] 이 게시물의 링크로 구매하면 수수료를 받습니다."
NEEDS_REVIEW = ("AD_BADGE", "AD_CAPTION", "AFFILIATE_CAPTION")  # 사람 확인 전 문구


def disclosure(ai: bool, ad: bool, affiliate: bool) -> tuple[list[str], list[str]]:
    """(영상 내내 띄울 배지, 캡션 첫 줄들). 기획의 concept.disclosure 플래그를 그대로 받는다."""
    badges = ([AD_BADGE] if ad or affiliate else []) + ([AI_BADGE] if ai else [])
    lines = ([AD_CAPTION] if ad else []) + ([AFFILIATE_CAPTION] if affiliate else []) + ([AI_CAPTION] if ai else [])
    return badges, lines


def load_manifest(path: Path = MANIFEST) -> list[dict]:
    data = json.loads(path.read_text(encoding="utf-8"))
    return data["assets"]


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def problems(rec: dict, today: date, root: Path = ROOT) -> list[str]:
    """기록 한 건이 규칙에 어긋나는 까닭들. 비면 통과."""
    out = [f"{k} 없음" for k in REQUIRED if not rec.get(k)]
    lic = rec.get("license")
    if rec.get("kind") and rec["kind"] not in KINDS:
        out.append(f"kind {rec['kind']} 모름")
    if lic and lic not in LICENSES:
        out.append(f"license {lic} 모름")
    if lic in ("cc_by", "cc_by_sa") and not (rec.get("attribution") and rec.get("source_url")):
        out.append("CC BY는 attribution·source_url 필요")
    needs_consent = (lic == "permission" or rec.get("real_brand")
                     or (rec.get("contains_person") and lic != "ai_generated"))
    if needs_consent:
        c = rec.get("consent") or {}
        missing = [k for k in ("document", "scope", "expires") if not c.get(k)]
        if missing:
            out.append(f"서면 동의 {', '.join(missing)} 없음")
        else:
            try:
                if date.fromisoformat(c["expires"]) < today:
                    out.append(f"동의 기한 {c['expires']} 지남")
            except ValueError:
                out.append(f"동의 기한 {c['expires']} 날짜 아님")
    if rec.get("sha256") and rec.get("path"):
        f = root / rec["path"]
        if f.is_file() and _sha256(f) != rec["sha256"]:
            out.append("sha256 다름(기록 뒤 파일이 바뀜)")
    return out


def _files(paths: list[Path]) -> list[Path]:
    out = []
    for p in paths:
        if p.is_dir():
            out += sorted(f for f in p.rglob("*") if f.is_file() and not any(s.startswith(".") for s in f.relative_to(p).parts))
        else:
            out.append(p)
    return out


IMAGES = (".png", ".jpg", ".jpeg", ".webp")


def variant_folders(p: Path) -> list[Path]:
    """편 폴더(meta.json 있음) 하나면 그것, 배치 폴더면 안의 편 폴더들, 아니면 빈 목록."""
    if not p.is_dir():
        return []
    if (p / "meta.json").is_file():
        return [p]
    return sorted(d for d in p.iterdir() if (d / "meta.json").is_file())


def _prompt_problems(folder: Path, ref: str | None) -> list[str]:
    if not ref:
        return ["prompt_ref 없음"]
    name, _, idx = ref.partition("#")
    spec = folder / name
    if not spec.is_file():
        return [f"prompt_ref {ref}: 파일 없음"]
    try:
        prompt = json.loads(spec.read_text(encoding="utf-8"))["prompts"][int(idx)]
    except (ValueError, KeyError, IndexError, TypeError):
        prompt = ""
    return [] if isinstance(prompt, str) and prompt.strip() else [f"prompt_ref {ref}: 프롬프트 없음"]


def check_variant(folder: Path, manifest: list[dict], today: date, root: Path = ROOT) -> dict[str, list[str]]:
    """편 폴더 하나의 {자산 이름: 어긋난 까닭}."""
    meta = json.loads((folder / "meta.json").read_text(encoding="utf-8"))
    recs = meta.get("rights")
    if not recs:
        return {str(folder / "meta.json"): ["rights 칸 없음"]}
    listed = {(r.get("path"), r.get("sha256")): r for r in manifest}
    people_ok = bool((meta.get("row") or {}).get("character"))
    report, shas = {}, set()
    for rec in recs:
        path = rec.get("path") or "?"
        f = root / path
        found = [] if f.is_file() else ["파일 없음"]
        if f.is_file():
            shas.add(_sha256(f))
        found += problems({"id": path, "recorded_at": (meta.get("created_at") or "")[:10], **rec}, today, root)
        found += [f"{k} 없음" for k in ("sha256",) if not rec.get(k)]
        found += [f"{k} 칸 없음" for k in ("contains_person", "real_brand") if not isinstance(rec.get(k), bool)]
        if rec.get("contains_person") and not people_ok:
            found.append("사람 있음(캐릭터 없는 편)")
        if rec.get("kind") == "product_photo":
            m = listed.get((path, rec.get("sha256")))
            found += (["rights.json에 같은 path·sha256 기록 없음"] if m is None
                      else [f"rights.json: {p}" for p in problems(m, today, root)])
        elif rec.get("license") == "ai_generated":
            found += ([] if rec.get("model") else ["model(생성 모델) 없음"]) + _prompt_problems(folder, rec.get("prompt_ref"))
        report[path] = found
    for img in sorted(folder.rglob("*")):
        if img.suffix.lower() in IMAGES and img.is_file() and _sha256(img) not in shas:
            report[str(img)] = ["기록 없음"]
    return report


def asset_report(records: list[dict], assets: list[Path] | None, today: date, root: Path = ROOT) -> dict[str, list[str]]:
    """{자산 이름: 어긋난 까닭}(비면 통과). 자산을 안 주면 기록 전부, 변형 폴더는 편별 meta.json의 rights 칸으로 본다.
    harness/checks/rights_check.py가 이것으로 `rights_manifest`를 잰다."""
    dup = {k for k, n in Counter(r.get("id") for r in records).items() if n > 1}
    issues = {}
    for r in records:
        found = problems(r, today, root) + (["id 중복"] if r.get("id") in dup else [])
        issues[r.get("id") or "?"] = found
    if assets is None:
        report = {rid: found for rid, found in issues.items()}
    else:
        by_path = {(root / r["path"]).resolve(): r for r in records if r.get("path")}
        report = {}
        for p in assets:
            for folder in variant_folders(p):
                report.update(check_variant(folder, records, today, root))
        for f in _files([p for p in assets if not variant_folders(p)]):
            rec = by_path.get(f.resolve())
            name = str(f)
            report[name] = ["기록 없음"] if rec is None else issues[rec.get("id") or "?"]
    return report
