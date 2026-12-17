"""영상 폴더로 평가 라벨 초안(AI 1차 라벨, 정답 아님)을 만든다. 사람은 검수 화면(review)에서 고치고 저장한다.

    worker/.venv/bin/python -m harness.tools.evalkit.draft <영상 폴더> <분석 폴더> <라벨 폴더> [--force]

- 영상 폴더의 영상(<클립>.mp4 등)마다 작업자 분석(preprocess: 얼굴 트랙·인물, analyze: 받아쓰기)을 로컬에서 돌려
  <분석 폴더>/<클립>/artifacts/analysis/에 둔다. 같은 원본이면 작업자 분석 캐시(worker/runner/analysis_cache.py)를 다시 쓴다.
  <분석 폴더>/<클립>/의 이전 초안 기록(draft.json)이나 runner.local 산출물(report.json)의 원본 sha256이 지금 영상과 같을
  때만 분석을 다시 돌리지 않는다. draft.json이 다르면 다시 분석하고, report.json의 원본이 다르면(또는 원본 파일이 없으면)
  숏폼 산출물이 다른 영상의 것이라 오류로 멈춘다. 이름(stem)이 같은 영상이 둘이면 오류로 멈춘다.
- LLM 단계(plan)는 돌리지 않는다(비용). 숏폼 구간 후보(split)는 runner.local로 만든 report.json이 있을 때만 들어간다.
- 라벨은 candidates.candidate 그대로(절·얼굴 프레임·문장마다 "reviewed": false)에 원본 파일 이름 "video"를 더한다.
- GPU를 쓰므로 작업자·studio와 같은 GPU 잠금(gpu_lock_wait, 30분 안에 못 잡으면 포기) 안에서 분석한다.
- 로컬 폴더만 읽고 쓴다. 고객 영상은 학습·평가 사용에 동의한 것만 넣는다. 라벨과 영상은 git에 넣지 않는다.
"""

import argparse
import json
import sys
from collections.abc import Callable
from pathlib import Path

from harness.tools.evalkit.candidates import _json, candidate  # metrics를 거쳐 worker를 sys.path에 넣는다
from runner.analysis_cache import file_sha256  # noqa: E402

VIDEO_EXT = {".mp4", ".mov", ".mkv", ".webm", ".m4v"}
DRAFT = "draft.json"  # 분석을 마쳤다는 기록(원본 경로·sha256, media_kind)


class Mismatch(Exception):
    pass


def analyzed(out: Path, sha: str) -> bool:
    """out의 분석이 sha 원본의 것이면 True. runner.local 산출물이 다른 원본의 것이면 Mismatch."""
    if (_json(out / DRAFT) or {}).get("sha256") == sha:
        return True
    report = _json(out / "report.json")
    if report is None:
        return False
    src = Path(report.get("video") or "")
    if report.get("video") and src.is_file() and file_sha256(src) == sha:
        return True
    raise Mismatch(f"{out / 'report.json'}의 원본({report.get('video')})이 지금 영상과 다르다(없거나 내용이 다름). "
                   "runner.local을 다시 돌리거나 그 산출물 폴더를 치운다")


def analyze(video: Path, out: Path, sha: str) -> None:
    """runner.local처럼 처리기를 로컬 파일 URL로 부른다(preprocess → analyze)."""
    from runner.gpu_lock import gpu_lock_wait
    from runner.handlers.analyze import handle_analyze
    from runner.handlers.preprocess import handle_preprocess
    from runner.jobs import Context, Job

    artifacts = out / "artifacts"
    artifacts.mkdir(parents=True, exist_ok=True)

    def urls(put: list[str], get: list[str]) -> dict:
        return {"put": {n: (artifacts / n).as_uri() for n in put}, "get": {n: (artifacts / n).as_uri() for n in get}}

    def stage(kind: str, payload: dict, handler) -> dict:
        job = Job(job_id=f"draft-{kind}", project_id="draft", kind=kind, attempt=1, payload=payload,
                  source_url=video.resolve().as_uri())
        return handler(job, Context(job=job, artifact_urls=urls))

    with gpu_lock_wait():
        media_kind = stage("preprocess", {}, handle_preprocess)["media_kind"]
        stage("analyze", {"media_kind": media_kind}, handle_analyze)
    (out / DRAFT).write_text(json.dumps({"video": str(video.resolve()), "sha256": sha, "media_kind": media_kind}),
                             encoding="utf-8")


def main(argv: list[str] | None = None, run: Callable[[Path, Path, str], None] = analyze) -> int:
    ap = argparse.ArgumentParser(prog="python -m harness.tools.evalkit.draft",
                                 description="영상 폴더로 평가 라벨 초안(reviewed: false)을 만든다.")
    ap.add_argument("videos", type=Path, help="영상 폴더(<클립>.mp4 등, 동의받은 영상만)")
    ap.add_argument("outputs", type=Path, help="분석 폴더(<클립>/artifacts/analysis/에 쓴다, evaluate의 산출물 폴더)")
    ap.add_argument("labels", type=Path, help="라벨 폴더(<클립>.json을 쓴다)")
    ap.add_argument("--force", action="store_true", help="있는 라벨도 덮어쓴다(검수한 것도 사라진다)")
    args = ap.parse_args(argv)
    args.labels.mkdir(parents=True, exist_ok=True)
    videos = sorted(p for p in args.videos.iterdir() if p.is_file() and p.suffix.lower() in VIDEO_EXT)
    if not videos:
        print(f"영상이 없다: {args.videos}", file=sys.stderr)
        return 2
    stems = [v.stem for v in videos]
    if dup := sorted({s for s in stems if stems.count(s) > 1}):
        print(f"이름이 같은 영상이 여럿이다(클립 id가 겹친다): {', '.join(dup)}", file=sys.stderr)
        return 2
    for video in videos:
        path = args.labels / f"{video.stem}.json"
        if path.exists() and not args.force:
            print(f"건너뜀(있음): {path}")
            continue
        out = args.outputs / video.stem
        sha = file_sha256(video)
        try:
            done = analyzed(out, sha)
        except Mismatch as e:
            print(f"오류: {e}", file=sys.stderr)
            return 2
        if not done:
            print(f"분석: {video.name}")
            run(video, out, sha)
        label = {"video": video.name, **candidate(out, video)}
        path.write_text(json.dumps(label, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"초안: {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
