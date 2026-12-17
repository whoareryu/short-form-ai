"""개발 일지 숏츠 한 편 만들기: python -m devlog.make --date YYYY-MM-DD [--out DIR]

결과: <out>/devlog.mp4, script.json, cover.jpg, caption.txt. 게시는 devlog.publish·devlog.daily가 한다(docs/design/devlog-shorts.md).
"""

import argparse
import json
import shutil
import subprocess
import sys
from dataclasses import asdict
from datetime import date, datetime
from pathlib import Path

from PIL import Image

from devlog import ROOT
from devlog import frames, hashtags, music, video
from devlog.script import END_SECONDS, EXPLAIN, FADE, Explain, Script, write_script
from devlog.sources import KST, Materials, gather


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


def caption(script: Script, m: Materials, track: music.Track, tags: str) -> str:
    lines = [f"CutPick 개발 일지 {m.day_number}일차", "", script.caption, ""]
    used = [s.image for s in script.scenes]
    credits = list(dict.fromkeys(p.credit for p in m.pictures if p.id in used and p.credit))
    lines += [f"매일 개발 일지는 {frames.ACCOUNT}", tags, ""]
    lines += [f"🎥 원본 영상(CutPick으로 편집): {c}" for c in credits]
    lines += [track.credit()]  # CC0라 출처 표기가 필요 없어도 밝혀 둔다(CC BY면 반드시)
    return "\n".join(lines) + "\n"


def make(day: date, out: Path, run=subprocess.run) -> Path:
    work = out / "work"
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    m = gather(ROOT, day, work / "material", run)
    if not m.commits:
        raise SystemExit(f"{day} 커밋이 없어 만들지 않는다")
    script = write_script(m, run)
    stills = [frames.scene_still(picture_for(s.image, s.card, i, m, s.explain), script.hook, s.subtitle, s.emphasis, work,
                                 f"scene-{i}", lead=i == 1) for i, s in enumerate(script.scenes, 1)]
    stills.append(frames.end_still(stills[-1], m.day_number, work))
    durations = [s.seconds for s in script.scenes] + [END_SECONDS + FADE]
    track = music.pick(day)
    mp4 = out / "devlog.mp4"
    run(video.build_command(stills, durations, FADE, music.path(track), track.start, mp4), check=True)
    with Image.open(stills[0]) as first:
        first.convert("RGB").save(out / "cover.jpg", quality=90)
    (out / "caption.txt").write_text(caption(script, m, track, hashtags.tag_line(hashtags.choose(out.parent, out))), encoding="utf-8")
    record = {
        "date": day.isoformat(), "day": m.day_number, "script": script.model_dump(),
        "pictures": {p.id: p.label for p in m.pictures},
        "music": asdict(track), "seconds": round(video.total(durations, FADE), 2), "warnings": m.warnings,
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
