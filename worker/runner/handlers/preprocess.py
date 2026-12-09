"""preprocess 처리기: 원본에 말소리가 있는지 판정한다. 인물 찾기는 아직 하지 않는다(persons는 빈 목록)."""

import tempfile
from pathlib import Path

from media.probe import probe, silences
from runner.io import download_source
from runner.jobs import Context, Job

SPEECH_MIN_RATIO = 0.2  # 말소리(무음이 아닌 구간) 비율이 이 값 이상이면 speech


def handle_preprocess(job: Job, ctx: Context) -> dict:
    with tempfile.TemporaryDirectory(prefix="cutpick-pre-") as tmp:
        src = download_source(ctx, Path(tmp) / "source")
        info = probe(src)
        if not info.has_audio or info.duration <= 0:
            return {"media_kind": "silent", "persons": []}
        silent = sum(end - start for start, end in silences(src))
        ratio = 1 - silent / info.duration
    return {"media_kind": "speech" if ratio >= SPEECH_MIN_RATIO else "silent", "persons": []}
