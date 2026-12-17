"""analyze 처리기: 원본을 받아쓰고 무음 구간에서 지어낸 문장을 거른다. 결과는 analysis/stt.json에도 올린다.

같은 원본·받아쓰기 모델·코드면 작업자 로컬 분석 캐시(runner/analysis_cache.py)의 stt.json을 다시 쓴다.
결과는 적중이든 아니든 stt.json 내용에서 만든다.
"""

import json
import subprocess
import tempfile
from dataclasses import asdict, replace
from pathlib import Path

from media.probe import SOURCE_INPUT, silences
from runner.analysis_cache import cached, code_id
from runner.io import download_source, put_artifact
from runner.jobs import Context, Job
from stt.whisper import Transcriber, default_transcriber, drop_hallucinations

STT_ARTIFACT = "analysis/stt.json"
# 받아쓰기 결과에 영향을 주는 코드. 바뀌면 분석 캐시가 무효가 된다
STT_CODE = ("stt/whisper.py", "stt/faster.py", "media/probe.py", "runner/handlers/analyze.py")


def _extract_wav(src: Path, wav: Path) -> Path:
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-threads", "4", *SOURCE_INPUT, "-i", str(src), "-vn", "-ac", "1",
                    "-ar", "16000", str(wav)], check=True, capture_output=True)
    return wav


def _transcribe(src: Path, work: Path, transcribe: Transcriber) -> dict[str, bytes]:
    segs = drop_hallucinations(transcribe(_extract_wav(src, work / "audio.wav")), silences(src))
    segs = [replace(s, segment_id=f"s{i}") for i, s in enumerate(segs)]
    doc = json.dumps({"segments": [asdict(s) for s in segs]}, ensure_ascii=False)
    return {STT_ARTIFACT: doc.encode("utf-8")}


def handle_analyze(job: Job, ctx: Context, *, transcribe: Transcriber | None = None) -> dict:
    if job.payload.get("media_kind") == "silent":
        return {"transcript": []}
    transcribe = transcribe or default_transcriber()

    def version() -> str | None:  # 가짜 받아쓰기(테스트)는 cache_id가 없어 캐시를 쓰지 않는다
        model_id = getattr(transcribe, "cache_id", None)
        return f"{model_id}:{code_id(*STT_CODE)}" if model_id else None

    with tempfile.TemporaryDirectory(prefix="cutpick-analyze-") as tmp:
        work = Path(tmp)
        src = download_source(ctx, work / "source")
        data = cached("stt", src, version, lambda: _transcribe(src, work, transcribe))[STT_ARTIFACT]
        stt = work / "stt.json"
        stt.write_bytes(data)
        put_artifact(ctx, STT_ARTIFACT, stt, "application/json")
    return {"transcript": [{k: s[k] for k in ("segment_id", "start", "end", "text")}
                           for s in json.loads(data)["segments"]]}
