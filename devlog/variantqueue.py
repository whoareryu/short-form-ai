"""커머스 변형을 게시 전 검사한 뒤 12:00 대기열에 넣는다(로드맵 3A, 설계 docs/design/commerce-3a-posting.md 3장·4.2).

    worker/.venv/bin/python -m devlog.variantqueue [배치 폴더] [--dry-run] [--no-scope] [--no-lock] [--timeout 초]

- 배치 폴더(없으면 studio/data/variants/ 안 batch.json이 있는 폴더 가운데 이름이 가장 늦은 배치)의 편(meta.json이 있는 하위 폴더)마다
  harness.checks.prepost_check를 하위 프로세스로 부른다(devlog는 harness를 import하지 않는다, 설계 D1).
  variant_check가 무거워 systemd-run --user --scope 메모리 한도 안에서(--no-scope로 끈다), GPU 잠금을 잡고
  (--no-lock으로 끈다), 편마다 시간 제한을 두고 돈다.
- 통과: reelqueue.add(source="var-<행 id>", short_id="<배치>"), 항목 폴더에 gate.json(검사 결과·sha256).
  meta의 plan_id·tags를 대기열 meta에 옮긴다. 캡션 바이트는 바꾸지 않는다(넣은 뒤 sha256을 다시 본다).
- 실패: 넣지 않고 편 폴더는 그대로 둔다. 실패가 있으면 scripts/notify.sh로 한 줄 알린다.
- 통과·실패 모두 devlog/out/gate.jsonl에 한 줄(설계 4.2 형식).
- queue/PAUSE-var가 있으면 아무것도 넣지 않는다(D11). 같은 원본(var-<행>)이 대기열이나 게시 기록에 있으면 건너뛴다.
- 같은 배치의 같은 편이 gate.jsonl에 이미 판정(통과·실패)으로 있으면 다시 검사하지 않는다(실패 알림이 밤마다 반복되지
  않게). 다시 검사하려면 gate.jsonl에서 그 편 줄을 지운다.
- --dry-run은 판정만 출력하고 대기열·gate.jsonl·알림을 건드리지 않는다.
"""

import argparse
import hashlib
import json
import os
import signal
import subprocess
import sys
import tempfile
from collections.abc import Callable
from contextlib import AbstractContextManager, nullcontext
from datetime import datetime
from pathlib import Path

from devlog import ROOT, reelqueue
from devlog.daily import _notify
from devlog.sources import KST
# 작업자와 같은 잠금 파일(/tmp/cutpick-gpu.lock). 30분 안에 못 잡으면 GpuBusy
from runner.gpu_lock import GpuBusy, gpu_lock_wait

VARIANTS = ROOT / "studio" / "data" / "variants"
GATE = "gate.json"  # 대기열 항목 폴더의 검사 결과(게시 직전 재확인, 설계 4.3)
GATE_LOG = "gate.jsonl"  # 검사 기록(설계 4.2). harness/checks/post_check.py가 읽는다
TIMEOUT = 40 * 60  # 편 하나 검사 시간 제한(variant_check 약 90초 + promo_check 받아쓰기)
SCOPE = ("systemd-run", "--user", "--scope", "--quiet", "-p", "MemoryMax=17G", "-p", "MemorySwapMax=0")
LOG_KEYS = ("pass", "failed", "metrics", "video_sha256", "caption_sha256")

Checker = Callable[[Path], dict]  # 편 폴더 -> prepost_check --json 결과


def sha256(path: Path) -> str | None:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None


def prepost_command(folder: Path, out: Path, scope: bool = True) -> list[str]:
    cmd = [sys.executable, "-m", "harness.checks.prepost_check", str(folder), "--json", str(out)]
    return [*SCOPE, *cmd] if scope else cmd


def run_prepost(folder: Path, scope: bool = True, timeout: float = TIMEOUT, command=prepost_command) -> dict:
    """prepost_check를 하위 프로세스(셸 없음)로 돌려 --json 결과를 읽는다. 시간이 넘으면 프로세스 묶음을 끝낸다.

    결과를 못 읽으면 실패 결과({"pass": False, "failed": ["prepost_error"], "error": …}).
    """
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "result.json"
        proc = subprocess.Popen(command(folder, out, scope), cwd=ROOT, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, text=True, start_new_session=True)
        try:
            _, err = proc.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)
            proc.communicate()
            return _error(f"{timeout:.0f}초 안에 끝나지 않았다")
        try:
            result = json.loads(out.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return _error(f"종료 코드 {proc.returncode}: {(err or '')[-500:]}")
    return result if isinstance(result, dict) else _error("결과가 JSON 객체가 아니다")


def _error(why: str) -> dict:
    return {"pass": False, "failed": ["prepost_error"], "metrics": {}, "error": why}


def gate_problem(folder: Path) -> str | None:
    """대기열 항목의 gate.json이 pass 참이고 sha256이 지금 reel.mp4·caption.txt와 같은지. 문제가 있으면 까닭."""
    try:
        gate = json.loads((folder / GATE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return f"{GATE} 없음"
    if not isinstance(gate, dict) or gate.get("pass") is not True:
        return f"{GATE}가 통과가 아니다"
    if gate.get("video_sha256") != sha256(folder / "reel.mp4"):
        return "reel.mp4 sha256이 검사 기록과 다르다"
    if gate.get("caption_sha256") != sha256(folder / "caption.txt"):
        return "caption.txt sha256이 검사 기록과 다르다"
    return None


def latest_batch(root: Path = VARIANTS) -> Path | None:
    """이름이 가장 늦은 배치. batch.json이 있는 폴더만 본다(products/ 같은 배치가 아닌 폴더를 고르지 않는다)."""
    found = sorted(d.parent for d in root.glob("*/batch.json")) if root.is_dir() else []
    return found[-1] if found else None


def pieces(batch: Path) -> list[Path]:
    return sorted(d for d in batch.iterdir() if d.is_dir() and (d / "meta.json").is_file())


def _link(folder: Path) -> dict:
    try:
        meta = json.loads((folder / "meta.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    # audio: 새 소리 방식 표시(배경음악 없음). 게시 전 교차검증이 대기열 meta에서 읽는다
    return {k: meta[k] for k in ("plan_id", "tags", "audio") if isinstance(meta, dict) and meta.get(k)}


def judged(base: Path) -> dict[tuple[str, str], dict]:
    """gate.jsonl의 판정 기록: (배치, 행) -> 마지막 줄. 읽지 못하는 줄은 건너뛴다."""
    path = base / GATE_LOG
    found = {}
    for text in path.read_text(encoding="utf-8").splitlines() if path.is_file() else []:
        try:
            line = json.loads(text)
        except ValueError:
            continue
        if isinstance(line, dict) and line.get("batch") and line.get("row"):
            found[(line["batch"], line["row"])] = line
    return found


def _log(base: Path, line: dict) -> None:
    base.mkdir(parents=True, exist_ok=True)
    with (base / GATE_LOG).open("a", encoding="utf-8") as f:
        f.write(json.dumps(line, ensure_ascii=False) + "\n")


def _enqueue(base: Path, batch: str, folder: Path, source: str, result: dict) -> str | None:
    """통과한 편을 넣는다. 검사한 파일과 넣은 파일의 sha256이 다르면 항목을 지우고 까닭을 돌려준다."""
    video, caption = folder / "video.mp4", folder / "caption.txt"
    if (sha256(video), sha256(caption)) != (result.get("video_sha256"), result.get("caption_sha256")):
        return "검사 뒤 편 파일이 바뀌었다"
    gate = {k: result.get(k) for k in LOG_KEYS} | {"batch": batch, "row": folder.name, "source": source}
    meta = {**_link(folder), "batch": batch, "row": folder.name}
    item = reelqueue.add(base, source, batch, video, caption.read_bytes().decode("utf-8"), meta,
                         extra={GATE: json.dumps(gate, ensure_ascii=False, indent=1) + "\n"})
    if problem := gate_problem(item):
        (item / "meta.json").unlink()  # meta.json이 없으면 고르지 않는다. 남은 파일은 사람이 본다
        return f"넣은 항목이 검사한 파일과 다르다({problem})"
    return None


def run(base: Path, batch: Path, check: Checker, *, dry_run: bool = False,
        lock: Callable[[], AbstractContextManager] = gpu_lock_wait,
        notify: Callable[[str, str], None] = _notify, now: Callable[[], datetime] = lambda: datetime.now(KST)) -> int:
    if reelqueue.var_paused(base):
        print(f"{reelqueue.QUEUE}/{reelqueue.PAUSE_VAR}가 있어 넣지 않는다")
        return 0
    done = reelqueue.queued_sources(base) | reelqueue.posted_sources(base)
    seen = judged(base)
    failures = []
    for folder in pieces(batch):
        source = reelqueue.VAR + folder.name
        if source in done:
            print(f"{source}: 대기열이나 게시 기록에 이미 있어 건너뜀")
            continue
        if (batch.name, folder.name) in seen:
            print(f"{source}: gate.jsonl에 이 배치의 판정이 이미 있어 건너뜀(다시 보려면 그 줄을 지운다)")
            continue
        try:
            with lock():
                result = check(folder)
        except GpuBusy as e:
            print(f"GPU 잠금을 못 잡아 멈춘다: {e}", file=sys.stderr)
            notify("CutPick 3A: 게시 전 검사 멈춤", str(e))
            return 1
        passed = result.get("pass") is True
        why = ", ".join(result.get("failed") or []) or result.get("error", "")
        if dry_run:
            print(f"{'통과' if passed else '실패'}  {source}  {why}  건너뜀: {', '.join(result.get('skipped') or [])}")
            continue
        if passed and (problem := _enqueue(base, batch.name, folder, source, result)):
            passed, result = False, result | {"pass": False, "failed": ["enqueue_sha256"], "error": problem}
            why = problem
        line = {"at": now().isoformat(timespec="seconds"), "batch": batch.name, "row": folder.name, "source": source}
        _log(base, line | {k: result.get(k) for k in LOG_KEYS} | ({"error": result["error"]} if "error" in result else {}))
        if passed:
            done.add(source)
            print(f"넣음  {source}-{batch.name}")
        else:
            failures.append(f"{folder.name}: {why}")
            print(f"실패  {source}  {why}", file=sys.stderr)
    if failures and not dry_run:
        notify(f"CutPick 3A: 게시 전 검사 실패 {len(failures)}편", f"배치 {batch.name}. " + "; ".join(failures))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="변형 편을 게시 전 검사하고 통과한 편만 12:00 대기열에 넣는다")
    parser.add_argument("batch", nargs="?", type=Path, help="배치 폴더(기본 studio/data/variants/에서 batch.json이 있는 가장 늦은 배치)")
    parser.add_argument("--dry-run", action="store_true", help="넣지 않고 판정만 출력한다")
    parser.add_argument("--no-scope", action="store_true", help="systemd-run 메모리 한도 없이 부른다(개발용)")
    parser.add_argument("--no-lock", action="store_true", help="GPU 잠금을 잡지 않는다(개발용)")
    parser.add_argument("--timeout", type=float, default=TIMEOUT, help="편 하나 검사 시간 제한(초)")
    args = parser.parse_args(argv)
    batch = args.batch or latest_batch()
    if batch is None or not batch.is_dir():
        print(f"배치 폴더가 없다: {batch or VARIANTS}", file=sys.stderr)
        return 1
    base = ROOT / "devlog" / "out"

    def check(folder: Path) -> dict:
        return run_prepost(folder, scope=not args.no_scope, timeout=args.timeout)

    lock = nullcontext if args.no_lock else gpu_lock_wait
    return run(base, batch.resolve(), check, dry_run=args.dry_run, lock=lock)


if __name__ == "__main__":
    raise SystemExit(main())
