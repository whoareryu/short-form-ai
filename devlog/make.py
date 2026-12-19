"""개발 일지 숏츠 한 편 만들기: python -m devlog.make --date YYYY-MM-DD [--out DIR]

결과: <out>/devlog.mp4, script.json, cover.jpg, caption.txt. 게시는 devlog.publish·devlog.daily가 한다(docs/design/devlog-shorts.md).
배경음악은 넣지 않는다. 훅과 자막을 릴스 목소리(tts.voice.REEL_STYLE)로 읽고, 장면 전환·첫 화면·끝 화면에 짧은
효과음을 음성보다 작게 섞어 −14 LUFS로 맞춘다(render.sfx). 음성 모델이 없으면 효과음만 넣고 경고한다.
"""

import argparse
import contextlib
import json
import math
import shutil
import subprocess
import sys
from collections.abc import Callable
from datetime import date, datetime
from pathlib import Path

from PIL import Image

from devlog import ROOT
from devlog import frames, hashtags, video
from devlog.script import END_SECONDS, EXPLAIN, FADE, Explain, Script, write_script
from devlog.sources import KST, Materials, gather
from render import sfx
from runner.gpu_lock import gpu_lock_wait
from tts.voice import REEL_SPEED, REEL_STYLE, load_reel_voice

VOICE_LEAD = 0.1  # 장면이 다 보인 뒤 음성이 시작하기까지
VOICE_GAP = 0.2  # 첫 장면에서 훅 음성과 첫 자막 음성 사이
VOICE_PAD = 0.3  # 음성이 끝난 뒤 다음 전환까지 남기는 여유


def picture_for(scene_image: str | None, card: str | None, number: int, m: Materials,
                explain: Explain | None = None) -> Image.Image:
    if scene_image == EXPLAIN and explain is not None:
        return frames.explain_card(explain.kind, explain.title, explain.items, number)
    if scene_image == "card:stats":
        return frames.stats_card(m.commits, m.day_number)
    if scene_image == "card:log":
        return frames.log_card(m.commits)
    if scene_image is None:
        return frames.text_card(card or "", number)
    pic = next(p for p in m.pictures if p.id == scene_image)
    with Image.open(pic.path) as im:
        return im.convert("RGB")


def caption(script: Script, m: Materials, tags: str) -> str:
    lines = [f"CutPick 개발 일지 {m.day_number}일차", "", script.caption, ""]
    used = [s.image for s in script.scenes]
    credits = list(dict.fromkeys(p.credit for p in m.pictures if p.id in used and p.credit))
    lines += [f"매일 개발 일지는 {frames.ACCOUNT}", tags, ""]
    lines += [f"🎥 원본 영상(CutPick으로 편집): {c}" for c in credits]
    return "\n".join(lines).rstrip("\n") + "\n"


def _up(x: float) -> float:
    return math.ceil(round(x, 6) * 10 - 1e-9) / 10


def _spoken(text: str) -> str:
    return " ".join(text.split())


def fit_durations(script: Script, seconds: Callable[[str], float] | None) -> tuple[list[float], list[tuple[str, float]]]:
    """장면 길이(끝 화면 빼고)와 읽을 (문장, 시작 초). 첫 장면은 훅을 먼저 읽는다. 장면은 음성이 끝나고 VOICE_PAD 뒤
    전환이 시작되도록 늘리기만 한다(대본의 seconds보다 짧게 하지 않는다). seconds가 없으면 대본 길이 그대로."""
    if seconds is None:
        return [s.seconds for s in script.scenes], []
    durations, plan, at = [], [], 0.0
    for i, s in enumerate(script.scenes):
        if i == 0:
            hook = _spoken(script.hook)
            plan.append((hook, VOICE_LEAD))
            lead = VOICE_LEAD + seconds(hook) + VOICE_GAP
        else:
            lead = FADE + VOICE_LEAD
        text = _spoken(s.subtitle)
        plan.append((text, round(at + lead, 3)))
        d = max(s.seconds, _up(lead + seconds(text) + VOICE_PAD + FADE))
        durations.append(d)
        at += d - FADE
    return durations, plan


def voiced_total(seconds: Callable[[str], float]) -> Callable[[Script], float]:
    return lambda script: video.total(fit_durations(script, seconds)[0] + [END_SECONDS + FADE], FADE)


def make(day: date, out: Path, run=subprocess.run, voice_loader=load_reel_voice, lock=gpu_lock_wait,
         notes: list[str] | None = None, finish=sfx.finish) -> Path:
    """notes는 고칠 점(게시 전 교차검증 지적)이다. 음성(Qwen·Supertonic CUDA)과 인코딩(NVENC)이 GPU를 쓰므로 대본부터
    렌더까지 GPU 잠금을 잡는다(30분 못 잡으면 GpuBusy)."""
    work = out / "work"
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    m = gather(ROOT, day, work / "material", run)
    if not m.commits:
        raise SystemExit(f"{day} 커밋이 없어 만들지 않는다")
    voice = voice_loader()
    if voice is None:
        m.warnings.append("음성 모델이 없어 효과음만 넣었다(worker/scripts/fetch_tts.sh)")
    with lock() if voice else contextlib.nullcontext():
        script = write_script(m, run, voiced_total(voice.seconds) if voice else None, notes)
        durations, plan = fit_durations(script, voice.seconds if voice else None)
        narration = [(voice.synth(text, work / f"voice-{k}.wav"), start) for k, (text, start) in enumerate(plan)]
        stills = [frames.scene_still(picture_for(s.image, s.card, i, m, s.explain), script.hook, s.subtitle, s.emphasis,
                                     work, f"scene-{i}", lead=i == 1) for i, s in enumerate(script.scenes, 1)]
        stills.append(frames.end_still(stills[-1], m.day_number, work))
        durations.append(END_SECONDS + FADE)
        total = video.total(durations, FADE)
        raw = work / "voice.mp4"
        run(video.build_command(stills, durations, FADE, narration, raw), check=True)
    begins = video.starts(durations, FADE)
    cues = sfx.cues([b + FADE / 2 for b in begins[1:-1]], begins[-1] + FADE / 2, total)
    mp4 = out / "devlog.mp4"
    finish(raw, mp4, cues, total, bool(narration), run=run)
    with Image.open(stills[0]) as first:
        first.convert("RGB").save(out / "cover.jpg", quality=90)
    (out / "caption.txt").write_text(caption(script, m, hashtags.tag_line(hashtags.choose(out.parent, out))), encoding="utf-8")
    record = {
        "date": day.isoformat(), "day": m.day_number, "script": script.model_dump(),
        "pictures": {p.id: p.label for p in m.pictures},
        "voice": {"style": REEL_STYLE, "speed": REEL_SPEED, "lines": [{"text": t, "start": a} for t, a in plan]}
        if voice else None,
        "durations": durations, "sfx": [{"name": n, "at": round(a, 3)} for n, a in cues],
        "seconds": round(total, 2), "warnings": m.warnings, "notes": notes or [],
    }
    (out / "script.json").write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for w in m.warnings:
        print(f"경고: {w}", file=sys.stderr)
    return mp4


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="하루의 개발 진행으로 세로 숏폼 한 편을 만든다")
    parser.add_argument("--date", type=date.fromisoformat, default=datetime.now(KST).date())
    parser.add_argument("--out", type=Path)
    args = parser.parse_args(argv)
    out = args.out or ROOT / "devlog" / "out" / args.date.isoformat()
    print(make(args.date, out))


if __name__ == "__main__":
    main()
