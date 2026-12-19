"""블렌더 도식 장면: 주제의 diagram 장면 → spec.json → `blender -b -P blender_scene.py` → 프레임 PNG·anchors.json.

같은 spec이면 다시 렌더하지 않는다(spec 해시 폴더에 render.json이 있으면 재사용). 블렌더는 CUTPICK_BLENDER,
~/opt/blender/blender, PATH 순서로 찾는다. 없으면 BlenderMissing(테스트는 이때 건너뛴다).
"""

import hashlib
import json
import math
import os
import shutil
import subprocess
from pathlib import Path

from devlog.explainer.timeline import at_time

SCRIPT = Path(__file__).resolve().parent / "blender_scene.py"
FPS = 30
SIZE = (1080, 1920)
SAMPLES = 16


class BlenderMissing(RuntimeError):
    pass


def find_blender() -> Path | None:
    for cand in (os.environ.get("CUTPICK_BLENDER"), str(Path.home() / "opt" / "blender" / "blender"),
                 shutil.which("blender")):
        if cand and Path(cand).is_file() and os.access(cand, os.X_OK):
            return Path(cand)
    return None


def spec_for(scene: dict, timing: dict, lines: list[dict], size=SIZE) -> dict:
    """주제의 diagram 장면 하나를 블렌더 spec으로(시각은 장면 안 상대 초)."""
    t = lambda v: at_time(v, timing, lines)  # noqa: E731
    frames = math.ceil((timing["to"] - timing["from"]) * FPS) + 1
    nodes = []
    for n in scene["nodes"]:
        node = {k: v for k, v in n.items() if k not in ("at", "label", "sub", "side", "dx", "dy", "accent", "gone_at")}
        node["t"] = t(n.get("at", 0))
        if "gone_at" in n:
            node["gone"] = t(n["gone_at"])
        if "ring" in n:
            node["ring"] = {"color": n["ring"]["color"], "t": t(n["ring"]["at"])}
        nodes.append(node)
    links = [{**{k: v for k, v in lk.items() if k != "at"}, "t": t(lk.get("at", 0))} for lk in scene.get("links", [])]
    packets = []
    for p in scene.get("packets", []):
        t0 = t(p["at"])
        packets.append({**{k: v for k, v in p.items() if k not in ("at", "dur")}, "t0": t0, "t1": t0 + p["dur"]})
    camera = [{**{k: v for k, v in c.items() if k != "at"},
               "t": 0 if c["at"] == "start" else frames / FPS if c["at"] == "end" else t(c["at"])}
              for c in scene["camera"]]
    return {"fps": FPS, "frames": frames, "size": list(size), "samples": scene.get("samples", SAMPLES),
            "camera": camera, "nodes": nodes, "links": links, "packets": packets,
            "key_energy": scene.get("key_energy", 2600), "fill": scene.get("fill", 0.55)}


def spec_hash(spec: dict) -> str:
    return hashlib.sha256(json.dumps(spec, sort_keys=True).encode()).hexdigest()[:16]


def render(spec: dict, cache: Path, only_frames: list[int] | None = None, blender: Path | None = None) -> Path:
    """프레임 폴더(00000.png…, anchors.json, render.json). only_frames면 그 프레임만(미리보기, 캐시 폴더 따로)."""
    blender = blender or find_blender()
    if blender is None:
        raise BlenderMissing("블렌더를 찾지 못했다(CUTPICK_BLENDER 또는 ~/opt/blender/blender)")
    if only_frames and (cache / spec_hash(spec) / "render.json").is_file():  # 전체 렌더가 있으면 그것을 쓴다
        return cache / spec_hash(spec)
    key = spec_hash(spec) + ("-p" + spec_hash({"f": only_frames}) if only_frames else "")
    out = cache / key
    if (out / "render.json").is_file():
        return out
    out.mkdir(parents=True, exist_ok=True)
    full = {**spec, "out": str(out)} | ({"only_frames": only_frames} if only_frames else {})
    spec_file = out / "spec.json"
    spec_file.write_text(json.dumps(full), encoding="utf-8")
    done = subprocess.run([str(blender), "-b", "--factory-startup", "-P", str(SCRIPT), "--", str(spec_file)],
                          capture_output=True, text=True)
    if done.returncode != 0 or not (out / "render.json").is_file():
        raise RuntimeError(f"블렌더 렌더 실패: {(done.stdout + done.stderr)[-800:]}")
    return out
