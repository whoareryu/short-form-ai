"""설명 릴스 검사: 음성과 자막·훅이 맞는지, 길이가 20초 이하인지 기계로 판정한다(devlog/explainer).

사진 홍보 영상 검사(promo_check)와 같은 받아쓰기(faster-whisper CPU int8)·음성 구간(Silero VAD)·글자 비교 함수와
같은 기준값(promo_check.THRESHOLDS)을 쓴다. 설명 릴스는 render.promo 구성표가 아니라 meta.json의 시간표(문장마다
음성 시작·자막이 뜨는 초)로 비교한다. 지표 이름은 promo_check와 같다:
- line_match: 문장별 CER 최대(자막 글 = 정답, 브랜드는 한글로 들려도 같은 것으로 본다)
- hook_voiced: 첫 음성이 hook_start 안에 시작하고 그 앞부분이 훅 문구와 맞는가. 설명 릴스는 더 엄격하게 첫 음성이
  hook_first(1초) 안에 시작해야 한다(사용자 지시: 첫 1초에 훅)
- max_gap, sync_offset, cta_brand, total_seconds
cut_beat_offset은 배경음악이 없어(2026-12-17 사용자 결정) 잴 박자가 없다. 통과로 세지 않고 not_applicable에 적는다.

    worker/.venv/bin/python -m harness.checks.explainer_check <reel.mp4> <meta.json> [--voice voice.wav] [--json OUT]
"""

import argparse
import json
import sys
from pathlib import Path

from harness.checks.promo_check import (DEFAULT_BRAND, DEFAULT_MODEL, THRESHOLDS, Span, Word, _metric, _norm_word, _r,
                                        align, norm, prefix_match, probe_seconds, refine, silero_speech,
                                        whisper_transcriber)

EXTRA = {"hook_first": 1.0}  # 설명 릴스만의 더 엄격한 기준(첫 음성 시작 초)


def evaluate(meta: dict, words: list[Word], total: float, speech: list[Span] | None = None,
             thresholds: dict = THRESHOLDS, brand: str = DEFAULT_BRAND) -> dict:
    t = THRESHOLDS | EXTRA | thresholds
    b = norm(brand)
    lines = meta["timeline"]["lines"]
    words = sorted(words, key=lambda w: w.start)
    chars = [(c, k) for k, w in enumerate(words) for c in _norm_word(w.text, b)]
    hyp = "".join(c for c, _ in chars)

    first = refine(words[0].start, words[0].end, speech)[0] if words else None
    hook_cer, used = prefix_match(norm(meta["hook"]), hyp) if hyp else (1.0, 0)
    hook_ok = (first is not None and first <= min(t["hook_start"], t["hook_first"]) and hook_cer <= t["hook_cer"])
    hook = _metric(hook_ok, ok=hook_ok, first_voice_start=_r(first), hook_cer=_r(hook_cer), heard=hyp[:used],
                   hook=meta["hook"], hook_start_threshold=min(t["hook_start"], t["hook_first"]),
                   hook_cer_threshold=t["hook_cer"])

    refs = [norm(line["text"]) for line in lines]
    owner = [n for n, r in enumerate(refs) for _ in r]
    joined = "".join(refs)
    rows = [{"edits": 0, "hyp": []} for _ in refs]
    current = 0
    for ri, hj in align(joined, hyp):
        if ri is not None:
            current = owner[ri]
        if hj is not None:
            rows[current]["hyp"].append(hj)
        if ri is None or hj is None or joined[ri] != hyp[hj]:
            rows[current]["edits"] += 1

    prev_end, line_rows, sync_rows = None, [], []
    for line, row, ref in zip(lines, rows, refs):
        start = end = None
        if row["hyp"]:
            start, end = words[chars[row["hyp"][0]][1]].start, words[chars[row["hyp"][-1]][1]].end
            word_end = end
            start, end = refine(start, end, speech, prev_end)
            prev_end = word_end
        cer = row["edits"] / max(len(ref), 1)
        line_rows.append({"index": line["index"], "text": line["text"],
                          "heard": "".join(hyp[j] for j in row["hyp"]), "cer": _r(cer)})
        offset = None if start is None else abs(start - line["shown_from"])
        sync_rows.append({"index": line["index"], "text": line["text"], "shown_at": line["shown_from"],
                          "voice_start": _r(start), "voice_end": _r(end), "offset": _r(offset)})

    cers = [r["cer"] for r in line_rows]
    offsets = [r["offset"] for r in sync_rows]
    spans = [(w.start, w.end) for w in words]
    if speech is not None:
        spans = [s for s in speech if any(s[1] > w.start - 0.3 and s[0] < w.end + 0.3 for w in words)] or spans
    spans.sort()
    gaps = [(spans[k + 1][0] - max(e for _, e in spans[:k + 1]), max(e for _, e in spans[:k + 1]), spans[k + 1][0])
            for k in range(len(spans) - 1)]
    worst = max(gaps, default=(0.0, None, None))
    tail = line_rows[-1]["heard"] if line_rows else ""
    metrics = {
        "line_match": _metric(max(cers) if cers else None, t["line_match"], lines=line_rows),
        "hook_voiced": hook,
        "max_gap": _metric(_r(max(worst[0], 0.0)) if words else None, t["max_gap"], between=[_r(worst[1]), _r(worst[2])]),
        "sync_offset": _metric(None if None in offsets or not offsets else max(offsets), t["sync_offset"],
                               lines=sync_rows),
        "cta_brand": _metric(b in tail, ok=b in tail, brand=brand, heard=tail),
        "total_seconds": _metric(_r(total), t["total_seconds"]),
    }
    failed = [name for name, m in metrics.items() if not m["passed"]]
    return {"passed": not failed, "failed": failed, "thresholds": t, "metrics": metrics,
            "not_applicable": {"cut_beat_offset": "배경음악이 없어 잴 박자가 없다(2026-12-17 사용자 결정)"},
            "words": [{"start": _r(w.start), "end": _r(w.end), "text": w.text} for w in words]}


def main(argv: list[str] | None = None, transcriber=None, speech_finder=silero_speech) -> int:
    p = argparse.ArgumentParser(description="설명 릴스 음성·자막 판정(실패가 있으면 종료 코드 1)")
    p.add_argument("video", type=Path)
    p.add_argument("meta", type=Path)
    p.add_argument("--voice", type=Path, help="음성만 트랙(없으면 영상 소리)")
    p.add_argument("--json", type=Path)
    p.add_argument("--model", type=Path, default=DEFAULT_MODEL)
    args = p.parse_args(argv)
    meta = json.loads(args.meta.read_text(encoding="utf-8"))
    audio = args.voice or args.video
    transcribe = transcriber or whisper_transcriber(args.model)
    speech = speech_finder(audio) if speech_finder else None
    result = {"video": str(args.video), "audio": "voice" if args.voice else "mix"} | evaluate(
        meta, transcribe(audio), probe_seconds(args.video), speech)
    text = json.dumps(result, ensure_ascii=False, indent=2)
    if args.json:
        args.json.write_text(text + "\n", encoding="utf-8")
    for name, m in result["metrics"].items():
        print(f"{'통과' if m['passed'] else '실패'}  {name} = {m['value']}")
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
