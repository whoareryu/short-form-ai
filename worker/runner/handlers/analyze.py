"""analyze 처리기: 원본을 받아쓰고 무음 구간에서 지어낸 문장을 거른다. 결과는 analysis/stt.json에도 올린다."""

import json
import subprocess
import tempfile
from dataclasses import asdict, replace
from pathlib import Path

from media.probe import SOURCE_INPUT, silences
from runner.io import download_source, put_artifact
from runner.jobs import Context, Job
from stt.whisper import Transcriber, default_transcriber, drop_hallucinations


def _extract_wav(src: Path, wav: Path) -> Path:
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-threads", "4", *SOURCE_INPUT, "-i", str(src), "-vn", "-ac", "1",
                    "-ar", "16000", str(wav)], check=True, capture_output=True)
    return wav


def handle_analyze(job: Job, ctx: Context, *, transcribe: Transcriber | None = None) -> dict:
    if job.payload.get("media_kind") == "silent":
        return {"transcript": []}
    transcribe = transcribe or default_transcriber()
    with tempfile.TemporaryDirectory(prefix="cutpick-analyze-") as tmp:
        work = Path(tmp)
        src = download_source(ctx, work / "source")
        segs = drop_hallucinations(transcribe(_extract_wav(src, work / "audio.wav")), silences(src))
        segs = [replace(s, segment_id=f"s{i}") for i, s in enumerate(segs)]
        stt = work / "stt.json"
        stt.write_text(json.dumps({"segments": [asdict(s) for s in segs]}, ensure_ascii=False), encoding="utf-8")
        put_artifact(ctx, "analysis/stt.json", stt, "application/json")
    return {"transcript": [{"segment_id": s.segment_id, "start": s.start, "end": s.end, "text": s.text}
                           for s in segs]}
