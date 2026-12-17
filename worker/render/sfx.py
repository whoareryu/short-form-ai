"""우리 계정 릴스(devlog·studio)의 소리 마무리: 배경음악 없이 음성에 짧은 효과음(CC0)을 작게 섞고 소리 크기를 맞춘다.

다 만든 영상의 화면은 그대로 두고(-c:v copy) 소리만 다시 쓴다. 효과음은 음성이 나올 때 더 줄인다(사이드체인).
소리 크기는 두 번에 나눠 맞춘다: 먼저 ebur128로 통합 크기를 재고, 그만큼 선형으로 올린 뒤 리미터로 최고 크기만 막는다.
loudnorm 두 번 맞추기는 잰 LRA가 목표보다 크면 동적 모드로 바뀌어 효과음만 있는 짧은 영상을 −17~−25 LUFS에 두었고,
선형으로 고정해도 loudnorm 자체 측정이 ebur128과 1 dB 넘게 달랐다(2026-12-17). 효과음 목록·라이선스는 assets/sfx/LICENSES.txt, 받기는 scripts/fetch_sfx.sh.
"""

import os
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

SFX_DIR = Path(os.environ.get("CUTPICK_SFX_DIR") or Path(__file__).resolve().parent.parent / "assets" / "sfx")
LOUDNESS = -14.0  # 인스타그램 릴스 기준 크기(LUFS)
TRUE_PEAK = -1.5
SFX_DUCK = "sidechaincompress=threshold=0.02:ratio=6:attack=5:release=250"  # 음성이 나오면 효과음을 더 줄인다
FPS_AUDIO = 48000


@dataclass(frozen=True)
class Sfx:
    file: str
    start: float  # 원본에서 잘라 쓰는 시작(초)
    length: float  # 잘라 쓰는 길이(초)
    gain_db: float  # 음성(-16 LUFS 안팎)보다 작게 들리도록 맞춘 크기
    lead: float = 0.0  # 소리가 가장 큰 곳이 원본 잘라 쓴 시작에서 몇 초 뒤인지(그 시각을 사건에 맞춘다)


SFX = {
    # 장면 전환. 소리가 커졌다 작아지는 한 번. 길게(0.55초 앞부터 1.1초, -6dB) 깔면 받아쓰기 VAD가 다음 문장 음성의
    # 시작으로 읽어 promo_check sync_offset이 0.4초로 틀어졌다(2026-12-17 측정). 짧고 작게 둔다
    "whoosh": Sfx("whoosh.wav", 0.75, 0.6, -10.0, lead=0.25),
    "pop": Sfx("pop.wav", 0.0, 0.07, -16.0),  # 첫 화면 강조
    "ding": Sfx("ding.wav", 0.0, 0.62, 2.0),  # 끝 화면
}


def cues(cuts: list[float], end: float | None, total: float) -> list[tuple[str, float]]:
    """(효과음, 사건 시각) 목록: 0초 pop, 장면 전환마다 whoosh, 끝 화면이 뜰 때 ding. 영상 밖 시각은 뺀다."""
    out = [("pop", 0.0)] + [("whoosh", t) for t in cuts if 0 < t < total]
    if end is not None and 0 < end < total:
        out.append(("ding", end))
    return out


def missing(folder: Path | None = None) -> list[str]:
    folder = folder or SFX_DIR
    return [s.file for s in SFX.values() if not (folder / s.file).is_file()]


# apad는 길이를 정해 둔다(whole_dur). 끝없는 apad 뒤 atrim은 사이드체인과 함께 쓰면 ffmpeg가 끝나지 않는다
def _graph(cue_list: list[tuple[str, float]], total: float, has_voice: bool, norm: str) -> str:
    parts = []
    for k, (name, at) in enumerate(cue_list):
        s = SFX[name]
        delay = max(0.0, at - s.lead)
        parts.append(f"[{k + 1}:a]atrim={s.start:.3f}:{s.start + s.length:.3f},asetpts=PTS-STARTPTS,"
                     f"aresample={FPS_AUDIO},aformat=channel_layouts=stereo,afade=t=out:st={s.length - 0.05:.3f}:d=0.05,"
                     f"volume={s.gain_db}dB,adelay=delays={round(delay * 1000)}:all=1[e{k}]")
    if cue_list:
        bus = "".join(f"[e{k}]" for k in range(len(cue_list)))
        parts.append(f"{bus}amix=inputs={len(cue_list)}:normalize=0,apad=whole_dur={total:.3f},atrim=0:{total:.3f}[fx]")
    else:  # 효과음 파일이 하나도 없을 때: 무음 버스
        parts.append(f"anullsrc=r={FPS_AUDIO}:cl=stereo,atrim=0:{total:.3f}[fx]")
    if has_voice:
        parts.append(f"[0:a]aresample={FPS_AUDIO},aformat=channel_layouts=stereo,apad=whole_dur={total:.3f},atrim=0:{total:.3f},"
                     "asplit[voice][key]")
        parts.append(f"[fx][key]{SFX_DUCK}[fxd]")
        parts.append(f"[voice][fxd]amix=inputs=2:normalize=0,{norm}[aout]")
    else:
        parts.append(f"[fx]{norm}[aout]")
    return ";".join(parts)


def _inputs(video: Path, cue_list: list[tuple[str, float]], folder: Path | None) -> list[str]:
    folder = folder or SFX_DIR  # 부를 때 읽는다(테스트가 바꿔 끼울 수 있게)
    cmd = ["-i", str(video)]
    for name, _ in cue_list:
        cmd += ["-i", str(folder / SFX[name].file)]
    return cmd


def measure_command(video: Path, cue_list: list[tuple[str, float]], total: float, has_voice: bool,
                    folder: Path | None = None) -> list[str]:
    return ["ffmpeg", "-hide_banner", "-nostats", "-y", *_inputs(video, cue_list, folder),
            "-filter_complex", _graph(cue_list, total, has_voice, "ebur128=peak=true"), "-map", "[aout]", "-f", "null", "-"]


def mix_command(video: Path, cue_list: list[tuple[str, float]], total: float, has_voice: bool, out: Path,
                measured_lufs: float | None = None, folder: Path | None = None) -> list[str]:
    """measured_lufs(효과음을 섞은 소리의 통합 크기)만큼 −14 LUFS로 올리고 리미터로 최고 크기를 막는다. 없으면(무음) 그대로."""
    gain = 0.0 if measured_lufs is None else LOUDNESS - measured_lufs
    norm = (f"volume={gain:.2f}dB,aresample={4 * FPS_AUDIO},alimiter=limit={10 ** (TRUE_PEAK / 20):.4f}:level=false:"
            f"attack=1:release=50,aresample={FPS_AUDIO}")  # 네 배로 올려 재표본화해 true peak에 가깝게 막는다
    return ["ffmpeg", "-v", "error", "-y", *_inputs(video, cue_list, folder),
            "-filter_complex", _graph(cue_list, total, has_voice, norm),
            "-map", "0:v", "-map", "[aout]", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
            "-t", f"{total:.3f}", "-movflags", "+faststart", str(out)]


def _integrated(stderr: str) -> float | None:
    """ebur128 요약의 통합 크기(LUFS). 무음이면(-inf·-70 아래) None."""
    found = re.findall(r"I:\s+(-?[\d.]+|-inf) LUFS", stderr)
    if not found or found[-1] == "-inf" or float(found[-1]) <= -70:
        return None
    return float(found[-1])


def finish(video: Path, out: Path, cue_list: list[tuple[str, float]], total: float, has_voice: bool,
           run=subprocess.run, folder: Path | None = None) -> Path:
    """video의 소리(음성, 없으면 무시)에 효과음을 섞고 −14 LUFS로 맞춰 out에 쓴다. 효과음 파일이 없으면 그 효과음만
    빼고 경고한다(효과음이 없다고 게시가 멈추는 것보다 낫다, 2026-12-17)."""
    if lost := missing(folder):
        print(f"경고: 효과음 파일이 없어 빼고 만든다({folder or SFX_DIR}: {lost}). worker/scripts/fetch_sfx.sh로 받는다",
              file=sys.stderr)
        cue_list = [(name, at) for name, at in cue_list if SFX[name].file not in lost]
    measured = run(measure_command(video, cue_list, total, has_voice, folder), check=True, capture_output=True,
                   text=True)
    run(mix_command(video, cue_list, total, has_voice, out, _integrated(getattr(measured, "stderr", "") or ""),
                    folder),
        check=True, capture_output=True)
    return out


def loudness(path: Path) -> dict:
    """완성 영상 소리의 통합 크기(LUFS)와 최고 크기(dBTP). 검사·교차검증 기록용."""
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-map", "0:a:0",
                        "-af", "ebur128=peak=true", "-f", "null", "-"], capture_output=True, text=True)
    i = re.findall(r"I:\s+(-?[\d.]+|-inf) LUFS", r.stderr)
    tp = re.findall(r"Peak:\s+(-?[\d.]+|-inf) dBFS", r.stderr)
    return {"lufs": float(i[-1]) if i else None, "true_peak": float(tp[-1]) if tp else None}
