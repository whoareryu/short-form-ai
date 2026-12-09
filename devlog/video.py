"""정지 장면들을 짧은 페이드로 잇고 배경음악을 붙이는 FFmpeg 명령."""

from pathlib import Path

from render.compose import THREADS, video_encoder

FPS = 30
LOUDNESS = -16  # 대사가 없는 배경음악만 있는 영상: 휴대폰에서 적당히 들리는 크기(LUFS)
FADE_IN, FADE_OUT = 0.5, 1.5


def total(durations: list[float], fade: float) -> float:
    return sum(durations) - (len(durations) - 1) * fade


def build_command(stills: list[Path], durations: list[float], fade: float, music: Path, music_start: float,
                  out: Path) -> list[str]:
    """stills[i]를 durations[i]초씩 보여 주고 이웃 장면은 fade초 겹쳐 페이드로 바꾼다."""
    length = total(durations, fade)
    cmd = ["ffmpeg", "-v", "error", "-y", "-threads", THREADS]
    for still, d in zip(stills, durations):
        cmd += ["-loop", "1", "-framerate", str(FPS), "-t", f"{d:.3f}", "-i", str(still)]
    cmd += ["-ss", f"{music_start:.3f}", "-i", str(music)]
    graph = [f"[{i}:v]format=yuv420p,setsar=1[s{i}]" for i in range(len(stills))]
    last, at = "s0", 0.0
    for i in range(1, len(stills)):
        at += durations[i - 1] - fade
        graph.append(f"[{last}][s{i}]xfade=transition=fade:duration={fade:.3f}:offset={at:.3f}[x{i}]")
        last = f"x{i}"
    graph.append(f"[{last}]format=yuv420p[vout]")
    graph.append(f"[{len(stills)}:a]atrim=0:{length:.3f},asetpts=PTS-STARTPTS,"
                 f"loudnorm=I={LOUDNESS}:TP=-1.5:LRA=11,aresample=48000,"
                 f"afade=t=in:d={FADE_IN},afade=t=out:st={length - FADE_OUT:.3f}:d={FADE_OUT}[aout]")
    return cmd + ["-filter_complex", ";".join(graph), "-filter_complex_threads", THREADS,
                  "-map", "[vout]", "-map", "[aout]", *video_encoder(), "-b:v", "8M", "-r", str(FPS),
                  "-c:a", "aac", "-b:a", "192k", "-t", f"{length:.3f}", "-movflags", "+faststart", str(out)]
