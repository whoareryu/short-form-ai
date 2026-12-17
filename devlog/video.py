"""정지 장면들을 짧은 페이드로 잇고 음성을 깔는 FFmpeg 명령. 배경음악은 넣지 않는다(2026-12-17 사용자 결정).

효과음과 소리 크기(−14 LUFS)는 다 만든 뒤 worker `render.sfx.finish`가 붙인다(make.py).
"""

from pathlib import Path

from render.compose import THREADS, video_encoder

FPS = 30
W, H = 1080, 1920
PUSH, PUSH_SECONDS = 0.06, 2.0  # 첫 장면만 처음 2초 동안 6% 밀어 들어간다(정지 화면이라 첫 2초가 약하다는 교차검증 지적)


def push_in(label: str, out: str) -> str:
    """정지 장면을 가운데 기준으로 천천히 키운다(감속, PUSH_SECONDS 뒤 멈춤). 가장자리 3%만 잘려 글자 여백 안이다."""
    z = f"(1+{PUSH}*(1-pow(1-min(t/{PUSH_SECONDS},1),2)))"
    return (f"[{label}]scale=w='trunc({W}*{z}/2)*2':h='trunc({H}*{z}/2)*2':eval=frame,crop={W}:{H},"
            f"format=yuv420p,setsar=1[{out}]")


def total(durations: list[float], fade: float) -> float:
    return sum(durations) - (len(durations) - 1) * fade


def starts(durations: list[float], fade: float) -> list[float]:
    """장면마다 화면에 들어오기 시작하는 시각(앞 장면과 fade초 겹친다)."""
    out, at = [], 0.0
    for d in durations:
        out.append(at)
        at += d - fade
    return out


def build_command(stills: list[Path], durations: list[float], fade: float, narration: list[tuple[Path, float]],
                  out: Path) -> list[str]:
    """stills[i]를 durations[i]초씩 보여 주고 이웃 장면은 fade초 겹쳐 페이드로 바꾼다. narration은 (음성 wav, 시작 초),
    없으면 무음 트랙."""
    length = total(durations, fade)
    cmd = ["ffmpeg", "-v", "error", "-y", "-threads", THREADS]
    for still, d in zip(stills, durations):
        cmd += ["-loop", "1", "-framerate", str(FPS), "-t", f"{d:.3f}", "-i", str(still)]
    graph = [f"[{i}:v]format=yuv420p,setsar=1[s{i}]" for i in range(1, len(stills))]
    graph.insert(0, push_in("0:v", "s0"))
    last = "s0"
    for i, at in enumerate(starts(durations, fade)[1:], 1):
        graph.append(f"[{last}][s{i}]xfade=transition=fade:duration={fade:.3f}:offset={at:.3f}[x{i}]")
        last = f"x{i}"
    graph.append(f"[{last}]format=yuv420p[vout]")
    first = len(stills)
    if narration:
        for k, (wav, start) in enumerate(narration):
            cmd += ["-i", str(wav)]
            graph.append(f"[{first + k}:a]aresample=48000,adelay=delays={round(start * 1000)}:all=1[n{k}]")
        graph.append(f"{''.join(f'[n{k}]' for k in range(len(narration)))}amix=inputs={len(narration)}:normalize=0,"
                     f"aformat=channel_layouts=stereo,apad=whole_dur={length:.3f},atrim=0:{length:.3f}[aout]")
    else:
        cmd += ["-f", "lavfi", "-t", f"{length:.3f}", "-i", "anullsrc=r=48000:cl=stereo"]
        graph.append(f"[{first}:a]anull[aout]")
    return cmd + ["-filter_complex", ";".join(graph), "-filter_complex_threads", THREADS,
                  "-map", "[vout]", "-map", "[aout]", *video_encoder(), "-b:v", "8M", "-r", str(FPS),
                  "-c:a", "aac", "-b:a", "192k", "-t", f"{length:.3f}", "-movflags", "+faststart", str(out)]
