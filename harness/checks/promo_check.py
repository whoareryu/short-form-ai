"""홍보 영상 검사: 사진 홍보 영상이 홍보 역할을 하는지 기계로 판정한다.

영상 소리를 받아써(faster-whisper, CPU int8) 장면 구성표와 비교하고 지표와 통과 여부를 JSON으로 낸다.
하나라도 실패(재지 못한 것 포함)하면 종료 코드 1이다. 저장소 루트에서 작업자 venv로 실행한다.

    worker/.venv/bin/python -m harness.checks.promo_check <reel.mp4> <storyboard.json|meta.json> \
        [--voice VOICE.wav] [--json OUT] [--brand CutPick] [--model DIR] [--music-dir DIR] [--threshold 이름=값 ...]

--voice는 렌더가 섞기 전 AI 음성만 남긴 트랙(promo_render voice_track)이다. 주면 받아쓰기·음성 구간을 배경음악 없이
그 트랙에서 재고, 없으면 영상의 섞인 소리에서 잰다. 결과 "audio"에 어느 쪽인지("voice"|"mix") 적는다.

자막 시각과 장면 전환은 worker의 render.promo(narration_plan, promo_overlays, _lengths) 규칙을 import해 다시 계산한다.
worker 코드는 고치지 않는다.
"""

import argparse
import json
import statistics
import subprocess
import sys
import tempfile
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
WORKER = ROOT / "worker"
if str(WORKER) not in sys.path:
    sys.path.insert(0, str(WORKER))

from render.music import MUSIC_DIR, track_for  # noqa: E402
from render.promo import _end_card_seconds, _lengths, narration_plan, promo_overlays  # noqa: E402
from render.reelstyle import caption_cues  # noqa: E402

# 모델·곡은 git이 무시해 작업 트리에 없다. 본 저장소 사본을 기본으로 쓴다(인자로 바꾼다)
MAIN_WORKER = Path("/home/whoareryu/projects/short-form/worker")
DEFAULT_MODEL = MAIN_WORKER / "assets" / "models" / "faster-whisper" / "large-v3-turbo"
DEFAULT_BRAND = "CutPick"
BRAND_ALIASES = ("컷픽",)  # 받아쓰기가 브랜드를 한글로 적는 경우

# 통과 기준. 여기 한곳에만 두고 --threshold 이름=값으로 덮어쓴다. 지표 이름은 설계 문서가 통과 조건으로 쓴다.
THRESHOLDS = {
    "line_match": 0.15,  # 문장별 문자 오류율(CER) 최대
    "hook_cer": 0.25,  # 훅 문구와 첫 음성의 CER
    "hook_start": 2.0,  # 첫 음성이 이 초 안에 시작해야 한다
    "max_gap": 0.8,  # 음성 사이 최대 공백(초)
    "sync_offset": 0.3,  # 문장 음성 시작과 그 자막이 뜨는 시각 차이(초)
    "total_seconds": 20.0,  # 영상 길이(초)
    "cut_beat_offset": 0.12,  # 장면 전환과 가장 가까운 박자 차이의 중앙값(초)
}

SR = 22050  # 박자 분석 표본율
HOP, NFFT = 512, 2048
BPM_RANGE = (60.0, 180.0)
TEMPO_PRIOR = 120.0


@dataclass(frozen=True)
class Word:
    start: float
    end: float
    text: str


Transcriber = Callable[[Path], list[Word]]
Span = tuple[float, float]
SpeechFinder = Callable[[Path], list[Span]]
SNAP = 0.3  # 받아쓴 단어 구간에서 이만큼 밖까지의 음성 구간을 그 단어의 소리로 본다


def whisper_transcriber(model: Path) -> Transcriber:
    """faster-whisper CPU int8. GPU를 쓰지 않는다. 단어 시각을 켜고 VAD로 무음 구간을 거른다."""

    def transcribe(video: Path) -> list[Word]:
        from faster_whisper import WhisperModel

        m = WhisperModel(str(model), device="cpu", compute_type="int8")
        segments, _ = m.transcribe(str(video), language="ko", word_timestamps=True,
                                   condition_on_previous_text=False, vad_filter=True)
        return [Word(float(w.start), float(w.end), w.word.strip()) for s in segments for w in (s.words or [])
                if w.word.strip()]

    return transcribe


def silero_speech(video: Path) -> list[Span]:
    """Silero VAD(faster-whisper 내장, CPU)로 음성 구간. whisper 단어 시각은 무음 쪽으로 늘어나 시작·공백을 잴 때
    이 구간으로 바로잡는다. 덧대기는 0, 150ms 미만 무음은 잇고 250ms 미만 소리는 버린다(곡 도입부 오검출)."""
    from faster_whisper.audio import decode_audio
    from faster_whisper.vad import VadOptions, get_speech_timestamps

    opts = VadOptions(speech_pad_ms=0, min_silence_duration_ms=150, min_speech_duration_ms=250)
    return [(t["start"] / 16000, t["end"] / 16000) for t in get_speech_timestamps(decode_audio(str(video)), opts)]


def refine(start: float, end: float, speech: list[Span] | None, prev_end: float | None = None) -> Span:
    """받아쓴 구간과 겹치는 음성 구간이 있으면 그 시작·끝으로 바꾼다. 없거나 음성 구간을 안 쓰면 그대로.
    앞 문장이 있을 때(prev_end, 앞 문장의 받아쓴 끝 시각): prev_end 전에 시작해 이 문장 단어 시작 + SNAP 너머까지
    이어진 구간(VAD가 두 문장을 합침)이 있으면 받아쓴 단어 시각을, 아니면 prev_end 뒤에 시작하는 첫 구간을 쓴다
    (앞 문장 구간이 SNAP 안에 닿아도 그 구간은 앞 문장 것이다)."""
    hits = [r for r in speech or [] if r[1] > start - SNAP and r[0] < end + SNAP]
    if prev_end is None:
        return (min(r[0] for r in hits), max(r[1] for r in hits)) if hits else (start, end)
    if any(r[0] < prev_end and r[1] > start + SNAP for r in hits):
        return start, end
    own = [r for r in hits if r[0] >= prev_end]
    return (min(r[0] for r in own), max(r[1] for r in own)) if own else (start, end)


def norm(text: str) -> str:
    """CER 비교용: 소문자, 글자·숫자만 남긴다(공백·문장부호·기호 제외)."""
    return "".join(c for c in unicodedata.normalize("NFC", text).lower() if unicodedata.category(c)[0] in "LN")


def _norm_word(text: str, brand: str) -> str:
    t = norm(text)
    for alias in BRAND_ALIASES:
        t = t.replace(norm(alias), brand)
    return t


def _dp(ref: str, hyp: str) -> list[list[int]]:
    d = [[0] * (len(hyp) + 1) for _ in range(len(ref) + 1)]
    for i in range(len(ref) + 1):
        d[i][0] = i
    for j in range(len(hyp) + 1):
        d[0][j] = j
    for i in range(1, len(ref) + 1):
        for j in range(1, len(hyp) + 1):
            d[i][j] = min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + (ref[i - 1] != hyp[j - 1]))
    return d


def align(ref: str, hyp: str) -> list[tuple[int | None, int | None]]:
    """레벤슈타인 정렬. (ref 위치, hyp 위치) 쌍 목록, 없는 쪽은 None."""
    d = _dp(ref, hyp)
    i, j, pairs = len(ref), len(hyp), []
    while i or j:
        if i and j and d[i][j] == d[i - 1][j - 1] + (ref[i - 1] != hyp[j - 1]):
            pairs.append((i - 1, j - 1))
            i, j = i - 1, j - 1
        elif i and d[i][j] == d[i - 1][j] + 1:
            pairs.append((i - 1, None))
            i -= 1
        else:
            pairs.append((None, j - 1))
            j -= 1
    return pairs[::-1]


def prefix_match(ref: str, hyp: str) -> tuple[float, int]:
    """ref를 hyp 앞부분에 맞춘다(hyp 뒤쪽은 공짜). (CER, 쓴 hyp 글자 수)."""
    if not ref:
        return 1.0, 0
    last = _dp(ref, hyp)[len(ref)]
    used = min(range(len(last)), key=lambda j: (last[j], j))
    return last[used] / len(ref), used


def cer(ref: str, hyp: str) -> float:
    return _dp(ref, hyp)[len(ref)][len(hyp)] / max(len(ref), 1)


def _metric(value, threshold=None, ok: bool | None = None, **extra) -> dict:
    if ok is None:
        ok = value is not None and value <= threshold
    out = {"value": value, "passed": bool(ok)}
    if threshold is not None:
        out["threshold"] = threshold
    return out | extra


def _r(x: float | None) -> float | None:
    return None if x is None else round(x, 3)


def shown_times(storyboard: dict, voice_seconds: Callable[[str], float]) -> tuple[list[float], list[list[tuple]]]:
    """promo_overlays로 문장별 자막이 뜨는 초와 조각(글, 뜨는 초) 목록을 다시 계산한다. 훅 문구는 훅 띠가 뜨는 때,
    끝 카드 문장은 끝 카드가 뜨는 때."""
    with tempfile.TemporaryDirectory() as tmp:
        overlays = promo_overlays(storyboard, Path(tmp), voice_seconds)
    by_name = {png.stem: (start, end) for png, start, end in overlays}
    scenes = [i for i, s in enumerate(storyboard["scenes"]) if s["caption"].strip()]
    plan = narration_plan(storyboard)
    shown, cues = [by_name["hook"][0]], [[(plan[0][0], by_name["hook"][0])]]  # narration_plan 첫 항목은 훅 문구
    for i, (text, _, voice_start, _) in zip(scenes, plan[1:]):
        pieces = caption_cues(text, voice_start, voice_start + voice_seconds(text))  # render.promo와 같은 한 줄 조각
        times = [by_name[f"caption-{i}-{k}"][0] for k in range(len(pieces))]
        cues.append([(p.text, t) for p, t in zip(pieces, times)])
        shown.append(times[0])
    end_text = plan[-1][0]
    shown.append(by_name["end"][0])
    cues.append([(end_text, by_name["end"][0])])
    return shown, cues


def cut_times(storyboard: dict) -> list[float]:
    """장면 전환(xfade 시작)과 끝 카드가 뜨는 초. render.promo와 같은 계산이다."""
    lengths = _lengths(storyboard)
    cuts, at = [], 0.0
    for length in lengths[:-1]:
        at += length
        cuts.append(at)
    cuts.append(sum(lengths) - _end_card_seconds(storyboard))
    return cuts


def estimate_beats(samples: np.ndarray, sr: int = SR) -> tuple[float, list[float]]:
    """스펙트럼 변화량(onset) 포락선의 자기상관으로 템포를, 격자 점수로 위상을 정해 박자 시각을 낸다."""
    if len(samples) < NFFT * 4:
        return 0.0, []
    n = 1 + (len(samples) - NFFT) // HOP
    frames = np.lib.stride_tricks.as_strided(samples, (n, NFFT), (samples.strides[0] * HOP, samples.strides[0]))
    mag = np.log1p(100 * np.abs(np.fft.rfft(frames * np.hanning(NFFT), axis=1)))
    env = np.maximum(np.diff(mag, axis=0), 0).sum(axis=1)
    env = np.maximum(env - np.convolve(env, np.ones(16) / 16, mode="same"), 0)
    fps = sr / HOP
    ac = np.correlate(env, env, mode="full")[len(env) - 1:]
    lo, hi = int(fps * 60 / BPM_RANGE[1]), int(fps * 60 / BPM_RANGE[0]) + 1
    # 이웃 지연까지 더해(박자가 정수 프레임 사이에 걸리는 경우) 120BPM 중심 한 옥타브 폭 사전 분포를 곱한다(배·반 템포 오류 완화)
    lags = np.arange(lo, hi)
    prior = np.exp(-0.5 * np.log2(60 * fps / lags / TEMPO_PRIOR) ** 2)
    lag = int(lags[np.argmax((ac[lags - 1] + ac[lags] + ac[lags + 1]) * prior)])
    if 0 < lag < len(ac) - 1:  # 꼭짓점 보간
        a, b, c = ac[lag - 1], ac[lag], ac[lag + 1]
        period = lag + 0.5 * (a - c) / (a - 2 * b + c) if (a - 2 * b + c) else float(lag)
    else:
        period = float(lag)
    grid = lambda p: np.round(np.arange(p, len(env), period)).astype(int)  # noqa: E731
    phase = max(np.arange(0, period, 0.25), key=lambda p: env[grid(p)[grid(p) < len(env)]].sum())
    beats = [round(float(f) / fps + NFFT / 2 / sr, 4) for f in np.arange(phase, len(env), period)]
    return round(60 * fps / period, 2), beats


def song_beats(storyboard: dict, music_dir: Path, seconds: float) -> dict:
    """영상에 쓴 곡을 영상과 같은 시작 초부터 디코드해 박자를 추정한다(영상 시각 기준)."""
    found = track_for(storyboard["music"], music_dir)
    if found is None:
        return {"error": f"곡 파일이 없다({music_dir}, 분위기 {storyboard['music']})"}
    path, start = found
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(start), "-t", str(seconds), "-i", str(path),
                          "-ac", "1", "-ar", str(SR), "-f", "f32le", "-"], capture_output=True, check=True).stdout
    bpm, beats = estimate_beats(np.frombuffer(raw, dtype="<f4").copy())
    return {"song": path.name, "start": start, "bpm": bpm, "beats": beats}


def probe_seconds(video: Path) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(video)],
                         capture_output=True, text=True, check=True).stdout
    return float(out.strip())


def evaluate(storyboard: dict, words: list[Word], total: float, beats: dict,
             thresholds: dict = THRESHOLDS, brand: str = DEFAULT_BRAND, speech: list[Span] | None = None) -> dict:
    """받아쓴 단어·음성 구간·영상 길이·박자로 지표를 계산한다(입출력 없음). speech가 있으면 음성 시작과 공백은
    받아쓴 단어와 겹치는 음성 구간으로 잰다."""
    t = THRESHOLDS | thresholds
    b = norm(brand)
    plan = narration_plan(storyboard)
    words = sorted(words, key=lambda w: w.start)
    # 받아쓴 글자마다 (글자, 단어 번호)
    chars = [(c, k) for k, w in enumerate(words) for c in _norm_word(w.text, b)]
    hyp = "".join(c for c, _ in chars)

    # 훅: 첫 음성이 hook_start 안에 시작하고 그 앞부분이 훅 문구와 맞는가
    hook = norm(storyboard["hook_title"])
    hook_in_plan = bool(plan) and norm(plan[0][0]) == hook
    first = refine(words[0].start, words[0].end, speech)[0] if words else None
    hook_cer, used = prefix_match(hook, hyp) if hyp else (1.0, 0)
    hook_ok = first is not None and first <= t["hook_start"] and hook_cer <= t["hook_cer"]
    hook_metric = _metric(hook_ok, ok=hook_ok, first_voice_start=_r(first), hook_cer=_r(hook_cer),
                          heard=hyp[:used], hook_title=storyboard["hook_title"],
                          hook_start_threshold=t["hook_start"], hook_cer_threshold=t["hook_cer"])
    skip = used if hook_ok and not hook_in_plan else 0  # 훅으로 읽은 글자는 문장 비교에서 뺀다

    # 문장별 정렬
    refs = [norm(text) for text, *_ in plan]
    owner = [n for n, r in enumerate(refs) for _ in r]
    joined = "".join(refs)
    pairs = align(joined, hyp[skip:])
    lines = [{"edits": 0, "hyp": [], "ref_hyp": {}} for _ in refs]
    current = 0
    for ri, hj in pairs:
        if ri is not None:
            current = owner[ri]
        line = lines[current]
        if hj is not None:
            line["hyp"].append(skip + hj)
        if ri is None or hj is None or joined[ri] != hyp[skip + hj]:
            line["edits"] += 1
        if ri is not None and hj is not None:
            line["ref_hyp"][ri - sum(len(r) for r in refs[:current])] = skip + hj

    def when(js: list[int], first_word: bool = True) -> float | None:
        if not js:
            return None
        return words[chars[js[0]][1]].start if first_word else words[chars[js[-1]][1]].end

    measured = {}
    prev_end = None  # 앞 문장의 받아쓴 끝 시각
    for (text, *_), line, ref in zip(plan, lines, refs):
        start, end = when(line["hyp"]), when(line["hyp"], False)
        if start is not None:
            word_end = end
            start, end = refine(start, end, speech, prev_end)
            prev_end = word_end
        measured[text] = (start, end)
        line.update(text=text, heard="".join(hyp[j] for j in line["hyp"]), cer=line["edits"] / max(len(ref), 1),
                    voice_start=start, voice_end=end)

    # 자막이 뜨는 시각: 음성 길이는 받아쓴 길이로(못 들은 문장은 계획 장면 길이 안에서 1초로 둔다)
    def voice_seconds(text: str) -> float:
        s, e = measured.get(text, (None, None))
        return max(e - s, 0.1) if s is not None and e is not None else 1.0

    shown, cues = shown_times(storyboard, voice_seconds)
    line_rows, sync_rows, cue_rows = [], [], []
    for n, (line, at, (text, _, planned_voice, _), pieces) in enumerate(zip(lines, shown, plan, cues)):
        offset = None if line["voice_start"] is None else abs(line["voice_start"] - at)
        line_rows.append({"index": n, "text": text, "heard": line["heard"], "cer": _r(line["cer"])})
        sync_rows.append({"index": n, "text": text, "shown_at": _r(at), "planned_voice": _r(planned_voice),
                          "voice_start": _r(line["voice_start"]), "voice_end": _r(line["voice_end"]),
                          "offset": _r(offset)})
        pos = 0
        for piece, piece_at in pieces:  # 진단: 조각 첫 글자를 실제로 읽은 때
            j = line["ref_hyp"].get(pos)
            spoken = words[chars[j][1]].start if j is not None else None
            if pos == 0:  # 첫 조각은 바로잡은 문장 시작, 나머지는 whisper 단어 시각
                spoken = line["voice_start"]
            cue_rows.append({"line": n, "text": piece, "shown_at": _r(piece_at), "spoken_at": _r(spoken),
                             "diff": _r(None if spoken is None else spoken - piece_at)})
            pos += len(norm(piece))

    cers = [line["cer"] for line in lines]
    offsets = [r["offset"] for r in sync_rows]
    line_match = _metric(_r(max(cers)) if cers else None, t["line_match"], lines=line_rows, hook_in_plan=hook_in_plan,
                         note=None if hook_in_plan else "훅 문구는 narration_plan에 없어 음성 대상이 아니다")
    sync = _metric(None if None in offsets or not offsets else max(offsets), t["sync_offset"], lines=sync_rows)

    spans = [(w.start, w.end) for w in words]
    if speech is not None:  # 단어와 겹치는 음성 구간만(음악 오검출 제외)
        spans = [r for r in speech if any(r[1] > w.start - SNAP and r[0] < w.end + SNAP for w in words)] or spans
    spans.sort()
    gaps = [(spans[k + 1][0] - max(e for _, e in spans[:k + 1]), max(e for _, e in spans[:k + 1]), spans[k + 1][0])
            for k in range(len(spans) - 1)]
    worst = max(gaps, default=(0.0, None, None))
    gap = _metric(_r(max(worst[0], 0.0)) if words else None, t["max_gap"], between=[_r(worst[1]), _r(worst[2])])

    tail = lines[-1]["heard"] if lines else ""  # 끝 카드 문장과 그 뒤에 더 들린 글자
    heard_brand = b in tail
    cta = _metric(heard_brand, ok=heard_brand, brand=brand, aliases=list(BRAND_ALIASES), heard=tail)

    length = _metric(_r(total), t["total_seconds"])

    if "beats" in beats and beats["beats"]:  # chance_median: 아무 데서나 자른 컷의 기대 중앙값(박 간격/4)
        rows = []
        for cut in cut_times(storyboard):
            beat = min(beats["beats"], key=lambda x: abs(x - cut))
            rows.append({"at": _r(cut), "beat": _r(beat), "offset": _r(abs(beat - cut))})
        beat = _metric(_r(statistics.median(r["offset"] for r in rows)), t["cut_beat_offset"], cuts=rows,
                       song=beats["song"], bpm=beats["bpm"],
                       chance_median=_r(15 / beats["bpm"]) if beats["bpm"] else None)
    else:
        beat = _metric(None, t["cut_beat_offset"], error=beats.get("error", "박자를 찾지 못했다"))

    metrics = {"line_match": line_match, "hook_voiced": hook_metric, "max_gap": gap, "sync_offset": sync,
               "cta_brand": cta, "total_seconds": length, "cut_beat_offset": beat}
    failed = [name for name, m in metrics.items() if not m["passed"]]
    return {"passed": not failed, "failed": failed, "thresholds": t, "metrics": metrics,
            "diagnostics": {"cues": cue_rows,
                            "words": [{"start": _r(w.start), "end": _r(w.end), "text": w.text} for w in words]}}


def load_storyboard(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    return data["storyboard"] if "storyboard" in data else data


def check(video: Path, storyboard: dict, transcriber: Transcriber, music_dir: Path,
          thresholds: dict = THRESHOLDS, brand: str = DEFAULT_BRAND, speech_finder: SpeechFinder | None = None,
          voice: Path | None = None) -> dict:
    """voice(음성만 트랙)가 있으면 받아쓰기·음성 구간을 그것에서, 없으면 영상의 섞인 소리에서 잰다.
    길이·박자는 언제나 영상과 곡으로 잰다."""
    total = probe_seconds(video)
    beats = song_beats(storyboard, music_dir, total)
    audio = voice or video
    speech = speech_finder(audio) if speech_finder else None
    result = evaluate(storyboard, transcriber(audio), total, beats, thresholds, brand, speech)
    return {"video": str(video), "audio": "voice" if voice else "mix"} | result


def _threshold(text: str) -> tuple[str, float]:
    name, _, value = text.partition("=")
    if name not in THRESHOLDS or not value:
        raise argparse.ArgumentTypeError(f"기준은 이름=값이고 이름은 {', '.join(THRESHOLDS)} 중 하나다: {text}")
    return name, float(value)


def main(argv: list[str] | None = None, transcriber: Transcriber | None = None,
         speech_finder: SpeechFinder | None = silero_speech) -> int:
    parser = argparse.ArgumentParser(description="홍보 영상이 홍보 역할을 하는지 판정한다(실패가 있으면 종료 코드 1)")
    parser.add_argument("video", type=Path)
    parser.add_argument("storyboard", type=Path, help="장면 구성표 JSON 또는 storyboard를 담은 meta.json")
    parser.add_argument("--voice", type=Path, help="섞기 전 AI 음성만 남긴 wav(없으면 영상 소리로 잰다)")
    parser.add_argument("--json", type=Path, help="결과 JSON을 쓸 곳(없으면 표준 출력)")
    parser.add_argument("--brand", default=DEFAULT_BRAND)
    parser.add_argument("--model", type=Path, default=DEFAULT_MODEL, help="faster-whisper 모델 폴더")
    parser.add_argument("--music-dir", type=Path, help="곡 폴더(기본: 작업자 곡 폴더, 없으면 본 저장소)")
    parser.add_argument("--threshold", type=_threshold, action="append", default=[], metavar="이름=값")
    args = parser.parse_args(argv)
    music_dir = args.music_dir or (MUSIC_DIR if any(MUSIC_DIR.glob("*.mp3")) else MAIN_WORKER / "assets" / "music")
    result = check(args.video, load_storyboard(args.storyboard), transcriber or whisper_transcriber(args.model),
                   music_dir, THRESHOLDS | dict(args.threshold), args.brand, speech_finder, args.voice)
    text = json.dumps(result, ensure_ascii=False, indent=2)
    if args.json:
        args.json.write_text(text + "\n", encoding="utf-8")
        print(f"소리: {'음성만 트랙' if result['audio'] == 'voice' else '섞인 소리'}")
        for name, m in result["metrics"].items():
            print(f"{'통과' if m['passed'] else '실패'}  {name} = {m['value']}")
    else:
        print(text)
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
