"""개발 일지와 전후 비교 릴스를 종류마다 하루 한 편씩 올린다. python -m devlog.post [--kind devlog|beforeafter] [--date YYYY-MM-DD]

- devlog(19:00, 기본): 그날 개발 일지를 devlog.daily로 만든 뒤 바로 올린다(2026-12-11 사용자 결정).
- beforeafter(12:00): 전후 비교 대기열에서 하나를 올린다.
종류마다 그날 이미 올렸으면 아무것도 하지 않는다. 기록은 posts.json.
올리기 직전 모든 종류를 codex로 교차검증하고, 통과하면 Gemini(무료 등급, devlog/geminigate.py)에 두 번째로 묻는다
(불합격이면 사람 확인 필요로 막고, 키 없음·오류·한도 초과는 건너뜀). 통과하지 못하면 올리지 않고 알린다(대기열 항목은
queue/failed/로). var-는 기존 gate.json 재확인을 먼저 하고 그 뒤에 교차검증한다.
전후 비교 편(promo-·var-가 아닌 항목)은 워터마크가 없다고 확인한 원본이고 render 스펙이 있어야 교차검증으로 넘긴다.
아니면 queue/failed/로 옮기고 알린다.
"""

import argparse
import json
import shutil
import sys
from collections.abc import Callable
from datetime import date, datetime
from pathlib import Path

import httpx

from devlog import ROOT, codexgate, daily, geminigate, reelqueue, variantqueue
from devlog.publish import PublishError, load_config, publish
from devlog.sources import KST, watermark_free

POSTS = reelqueue.POSTS
LINK_KEYS = ("plan_id", "tags")  # 대기열 meta에 있으면 posts.json에 옮긴다(기획 연결, 설계 insights-report 8장)


def _send(folder: Path, video: str) -> str | None:
    with httpx.Client(timeout=120) as client:
        return publish(folder, load_config(), client, video=video)


def _human_ok(*_args, **_kwargs):
    raise codexgate.SecondSkip(f"사람이 확인함({reelqueue.HUMAN_OK})")


def _review(folder: Path, video: str, kind: str, base: Path) -> codexgate.Verdict:
    k = codexgate.kind_of(folder, kind)
    second = _human_ok if (folder / reelqueue.HUMAN_OK).exists() else geminigate.judge_from_env()
    return codexgate.review(folder, video, k, base, fixer=codexgate.default_fixer(folder, k),
                            variants_dir=ROOT / "studio" / "data" / "variants", second=second)


def _hold_for_human(folder: Path, verdict: codexgate.Verdict) -> None:
    """codex 통과 + Gemini 불합격 항목은 failed로 옮기지 않고 대기열에 보류 표시를 남긴다(reelqueue.held로 보인다).
    사람이 괜찮다고 보면 human-review.json을 지우고 human-ok.json을 두면 다음 게시에서 codex만 다시 거쳐 올라간다."""
    (folder / reelqueue.HUMAN_HOLD).write_text(json.dumps({"error": verdict.error, "issues": verdict.issues},
                                                          ensure_ascii=False) + "\n", encoding="utf-8")


def _beforeafter_problem(folder: Path) -> str | None:
    """전후 비교 편을 올리면 안 되는 이유. 워터마크가 없다고 확인하지 않은 원본, 다시 만들 구간(render.segments)이 없는
    예전 구성 편(배경음악 편, 2026-12-18 전 맞대기·편집 설명 편 포함)은 올리지 않는다."""
    meta = reelqueue.read_meta(folder) or {}
    if not watermark_free(meta.get("source", "")):
        return "워터마크가 없다고 확인하지 않은 원본이다(devlog/sources.py WATERMARK)"
    if not (meta.get("render") or {}).get("segments"):
        return "예전 구성 편이다(render 구간이 없어 다시 만들 수 없다, devlog.beforeafter로 새로 만든다)"
    return None


def _read(base: Path) -> list[dict]:
    path = base / POSTS
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else []


def _write(base: Path, records: list[dict]) -> None:
    (base / POSTS).write_text(json.dumps(records, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _find(kind: str, today: date, base: Path, last_source: str | None) -> tuple[Path, str] | None:
    if kind == "beforeafter":
        folder = reelqueue.pick(base, last_source)
        return (folder, "reel.mp4") if folder else None
    folder = base / today.isoformat()
    if (folder / "publishing.json").exists():
        print(f"개발 일지 {folder.name}: 사람 확인 필요(publishing.json)", file=sys.stderr)
        return None
    if (folder / "devlog.mp4").exists() and not (folder / "published.json").exists():
        return folder, "devlog.mp4"
    return None


def _move_to_posted(folder: Path, day: date) -> None:
    """게시한 대기열 항목의 published.json에 출처를 먼저 적고 beforeafter/<날짜>/로 옮긴다."""
    meta = json.loads((folder / "meta.json").read_text(encoding="utf-8"))
    marker = folder / "published.json"
    rec = json.loads(marker.read_text(encoding="utf-8"))
    rec.update(date=day.isoformat(), source=meta["source"], short_id=meta["short_id"])
    marker.write_text(json.dumps(rec, ensure_ascii=False) + "\n", encoding="utf-8")
    dest = _dest(folder.parents[1], day)
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(folder), str(dest))


def _marker(path: Path) -> dict:
    try:
        rec = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return rec if isinstance(rec, dict) else {}


def _is_day(name: str) -> bool:
    try:
        date.fromisoformat(name)
    except ValueError:
        return False
    return True


def _post_day(marker: Path) -> str | None:
    """게시 날짜: 읽히는 at이 있으면 한국 시간 날짜, 없으면(손으로 올린 표시) date 값, 그다음 날짜 폴더 이름."""
    rec = _marker(marker)
    try:
        return datetime.fromisoformat(rec["at"]).astimezone(KST).date().isoformat()
    except (KeyError, TypeError, ValueError):
        pass
    if isinstance(rec.get("date"), str) and _is_day(rec["date"]):
        return rec["date"]
    return marker.parent.name if _is_day(marker.parent.name) else None


def _posted_today(base: Path, today: date, records: list[dict], kind: str) -> bool:
    """posts.json이나 그 종류 폴더(개발 일지는 날짜 폴더, 전후 비교는 대기열·게시 폴더)의 published.json·publishing.json에
    오늘 게시가 있는지. 손으로 올린 표시와 결과를 모르는 게시(publishing.json)도 오늘 게시로 센다.
    """
    if any(r["date"] == today.isoformat() and r["kind"] == kind for r in records):
        return True
    markers = []
    for name in ("published.json", "publishing.json"):
        if kind == "devlog":
            markers += [m for m in base.glob(f"*/{name}") if _is_day(m.parent.name)]
        else:
            markers += list((base / reelqueue.QUEUE).glob(f"*/{name}"))
    if kind == "beforeafter":
        markers += list((base / reelqueue.POSTED).glob("*/published.json"))
    return any(_post_day(m) == today.isoformat() for m in markers)


def _link(folder: Path) -> dict:
    meta = reelqueue.read_meta(folder) or {}
    return {k: meta[k] for k in LINK_KEYS if meta.get(k)}


def _dest(base: Path, day: date) -> Path:
    return base / reelqueue.POSTED / day.isoformat()


def _recover(base: Path, records: list[dict]) -> list[dict]:
    """올라갔는데 대기열에 남은 항목(published.json에 media_id)을 기록하고 옮겨 마무리한다."""
    for folder in reelqueue.held(base):
        rec = _marker(folder / "published.json")
        if not rec.get("media_id") or not rec.get("at") or reelqueue.read_meta(folder) is None:
            continue
        day = datetime.fromisoformat(rec["at"]).astimezone(KST).date()
        if _dest(base, day).exists():
            raise FileExistsError(f"{_dest(base, day)} 이미 있다")
        if not any(r["media_id"] == rec["media_id"] for r in records):
            source = json.loads((folder / "meta.json").read_text(encoding="utf-8"))["source"]
            records = records + [{"date": day.isoformat(), "kind": "beforeafter", "media_id": rec["media_id"],
                                  "source": source, **_link(folder)}]
            _write(base, records)
        _move_to_posted(folder, day)
    return records


def run(today: date, base: Path, send: Callable[[Path, str], str | None] = _send, kind: str = "devlog",
        notify: Callable[[str, str], None] = daily._notify,
        review: Callable[[Path, str, str, Path], codexgate.Verdict] | None = None) -> int:
    try:
        records = _recover(base, _read(base))
    except FileExistsError as e:
        print(f"게시 실패: {e}", file=sys.stderr)
        return 1
    if kind == "beforeafter":
        for folder in reelqueue.held(base):
            print(f"대기열 항목 {folder.name}: 사람 확인 필요", file=sys.stderr)
        for folder in reelqueue.repeats(base):
            print(f"대기열 항목 {folder.name}: 같은 원본을 이미 올려 건너뜀(원본당 1편)")
    if _posted_today(base, today, records, kind):
        print(f"{today} {kind} 이미 게시함")
        return 0
    last_source = next((r["source"] for r in reversed(records) if r["kind"] == "beforeafter"), None)
    found = _find(kind, today, base, last_source)
    if not found:
        print(f"{today} 올릴 {kind}이 없다")
        return 0
    folder, video = found
    if kind == "beforeafter" and _dest(base, today).exists():
        print(f"게시 실패: {_dest(base, today)} 이미 있다", file=sys.stderr)
        return 1
    if kind == "beforeafter" and reelqueue.read_meta(folder)["source"].startswith(reelqueue.VAR):
        if problem := variantqueue.gate_problem(folder):  # 게시 직전 재확인(설계 commerce-3a-posting 4.3)
            dest = reelqueue.reject(folder)
            print(f"게시 막음: {folder.name}: {problem}. {dest}로 옮김", file=sys.stderr)
            notify("CutPick 3A: 게시 직전 재확인 실패", f"{folder.name}: {problem}. queue/failed/로 옮겼다")
            return 1
    if kind == "beforeafter" and codexgate.kind_of(folder, kind) == "beforeafter":
        if problem := _beforeafter_problem(folder):
            dest = reelqueue.reject(folder)
            print(f"게시 막음: {folder.name}: {problem}. {dest}로 옮김", file=sys.stderr)
            notify("CutPick: 전후 비교 게시 막음", f"{folder.name}: {problem}. queue/failed/로 옮겼다")
            return 1
    try:
        verdict = (review or _review)(folder, video, kind, base)
    except Exception as e:  # 예상하지 못한 오류(meta 깨짐 등)도 올리지 않는다(fail closed)
        verdict = codexgate.Verdict(False, [], f"교차검증 중 예외: {type(e).__name__}: {e}")
    if not verdict.passed:  # codex 교차검증 실패·실행 불가면 올리지 않는다(fail closed)
        why = verdict.error or "; ".join(verdict.issues[:5]) or "통과하지 못했다"
        if verdict.needs_human:
            why += ": " + "; ".join(verdict.issues[:3])
            if kind == "beforeafter":
                _hold_for_human(folder, verdict)
                where = f"대기열에 보류({reelqueue.HUMAN_HOLD}, 괜찮으면 지우고 {reelqueue.HUMAN_OK})"
            else:
                where = "폴더는 그대로"
        else:
            where = f"{reelqueue.reject(folder)}로 옮김" if kind == "beforeafter" else "폴더는 그대로"
        print(f"게시 막음(교차검증): {folder.name}: {why}. {where}", file=sys.stderr)
        title = "CutPick: 사람 확인 필요(codex 통과, Gemini 불합격)" if verdict.needs_human else "CutPick: 게시 전 교차검증 실패"
        notify(title, f"{folder.name}: {why[:500]}. {where}. 기록 out/{codexgate.LOG}")
        return 1
    try:
        media_id = send(folder, video)
    except (PublishError, httpx.HTTPError) as e:
        print(f"게시 실패: {e}", file=sys.stderr)
        if (folder / "publishing.json").exists():
            print(f"{folder.name}: 게시 결과를 알 수 없다, 사람 확인 필요", file=sys.stderr)
        elif kind == "beforeafter" and reelqueue.fail(folder):
            print(f"대기열 항목 {folder.name}: {reelqueue.MAX_FAILURES}번 실패해 failed로 옮김", file=sys.stderr)
        return 1
    if media_id is None:  # 이미 올라간 폴더
        print(f"{folder.name} 이미 게시됨")
        return 0
    source = reelqueue.read_meta(folder)["source"] if kind == "beforeafter" else None
    link = _link(folder) if kind == "beforeafter" else {}
    _write(base, records + [{"date": today.isoformat(), "kind": kind, "media_id": media_id, "source": source, **link}])
    if kind == "beforeafter":
        _move_to_posted(folder, today)
    print(f"{today} 게시함({kind}): {media_id}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="개발 일지(19:00)나 전후 비교 릴스(12:00)를 인스타그램에 게시한다")
    parser.add_argument("--kind", choices=["devlog", "beforeafter"], default="devlog")
    parser.add_argument("--date", type=date.fromisoformat, default=datetime.now(KST).date())
    args = parser.parse_args(argv)
    base = ROOT / "devlog" / "out"
    if args.kind == "devlog":
        daily.run(args.date, base)  # 그날 일지를 먼저 만든다(이미 게시한 날·커밋 없는 날은 건너뜀)
    return run(args.date, base, kind=args.kind)


if __name__ == "__main__":
    raise SystemExit(main())
