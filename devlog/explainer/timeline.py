"""음성 길이로 시간표를 잡고 음성 트랙을 만든다.

문장 k는 앞 문장이 끝나고 GAP초 뒤에 시작한다(첫 문장은 LEAD초). 자막은 그 문장 음성이 시작할 때 뜨고 다음 문장이
뜰 때까지 남는다. 장면은 맡은 첫 문장이 시작할 때 시작한다(첫 장면은 0초). 마지막 문장 뒤 TAIL초를 두고 끝난다.
MAX_SECONDS를 넘으면 만들지 않는다(릴스 20초 이하, 사용자 지시).
"""

import wave
from collections.abc import Callable
from pathlib import Path

import numpy as np

LEAD = 0.12  # 첫 음성 시작(첫 1초 안에 훅)
GAP = 0.26  # 문장 사이 쉼(최대 공백 기준 0.8초보다 짧게)
TAIL = 1.0  # 마지막 문장 뒤 여운
MAX_SECONDS = 20.0


class TooLong(ValueError):
    pass


def plan(topic: dict, seconds: Callable[[str], float]) -> dict:
    lines, at = [], LEAD
    for n, line in enumerate(topic["lines"]):
        dur = round(seconds(line["say"]), 3)
        lines.append({"index": n, "text": line["text"], "say": line["say"], "start": round(at, 3),
                      "end": round(at + dur, 3)})
        at += dur + GAP
    total = round(lines[-1]["end"] + TAIL, 2)
    if total > MAX_SECONDS:
        raise TooLong(f"{total}초로 {MAX_SECONDS}초를 넘는다. 문장을 줄인다")
    for k, line in enumerate(lines):  # 자막은 다음 문장이 뜰 때까지(마지막은 끝까지)
        line["shown_from"] = line["start"]
        line["shown_to"] = lines[k + 1]["start"] if k + 1 < len(lines) else total
    scenes = []
    for n, s in enumerate(topic["scenes"]):
        start = 0.0 if n == 0 else lines[s["lines"][0]]["start"]
        scenes.append({"index": n, "kind": s["kind"], "from": start})
    for n, s in enumerate(scenes):
        s["to"] = scenes[n + 1]["from"] if n + 1 < len(scenes) else total
    return {"total": total, "lines": lines, "scenes": scenes}


def at_time(value, scene: dict, lines: list[dict]) -> float:
    """장면 안 상대 초. 숫자면 그대로, [문장 번호, 더할 초]면 그 문장 음성 시작 기준."""
    if isinstance(value, (int, float)):
        return float(value)
    k, off = value
    return round(lines[k]["start"] + float(off) - scene["from"], 3)


def voice_track(timeline: dict, synth: Callable[[str, Path], Path], work: Path) -> Path:
    """문장마다 합성한 wav를 시간표 자리에 놓은 한 트랙(모노 16비트)."""
    work.mkdir(parents=True, exist_ok=True)
    parts, rate = [], None
    for line in timeline["lines"]:
        wav = synth(line["say"], work / f"line-{line['index']}.wav")
        with wave.open(str(wav)) as w:
            rate = rate or w.getframerate()
            parts.append((line["start"], np.frombuffer(w.readframes(w.getnframes()), dtype="<i2")))
    buf = np.zeros(int(round(timeline["total"] * rate)), dtype="int32")
    for start, pcm in parts:
        a = int(round(start * rate))
        n = min(len(pcm), len(buf) - a)
        buf[a:a + n] += pcm[:n]
    out = work / "voice.wav"
    with wave.open(str(out), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(np.clip(buf, -32768, 32767).astype("<i2").tobytes())
    return out
