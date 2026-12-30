"""LLM 단계 평가 세트의 사례 파일(숏폼 나누기·말 판정). 계획 docs/plans/llm-eval-set.md 3장, 설계 docs/design/eval-harness.md 7장.

    worker/.venv/bin/python -m harness.tools.evalkit.llmcase extract <산출물>/<클립> <사례 폴더> --id a01 --source ours --rights "메모"
    worker/.venv/bin/python -m harness.tools.evalkit.llmcase manifest <사례 폴더> [--out harness/evalsets/llm/cases.json]

사례 하나는 JSON 하나다(영상 없음). 분할 프롬프트에 들어가는 값과 같은 것만 둔다.
- segments: runner.local 산출물 artifacts/analysis/stt.json 문장(가짜 문장 거르기 뒤)에서 글이 빈 문장을 뺀 것.
  plan 처리기가 받는 transcript(analyze 결과)와 같은 네 칸이다.
- stranger_face·close_up: plan 처리기와 같은 함수(`runner.handlers.plan.stranger_face_share`·`close_up_share`)로
  artifacts/analysis/faces.json에서 계산한다. faces.json이 없으면 null(plan도 얼굴 비율 없이 묻는다).
  runner.local처럼 주인공을 정하지 않으면 가장 오래 나온 인물을 주인공으로 친다. --protagonist를 주면 그 인물로 보고
  on_screen도 계산한다(지시 문장 prompt가 있을 때만 프롬프트에 들어간다).
- expect: 사람이 검수할 기대 결과. 절(speech, split)마다 "confirmed"·"reviewed"가 모두 true일 때만 정답으로 쓴다.
  extract는 비운 채로 만들고 초안은 llm_draft, 검수는 llm_review가 채운다.

사례 폴더·결과는 저장소 밖에 둔다(자막도 개인정보일 수 있다). git에는 manifest가 만든 목록(id, 출처, 권리 메모, sha256)만 둔다.
평가는 원본의 사본(이 JSON)만 읽는다. 게시물·릴스·카드뉴스·캡션·출처 표기를 바꾸거나 다시 올리지 않는다.
"""

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

from harness.tools.evalkit.metrics import WORKER  # noqa: F401  (worker를 sys.path에 넣는다)
from llm.tasks import Segment  # noqa: E402
from runner.handlers.plan import close_up_share, on_screen_share, stranger_face_share  # noqa: E402

VERSION = 1
SOURCES = ("ours", "licensed", "consented")  # A 우리 영상, B 재사용 허락 공개 영상, C 손님 동의(철회 추적 절차 뒤)
SECTIONS = ("speech", "split")
CASE_ID = re.compile(r"^\w[\w.-]*\Z")
SPAN_KEYS = ("good", "avoid")


def empty_expect() -> dict:
    return {"speech": {"value": None, "confirmed": False, "reviewed": False},
            "split": {"good": [], "avoid": [], "proper_nouns": [], "confirmed": False, "reviewed": False}}


def segments_from_stt(doc: dict) -> list[dict]:
    """stt.json 문장에서 plan 처리기가 받는 문장 목록(글이 빈 문장은 뺀다, handle_plan과 같다)."""
    return [{k: s[k] for k in ("segment_id", "start", "end", "text")} for s in doc["segments"]
            if s.get("text", "").strip()]


def face_shares(faces: dict | None, segments: list[dict], protagonists: list[str] = ()) -> dict:
    """plan 처리기와 같은 함수로 얼굴 비율을 계산한다. faces가 없으면 모두 None."""
    if faces is None:
        return {"on_screen": None, "stranger_face": None, "close_up": None}
    segs = [Segment(**s) for s in segments]
    ids = list(protagonists)
    return {"on_screen": on_screen_share(faces, segs, ids) if ids else None,
            "stranger_face": stranger_face_share(faces, segs, ids),
            "close_up": close_up_share(faces, segs)}


def extract(out_dir: Path, case_id: str, source: str, rights: str, protagonists: list[str] = ()) -> dict:
    """runner.local --out 폴더 하나에서 사례 JSON을 만든다(expect는 비어 있다)."""
    if not CASE_ID.match(case_id):
        raise ValueError(f"사례 id는 파일 이름에 쓸 수 있는 짧은 값이어야 한다: {case_id!r}")
    if source not in SOURCES:
        raise ValueError(f"출처는 {SOURCES} 중 하나다: {source}")
    analysis = out_dir / "artifacts" / "analysis"
    stt = json.loads((analysis / "stt.json").read_text(encoding="utf-8"))
    faces_path = analysis / "faces.json"
    faces = json.loads(faces_path.read_text(encoding="utf-8")) if faces_path.is_file() else None
    segments = segments_from_stt(stt)
    return {"version": VERSION, "id": case_id, "source": source, "rights": rights, "segments": segments,
            **face_shares(faces, segments, protagonists), "prompt": None,
            "protagonist_person_ids": list(protagonists), "expect": empty_expect()}


def reviewed(case: dict, section: str) -> bool:
    """사람이 검수 화면에서 확정한 절인지. 초안(AI)은 정답이 아니다."""
    sec = (case.get("expect") or {}).get(section)
    return isinstance(sec, dict) and sec.get("confirmed") is True and sec.get("reviewed") is True


def span_ids(case: dict, span: dict) -> list[str]:
    """{"from", "to"} 구간의 segment_id(자막 순서)."""
    ids = [s["segment_id"] for s in case["segments"]]
    lo, hi = ids.index(span["from"]), ids.index(span["to"])
    return ids[lo:hi + 1]


def problem(case: dict, done: list[str] = ()) -> str | None:
    """사례 파일이 틀렸거나, done 절(검수 완료로 고를 절)에 사람이 채울 값이 비었으면 그 설명."""
    if not isinstance(case, dict) or not CASE_ID.match(str(case.get("id") or "")):
        return "사례는 id가 있는 JSON 객체여야 한다"
    if case.get("source") not in SOURCES:
        return f"source는 {SOURCES} 중 하나다"
    segs = case.get("segments")
    if not isinstance(segs, list) or not segs:
        return "segments가 비었다"
    try:
        [Segment(**s) for s in segs]
    except (TypeError, ValueError) as e:
        return f"segments 형식이 틀렸다: {type(e).__name__}"
    ids = [s["segment_id"] for s in segs]
    if len(ids) != len(set(ids)):
        return "segment_id가 겹친다"
    expect = case.get("expect")
    if not isinstance(expect, dict):
        return "expect가 없다"
    split = expect.get("split") or {}
    for key in SPAN_KEYS:
        for span in split.get(key) or []:
            if not (isinstance(span, dict) and span.get("from") in ids and span.get("to") in ids
                    and ids.index(span["from"]) <= ids.index(span["to"])):
                return f"split.{key} 구간은 자막 순서대로 {{from, to}}(있는 segment_id)여야 한다: {span}"
            if key == "avoid" and not str(span.get("why") or "").strip():
                return f"피할 구간에는 이유(why)를 적는다: {span}"
    nouns = split.get("proper_nouns") or []
    if not all(isinstance(n, str) and n.strip() for n in nouns):
        return "proper_nouns는 빈칸 없는 글자 목록이다"
    for name in done:
        if name not in SECTIONS or not isinstance(expect.get(name), dict):
            return f"검수 완료로 고른 절이 없다: {name}"
    if "speech" in done and not isinstance(expect["speech"].get("value"), bool):
        return "speech.value는 true 또는 false"
    if "split" in done and not split.get("good"):
        return "split을 확정하려면 좋은 구간을 하나 이상 표시한다"
    return None


def load_cases(cases_dir: Path) -> list[dict]:
    """사례 폴더의 <id>.json 전부(이름 순). 틀린 파일이 있으면 ValueError."""
    out = []
    for path in sorted(cases_dir.glob("*.json")):
        case = json.loads(path.read_text(encoding="utf-8"))
        if msg := problem(case):
            raise ValueError(f"{path.name}: {msg}")
        if case["id"] != path.stem:
            raise ValueError(f"{path.name}: 파일 이름과 id({case['id']})가 다르다")
        out.append(case)
    return out


def case_sha256(case: dict) -> str:
    return hashlib.sha256(json.dumps(case, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def manifest(cases: list[dict]) -> list[dict]:
    """git에 두는 사례 목록. 글귀(자막·라벨)는 넣지 않는다."""
    return [{"id": c["id"], "source": c["source"], "rights": c.get("rights", ""), "sha256": case_sha256(c),
             "reviewed": [s for s in SECTIONS if reviewed(c, s)]} for c in cases]


def set_sha256(cases: list[dict]) -> str:
    """세트 전체의 sha256(사례 id와 내용). 라벨을 고치면 바뀐다."""
    text = "\n".join(f"{c['id']} {case_sha256(c)}" for c in sorted(cases, key=lambda c: c["id"]))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    tmp.replace(path)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m harness.tools.evalkit.llmcase", description="LLM 평가 사례 파일 도구")
    sub = ap.add_subparsers(dest="cmd", required=True)
    ex = sub.add_parser("extract", help="runner.local 산출물 폴더 하나로 사례 JSON을 만든다")
    ex.add_argument("out_dir", type=Path, help="runner.local --out 폴더")
    ex.add_argument("cases", type=Path, help="사례 폴더(저장소 밖)")
    ex.add_argument("--id", required=True)
    ex.add_argument("--source", required=True, choices=SOURCES)
    ex.add_argument("--rights", required=True, help="권리 메모(출처 링크·라이선스·촬영자)")
    ex.add_argument("--protagonist", action="append", default=[], help="주인공 person_id(없으면 가장 오래 나온 인물)")
    ex.add_argument("--force", action="store_true", help="있는 사례를 덮어쓴다(검수한 라벨도 지워진다)")
    mf = sub.add_parser("manifest", help="git에 둘 사례 목록(id, 출처, 권리 메모, sha256)을 쓴다")
    mf.add_argument("cases", type=Path)
    mf.add_argument("--out", type=Path, help="쓸 곳(없으면 표준 출력)")
    args = ap.parse_args(argv)
    if args.cmd == "extract":
        target = args.cases / f"{args.id}.json"
        if target.exists() and not args.force:
            print(f"이미 있다(덮어쓰려면 --force): {target}", file=sys.stderr)
            return 1
        write_json(target, extract(args.out_dir, args.id, args.source, args.rights, args.protagonist))
        print(f"사례를 썼다: {target}")
        return 0
    cases = load_cases(args.cases)
    data = {"set_sha256": set_sha256(cases), "cases": manifest(cases)}
    if args.out:
        write_json(args.out, data)
        print(f"사례 {len(cases)}개 목록을 썼다: {args.out}")
    else:
        print(json.dumps(data, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
