"""게시 전 검사(로드맵 3A, 설계 docs/design/commerce-3a-posting.md 4장): 변형 편 폴더 하나를 게시해도 되는지 판정한다.

    worker/.venv/bin/python -m harness.checks.prepost_check <편 폴더> [--plans studio/library/plans] [--json OUT]

편 폴더는 studio.variants 결과(meta.json, caption.txt, video.mp4, variant.json)다. 싼 것부터 차례로 보고, 하나라도
실패하면 뒤는 돌리지 않는다(skipped에 적는다).
- no_payment(6): meta disclosure.ad 거짓, disclosure.virtual 참, rights 기록이 있고 real_brand가 모두 거짓
- plan_link(7): plan_id 기획 파일이 있고 tags가 분류 체계 기획용 값. loop_check.plan_link_problem(3B 분자 조건)과 같은 함수
- caption_core(5): devlog.publish.check_caption(게시 때와 같은 고정 해시태그 규칙, 캡션은 게시 때처럼 앞뒤 공백을 뺀다)
- disclosure_present(1), rights_manifest(2), promo_check 다섯 지표(4, 로드맵 2주차 공통 줄), product_fidelity·
  face_consistency·unknown_faces(3): 각 검사를 하위 프로세스로 돌려(--json) 결과를 읽는다. 기준값은 각 검사 파일의
  THRESHOLDS 그대로다. variant_check는 BiRefNet(최대 6.8GB)·DINOv2를 쓰므로 메모리 한도 scope 안에서 부른다.
결과: {pass, failed: [지표…], metrics: {지표: {value, passed, …}}, skipped: [단계…], video_sha256, caption_sha256}.
실패가 있으면 종료 코드 1이다.
"""

import argparse
import hashlib
import json
import subprocess
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from devlog.publish import PublishError, check_caption  # noqa: E402
from harness.checks.loop_check import plan_link_problem  # noqa: E402
from studio.schema import PLANS  # noqa: E402

PROMO_METRICS = ("line_match", "hook_voiced", "max_gap", "sync_offset", "total_seconds")  # 로드맵 2주차 공통 줄
SUBCHECKS = (  # (검사 모듈, 판정할 지표, 편 폴더 -> 인자). 싼 것부터
    ("disclosure_check", ("disclosure_present",), lambda f: [str(f)]),
    ("rights_check", ("rights_manifest",), lambda f: [str(f)]),
    ("promo_check", PROMO_METRICS, lambda f: [str(f / "video.mp4"), str(f / "meta.json")]),
    ("variant_check", ("product_fidelity", "face_consistency", "unknown_faces"), lambda f: [str(f / "variant.json")]),
)
Runner = Callable[[str, list[str]], dict]  # (검사 모듈, 인자) -> 그 검사의 --json 결과


def run_check(module: str, args: list[str], run=subprocess.run) -> dict:
    """harness.checks.<module>을 같은 파이썬으로 돌려 --json 결과를 읽는다. 결과가 없으면 {"error": …}."""
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "result.json"
        done = run([sys.executable, "-m", f"harness.checks.{module}", *args, "--json", str(out)],
                   cwd=ROOT, capture_output=True, text=True)
        try:
            return json.loads(out.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {"error": f"종료 코드 {done.returncode}: {(done.stderr or '')[-500:]}"}


def _sha256(path: Path) -> str | None:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None


def _meta(folder: Path) -> dict:
    try:
        data = json.loads((folder / "meta.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def no_payment(meta: dict) -> dict:
    d = meta.get("disclosure") or {}
    rights = meta.get("rights") or []
    problems = []
    if not meta:
        problems.append("meta.json 없음")
    if d.get("ad") is not False:
        problems.append("disclosure.ad가 거짓이 아니다(대가 있는 편은 3A에서 올리지 않는다)")
    if d.get("virtual") is not True:
        problems.append("disclosure.virtual이 참이 아니다")
    if not rights:
        problems.append("rights 기록 없음")
    if any(r.get("real_brand") is not False for r in rights):
        problems.append("real_brand가 거짓이 아닌 기록이 있다")
    return {"value": not problems, "passed": not problems, "problems": problems}


def plan_link(meta: dict, plans: Path) -> dict:
    problem = plan_link_problem(meta.get("plan_id"), meta.get("tags"), plans)
    return {"value": problem is None, "passed": problem is None, "plan_id": meta.get("plan_id"),
            **({"problem": problem} if problem else {})}


def caption_core(folder: Path) -> dict:
    path = folder / "caption.txt"
    try:
        check_caption(path.read_text(encoding="utf-8").strip())
    except OSError:
        return {"value": False, "passed": False, "problem": "caption.txt 없음"}
    except PublishError as e:
        return {"value": False, "passed": False, "problem": str(e)}
    return {"value": True, "passed": True}


def check(folder: Path, plans: Path = PLANS, runner: Runner | None = None) -> dict:
    runner = runner or run_check
    meta = _meta(folder)
    steps = [("no_payment", lambda: {"no_payment": no_payment(meta)}),
             ("plan_link", lambda: {"plan_link": plan_link(meta, plans)}),
             ("caption_core", lambda: {"caption_core": caption_core(folder)})]
    for module, names, args in SUBCHECKS:
        def sub(module=module, names=names, args=args) -> dict:
            got = runner(module, args(folder))
            found = got.get("metrics") or {}
            out = {}
            for name in names:
                m = found.get(name)
                if not isinstance(m, dict) or not isinstance(m.get("passed"), bool):
                    m = {"value": None, "passed": False, "error": got.get("error") or f"{module} 결과에 {name} 없음"}
                out[name] = m
            return out
        steps.append((module, sub))
    metrics: dict[str, dict] = {}
    failed: list[str] = []
    skipped: list[str] = []
    for name, step in steps:
        if failed:
            skipped.append(name)
            continue
        got = step()
        metrics |= got
        failed += [k for k, m in got.items() if m["passed"] is False]
    return {"pass": not failed, "failed": failed, "metrics": metrics, "skipped": skipped,
            "video_sha256": _sha256(folder / "video.mp4"), "caption_sha256": _sha256(folder / "caption.txt")}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="변형 편 하나의 게시 전 검사(실패가 있으면 종료 코드 1)")
    parser.add_argument("folder", type=Path, help="변형 편 폴더(meta.json, caption.txt, video.mp4, variant.json)")
    parser.add_argument("--plans", type=Path, default=PLANS)
    parser.add_argument("--json", type=Path, help="결과 JSON을 쓸 곳(없으면 표준 출력)")
    args = parser.parse_args(argv)
    result = check(args.folder, args.plans, run_check)
    text = json.dumps(result, ensure_ascii=False, indent=2)
    if args.json:
        args.json.write_text(text + "\n", encoding="utf-8")
        for name, m in result["metrics"].items():
            print(f"{'통과' if m['passed'] else '실패'}  {name} = {m.get('value')}")
        if result["skipped"]:
            print(f"건너뜀  {', '.join(result['skipped'])}")
    else:
        print(text)
    return 0 if result["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
