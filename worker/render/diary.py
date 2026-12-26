"""영상 여행일지·브이로그의 FFmpeg 명령(계약 docs/spec/editing-worker-contract.md 3장·5장).

- `strip_clip_command`: 원본 클립의 메타를 지운 사본(영상·소리 스트림 하나씩만, 다시 인코딩 없이, 회전은 유지).
- `clean_scene_command`: render_short가 만든 장면을 clean 장면 형식(1080×1920 30fps 고정, SDR, AAC 48kHz 스테레오, 소리가
  없으면 무음 트랙)으로 맞춘다.
- `photo_scene_command`: 흐린 clean 사진 화면을 zoompan 장면 mp4(무음 트랙)로.
- `diary_command`: clean 장면을 하드컷으로 잇고 훅 띠(첫 장면 min(2초, 길이)), 장면 문구, 끝 카드(마지막 프레임을 늘려
  흐린 위)를 덧씌운다. 소리는 장면 sound가 original이면 원래 소리를 켜고 배경음악을 MUSIC_UNDER_ORIGINAL로 줄인 뒤 원래
  소리 기준 사이드체인으로 한 번 더 누르고, music이면 원래 소리를 끈다. 전체 −16 LUFS.
모든 출력은 입력 메타데이터·챕터를 옮기지 않는다(-map_metadata -1 -map_chapters -1).
"""

from pathlib import Path

from media.probe import SOURCE_INPUT
from render.compose import THREADS, _finish, _num, video_encoder
from render.overlays import HOOK_BAND, H, W
from render.promo import DUCK, LOUDNESS, MUSIC_FADE_IN, MUSIC_FADE_OUT, _zoompan
from render.reelstyle import BOTTOM_CENTER, TOP_CENTER, caption_cues, caption_png, end_card_png, hook_png

FPS = 30
RATE = 48000
HOOK_SECONDS = 2.0  # 첫 장면 위 훅 띠 길이(장면이 더 짧으면 장면 길이)
MUSIC_UNDER_ORIGINAL = 0.25  # 원래 소리 장면에서 배경음악 크기
END_BLUR = "boxblur=20"
NO_META = ["-map_metadata", "-1", "-map_chapters", "-1"]
AUDIO_OUT = ["-c:a", "aac", "-b:a", "192k", "-ar", str(RATE), "-ac", "2"]


def strip_clip_command(src: Path, dest: Path) -> list[str]:
    """메타를 지운 사본. 위치 데이터 스트림·자막·챕터는 옮기지 않는다. 회전(표시 행렬)은 스트림 정보라 남는다."""
    return ["ffmpeg", "-v", "error", "-y", *SOURCE_INPUT, "-i", str(src), "-map", "0:v:0", "-map", "0:a:0?",
            "-c", "copy", *NO_META, str(dest)]


def clean_scene_command(src: Path, seconds: float, has_audio: bool, out: Path) -> list[str]:
    cmd = ["ffmpeg", "-v", "error", "-y", "-threads", THREADS, "-i", str(src)]
    if not has_audio:
        cmd += ["-f", "lavfi", "-i", f"anullsrc=r={RATE}:cl=stereo"]
    graph = (f"[0:v]fps={FPS},trim=0:{_num(seconds)},setpts=PTS-STARTPTS,scale={W}:{H},setsar=1,format=yuv420p[v];"
             f"[{0 if has_audio else 1}:a]aresample={RATE},aformat=channel_layouts=stereo,apad,"
             f"atrim=0:{_num(seconds)},asetpts=PTS-STARTPTS[a]")
    return cmd + ["-filter_complex", graph, "-map", "[v]", "-map", "[a]", *video_encoder(), "-b:v", "8M",
                  "-r", str(FPS), *AUDIO_OUT, "-t", _num(seconds), *NO_META, "-movflags", "+faststart", str(out)]


def photo_scene_command(frame: Path, motion: str, seconds: float, out: Path) -> list[str]:
    graph = (f"[0:v]scale={2 * W}:{2 * H},{_zoompan(motion, round(seconds * FPS))},setsar=1,format=yuv420p[v]")
    return ["ffmpeg", "-v", "error", "-y", "-threads", THREADS, "-i", str(frame),
            "-f", "lavfi", "-i", f"anullsrc=r={RATE}:cl=stereo", "-filter_complex", graph,
            "-map", "[v]", "-map", "1:a", *video_encoder(), "-b:v", "8M", "-r", str(FPS), *AUDIO_OUT,
            "-t", _num(seconds), *NO_META, "-movflags", "+faststart", str(out)]


def _lengths(storyboard: dict) -> list[float]:
    return [s["end"] - s["start"] for s in storyboard["scenes"]]


def end_card_seconds(storyboard: dict) -> float:
    return float(storyboard["end_card"].get("seconds", 2.5))


def total_seconds(storyboard: dict) -> float:
    return sum(_lengths(storyboard)) + end_card_seconds(storyboard)


def diary_overlays(storyboard: dict, work: Path, credit: str = "") -> list[tuple[Path, float, float]]:
    """훅 띠(0~min(2초, 첫 장면)), 장면 문구(첫 장면은 훅 뒤부터, 빈 문구는 뺀다), 끝 카드 PNG와 시간 구간.
    credit(CC BY 배경음악 출처 표기)은 끝 카드 아래 줄에 적는다."""
    lengths = _lengths(storyboard)
    hook_end = min(HOOK_SECONDS, lengths[0])
    overlays = [(hook_png(storyboard["hook_title"], work / "hook.png", HOOK_BAND[0]), 0.0, hook_end)]
    at = 0.0
    for k, (scene, length) in enumerate(zip(storyboard["scenes"], lengths)):
        start, end = (at + hook_end if k == 0 else at), at + length
        at = end
        if not scene["caption"].strip() or end - start <= 0:
            continue
        center = TOP_CENTER if scene["caption_at"] == "top" else BOTTOM_CENTER
        cues = caption_cues(scene["caption"], start, end)  # 한 줄 조각으로 장면 시간을 나눈다(한 조각이면 이름 caption-k)
        for j, cue in enumerate(cues):
            name = f"caption-{k}.png" if len(cues) == 1 else f"caption-{k}-{j}.png"
            overlays.append((caption_png(cue.text, [], work / name, center), cue.start, cue.end))
    card = storyboard["end_card"]
    overlays.append((end_card_png(card["title"], card["cta"], work / "end.png", credit), at,
                     at + end_card_seconds(storyboard)))
    return overlays


def _between(spans: list[tuple[float, float]]) -> str:
    return "+".join(f"between(t,{_num(a)},{_num(b)})" for a, b in spans) or "0"


def diary_command(storyboard: dict, scenes: list[Path], overlays: list[tuple[Path, float, float]],
                  music: tuple[Path, float], out: Path) -> list[str]:
    """scenes[k]는 장면 k의 clean 장면 mp4(소리 트랙 있음). music은 (곡, 시작 초)이고 반드시 있어야 한다."""
    lengths = _lengths(storyboard)
    scenes_end = sum(lengths)
    total = total_seconds(storyboard)
    cmd = ["ffmpeg", "-v", "error", "-y", "-threads", THREADS]
    graph, pads, original = [], "", []
    at = 0.0
    for k, (scene, length, path) in enumerate(zip(storyboard["scenes"], lengths, scenes)):
        cmd += ["-i", str(path)]
        on = scene["sound"] == "original"
        if on:
            original.append((at, at + length))
        at += length
        graph.append(f"[{k}:v]trim=0:{_num(length)},setpts=PTS-STARTPTS,fps={FPS},scale={W}:{H},setsar=1,"
                     f"format=yuv420p[v{k}]")
        graph.append(f"[{k}:a]aresample={RATE},aformat=channel_layouts=stereo,apad,atrim=0:{_num(length)},"
                     f"asetpts=PTS-STARTPTS{'' if on else ',volume=0'}[a{k}]")
        pads += f"[v{k}][a{k}]"
    graph.append(f"{pads}concat=n={len(lengths)}:v=1:a=1[vcat][acat]")
    # 끝 카드: 마지막 프레임을 늘리고 흐린 위에 카드를 얹는다
    graph.append(f"[vcat]tpad=stop_mode=clone:stop_duration={_num(end_card_seconds(storyboard))},"
                 f"{END_BLUR}:enable='gte(t,{_num(scenes_end)})'[o0]")
    for png, _, _ in overlays:
        cmd += ["-i", str(png)]
    graph = _finish(graph, overlays, len(lengths))
    path, start = music
    cmd += ["-ss", _num(start), "-i", str(path)]
    m = len(lengths) + len(overlays)
    graph.append(f"[acat]apad,atrim=0:{_num(total)},asplit[orig][key]")
    graph.append(f"[{m}:a]atrim=0:{_num(total)},asetpts=PTS-STARTPTS,loudnorm=I={LOUDNESS}:TP=-1.5:LRA=11,"
                 f"aresample={RATE},aformat=channel_layouts=stereo,apad,atrim=0:{_num(total)},"
                 f"volume='if({_between(original)},{MUSIC_UNDER_ORIGINAL},1)':eval=frame,"
                 f"afade=t=in:d={MUSIC_FADE_IN},afade=t=out:st={_num(total - MUSIC_FADE_OUT)}:d={MUSIC_FADE_OUT}[mus]")
    graph.append(f"[mus][key]{DUCK}[duck]")
    graph.append(f"[duck][orig]amix=inputs=2:normalize=0,loudnorm=I={LOUDNESS}:TP=-1.5,aresample={RATE}[aout]")
    return cmd + ["-filter_complex", ";".join(graph), "-filter_complex_threads", THREADS,
                  "-map", "[vout]", "-map", "[aout]", *video_encoder(), "-b:v", "8M", "-r", str(FPS), *AUDIO_OUT,
                  "-t", _num(total), *NO_META, "-movflags", "+faststart", str(out)]
