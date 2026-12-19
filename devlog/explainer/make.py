"""설명 릴스 한 편 만들기(저장소 루트에서, worker/.venv).

    worker/.venv/bin/python -m devlog.explainer.make devlog/explainer/topics/reel-01-features.yaml --out DIR [--preview]
        [--no-judge] [--no-codex]

결과 폴더: reel.mp4, caption.txt, dm.txt(댓글 키워드·DM 문안), meta.json(시간표·장면·렌더 기록·마스코트 겹침 기록), voice.wav(음성만), judge.json(판정).
--preview는 장면마다 마지막 프레임만 렌더해 preview.jpg(접촉 시트)만 만든다(빠르게 구도를 본다).
문장 규칙·20초 기준을 어기면 만들지 않는다(종료 코드 2). 판정을 하나라도 통과하지 못하면 종료 코드 1.
"""

import argparse
import json
import sys
import time
import zlib
from pathlib import Path

import numpy as np

from devlog import ROOT  # noqa: F401  (worker 모듈 경로를 잡는다)
from devlog.explainer import blender, compose, mascot, timeline
from devlog.explainer.topic import caption_text, dm_text, load, problems

CACHE = Path.home() / ".cache" / "cutpick-explainer"


def load_voice():
    from tts.voice import ENGINE, ENGINES, REEL_SPEED, REEL_STYLE, load_reel_voice

    voice = load_reel_voice()
    if voice is None:
        raise SystemExit("음성 모델이 없다(worker/scripts/fetch_qwen_tts.sh, Supertonic은 fetch_tts.sh)")
    return voice, {"engine": ENGINES[ENGINE], "style": REEL_STYLE, "speed": REEL_SPEED}


class SeededVoice:
    """문장마다 같은 소리가 나게 한다. 합성기는 부를 때마다 np.random에서 잡음(Supertonic)이나 torch 시드(Qwen)를
    새로 뽑아 실행마다 발음·길이가 조금씩 달라진다(받아쓰기 판정이 흔들리고 시간표가 바뀌어 블렌더 캐시를 못 쓴다). 문장 글자와 주제의
    voice_seed로 시드를 정해 같은 주제는 늘 같은 소리가 된다. voice_seed를 바꾸면 다른 녹음(테이크)이 된다."""

    def __init__(self, voice, seed: int = 0):
        self.voice, self.seed = voice, seed
        if hasattr(voice, "_cache"):  # 다른 시드로 합성해 둔 같은 문장을 쓰지 않게
            voice._cache.clear()

    def _seed(self, text: str) -> None:
        np.random.seed((zlib.crc32(text.encode("utf-8")) + self.seed) % 2**32)

    def seconds(self, text: str) -> float:
        self._seed(text)
        return self.voice.seconds(text)

    def synth(self, text: str, dest: Path) -> Path:
        self._seed(text)
        return self.voice.synth(text, dest)


def diagrams(topic: dict, tl: dict, preview: bool, log: list) -> dict[int, Path]:
    dirs = {}
    for n, scene in enumerate(topic["scenes"]):
        if scene["kind"] != "diagram":
            continue
        spec = blender.spec_for(scene, tl["scenes"][n], tl["lines"])
        only = [spec["frames"] - 1] if preview else None
        t = time.time()
        folder = blender.render(spec, CACHE / "blender", only)
        rec = json.loads((folder / "render.json").read_text(encoding="utf-8"))
        log.append({"scene": n, "frames": spec["frames"], "folder": str(folder), "wall_seconds": round(time.time() - t, 1),
                    **rec})
        dirs[n] = folder
    return dirs


def preview_sheet(reel: compose.Reel, dest: Path) -> Path:
    from PIL import Image

    times = [0.0, 0.6] + [round(s["to"] - 0.05, 2) for s in reel.tl["scenes"]]
    frames = [reel.frame(t) for t in times]
    for k, (t, im) in enumerate(zip(times, frames)):  # 장면 끝 프레임은 원래 크기로도 남긴다(글자·겹침 확인)
        if k >= 2:
            im.save(dest.parent / f"preview-{k - 2}.jpg", quality=90)
    cells = [im.resize((360, 640)) for im in frames]
    sheet = Image.new("RGB", (360 * len(cells), 640), (0, 0, 0))
    for k, c in enumerate(cells):
        sheet.paste(c, (360 * k, 0))
    sheet.save(dest, quality=88)
    return dest


def make(topic_path: Path, out: Path, preview: bool = False) -> dict:
    """음성(Qwen·Supertonic CUDA)과 블렌더가 GPU를 쓴다. GPU 잠금은 부르는 쪽이 잡는다(main, daily.py)."""
    topic = load(topic_path)
    issues = problems(topic)
    if issues:
        raise ValueError("문장·구조 규칙 위반:\n- " + "\n- ".join(issues))
    out.mkdir(parents=True, exist_ok=True)
    raw, voice_info = load_voice()
    voice = SeededVoice(raw, topic.get("voice_seed", 0))
    voice_info["seed"] = voice.seed
    tl = timeline.plan(topic, voice.seconds)
    log: list = []
    dirs = diagrams(topic, tl, preview, log)
    reel = compose.Reel(topic, tl, dirs, out, mascot.sprite(compose.MASCOT_W))
    meta = {"topic": topic["id"], "hook": topic["hook"], "big_hook": compose.big_hook(topic), "timeline": tl, "voice": voice_info, "blender": log,
            "audio": {"music": False, "sfx": []}}
    if preview:
        preview_sheet(reel, out / "preview.jpg")
        (out / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
        return meta
    wav = timeline.voice_track(tl, voice.synth, out / "voice")
    (out / "voice.wav").write_bytes(wav.read_bytes())
    norm = compose.loudnorm(wav, out / "voice" / "norm.wav")
    t = time.time()
    compose.encode(reel, norm, out / "reel.mp4")
    meta["compose_seconds"] = round(time.time() - t, 1)
    meta["mascot"] = reel.mascot_log  # 프레임마다 얹기 전 상자 안 글·요소 화소 수(판정 judge.mascot_check)
    (out / "caption.txt").write_text(caption_text(topic), encoding="utf-8")
    (out / "dm.txt").write_text(dm_text(topic), encoding="utf-8")
    (out / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    return meta


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="설명 릴스 한 편 만들기")
    p.add_argument("topic", type=Path)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--preview", action="store_true")
    p.add_argument("--no-judge", action="store_true")
    p.add_argument("--no-codex", action="store_true")
    args = p.parse_args(argv)
    from runner.gpu_lock import gpu_lock_wait

    try:
        with gpu_lock_wait():  # 음성·블렌더가 GPU를 쓴다. 작업자·밤 변형 배치와 겹치지 않게
            make(args.topic, args.out, args.preview)
    except (ValueError, timeline.TooLong) as e:
        print(e, file=sys.stderr)
        return 2
    if args.preview or args.no_judge:
        return 0
    from devlog.explainer import judge

    result = judge.run(args.out, codex=not args.no_codex)
    print(json.dumps({"pass": result["pass"], "failed": result["failed"]}, ensure_ascii=False))
    return 0 if result["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
