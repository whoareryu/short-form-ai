"""로컬 영상 하나로 숏츠를 뽑는다: python -m runner.local <영상> --out <폴더>.

백엔드 없이 처리기를 preprocess -> analyze -> plan -> render 순서로 실제로 돌린다. 자막 검토는 건너뛴다(받아쓴 그대로).
산출물은 out/artifacts/(숏폼별 EDL은 artifacts/edl/<short_id>.json), 숏츠는 out/shorts/*.mp4, 요약은 out/report.json이다.
"""

import argparse
import json
import shutil
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from llm.claude_cli import Runner
from runner.handlers.analyze import handle_analyze
from runner.handlers.plan import handle_plan
from runner.handlers.preprocess import handle_preprocess
from runner.handlers.render import handle_render
from runner.jobs import Context, Job
from stt.whisper import Transcriber

PROJECT_ID = "local"


def run_local(video: Path, out_dir: Path, *, transcribe: Transcriber | None = None, llm_run: Runner | None = None,
              channel_name: str | None = None, video_url: str | None = None) -> list[Path]:
    video, out_dir = video.resolve(), out_dir.resolve()
    if not video.is_file():
        raise FileNotFoundError(f"영상이 없다: {video}")
    artifacts = out_dir / "artifacts"
    shutil.rmtree(out_dir / "shorts", ignore_errors=True)  # 이전 실행의 숏츠가 섞이지 않게
    artifacts.mkdir(parents=True, exist_ok=True)

    def urls(put: list[str], get: list[str]) -> dict:
        return {"put": {n: (artifacts / n).as_uri() for n in put}, "get": {n: (artifacts / n).as_uri() for n in get}}

    timings: dict[str, float] = {}

    def stage(kind: str, payload: dict[str, Any], handler: Callable[[Job, Context], dict]) -> dict:
        job = Job(job_id=f"local-{kind}", project_id=PROJECT_ID, kind=kind, attempt=1, payload=payload,
                  source_url=video.as_uri())
        started = time.monotonic()
        result = handler(job, Context(job=job, artifact_urls=urls))
        timings[kind] = round(time.monotonic() - started, 2)
        return result

    media_kind = stage("preprocess", {}, handle_preprocess)["media_kind"]
    transcript = stage("analyze", {"media_kind": media_kind},
                       lambda j, c: handle_analyze(j, c, transcribe=transcribe))["transcript"]
    plan = stage("plan", {"media_kind": media_kind, "transcript": transcript,
                          "end_card": {"channel_name": channel_name, "video_url": video_url}},
                 lambda j, c: handle_plan(j, c, run=llm_run or subprocess.run))
    rendered = stage("render", {"shorts": plan["shorts"]}, handle_render)

    shorts_dir = out_dir / "shorts"
    shorts_dir.mkdir(parents=True, exist_ok=True)
    edl_dir = artifacts / "edl"  # 품질 검토용(로컬에서만): 숏폼마다 render에 넘긴 EDL
    shutil.rmtree(edl_dir, ignore_errors=True)
    edl_dir.mkdir()
    outputs = []
    report_shorts = []
    for short in plan["shorts"]:
        name = next(o["output_name"] for o in rendered["outputs"] if o["short_id"] == short["short_id"])
        outputs.append(artifacts / name)
        shutil.copyfile(artifacts / name, shorts_dir / Path(name).name)
        (edl_dir / f"{short['short_id']}.json").write_text(
            json.dumps(short["edl"], ensure_ascii=False, indent=2), encoding="utf-8")
        report_shorts.append({"short_id": short["short_id"], "file": f"shorts/{Path(name).name}",
                              "title": short["title"], "style": short["style"],
                              "hook_title": short["edl"]["hook_title"],
                              "start": short["start"], "end": short["end"],
                              "subtitle_count": len(short["edl"]["subtitles"])})
    (out_dir / "report.json").write_text(
        json.dumps({"video": str(video), "media_kind": media_kind, "shorts": report_shorts,
                    "stage_seconds": timings}, ensure_ascii=False, indent=2), encoding="utf-8")
    return [shorts_dir / Path(p).name for p in outputs]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m runner.local", description="로컬 영상 하나로 숏츠를 뽑는다(백엔드 없이 처리기를 차례로 실행).",
        epilog="LLM 단계는 기본으로 내 Claude 로그인을 쓴다(비용 없음). 유료 API 키는 CUTPICK_LLM_AUTH=api_key. 맥북 부담을 줄이려면 전체를 낮은 우선순위로 띄운다: nice -n 10 python -m runner.local 영상.mp4 --out out/")
    parser.add_argument("video", type=Path, help="원본 영상 파일")
    parser.add_argument("--out", type=Path, required=True, help="결과 폴더(shorts/, report.json, artifacts/)")
    parser.add_argument("--channel", help="마지막 안내 화면의 채널 이름(30자 이하)")
    parser.add_argument("--url", help="마지막 안내 화면의 영상 링크(http://, https://, 200자 이하)")
    args = parser.parse_args(argv)
    try:
        outputs = run_local(args.video, args.out, channel_name=args.channel, video_url=args.url)
    except FileNotFoundError as e:
        print(e, file=sys.stderr)
        return 2
    for path in outputs:
        print(path)
    print(f"report: {args.out / 'report.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
