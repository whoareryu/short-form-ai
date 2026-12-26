"""사진 홍보 영상: 장면 사진 1080×1920 만들기, 훅·문구·끝 카드 PNG, FFmpeg 명령(docs/design/promo-video.md 7장).

시간표는 훅(hook_seconds, 없으면 1.5초, 첫 장면 사진 위에 훅 띠) → 장면들(각 seconds) → 끝 카드(end_card.seconds,
없으면 2.5초, 마지막 장면 사진 위). 첫 장면 문구는 훅이 끝난 뒤에 뜬다. AI 음성이 있으면 훅 문구와 각 문구를 뜬 뒤
VOICE_DELAY에 읽고(docs/design/promo-curiosity.md 4.1), 배경음악은 음성을 기준으로 줄인다. 그래서 첫 장면은
훅만큼, 마지막 장면은 끝 카드만큼 길게 보여 준다. 장면 사이는 0.3초 xfade로 겹치는데, 전체 길이가 줄지 않도록 앞 장면
입력을 0.3초 더 길게 넣는다. 움직임은 zoompan(30fps)이고, 2배로 키운 뒤 잘라 정수 좌표 떨림을 줄인다.
첫 화면이 한 사진으로 3초 넘게 멈춰 보이지 않게, 첫 장면은 RECUT초(훅이 더 짧으면 훅 끝)에 같은 사진을 다른 구도
(화면을 채운 사진은 REFRAME배로 키워 위쪽을 잡고, 바탕 위 가로·정사각 사진은 잘리지 않게 SHRINK배로 줄임)로 바로
잘라 잇는다. 다른 구도에서 훅이 얼굴을 가리게 되면 훅이 끝난 뒤에 바꾼다. 앞 장면과 같은 사진을 쓰는 장면도 앞 장면
끝 구도와 다른 구도로 둔다.
"""

from collections.abc import Callable
from pathlib import Path

from PIL import Image, ImageOps

from render.compose import FG_BOTTOM, FG_TOP, THREADS, _finish, _num, video_encoder
from render.overlays import HOOK_BAND, SUB_TOP, H, W
from render.reelstyle import (BOTTOM_CENTER, DECK, HOOK_TOP_MIN, MARGIN, TAG_STEP, TAG_TOP, TOP_CENTER, caption_cues,
                              caption_png, end_card_png, hook_png, tag_png)
from tts.fit import END_CARD_DEFAULT, HOOK_DEFAULT, VOICE_DELAY, end_card_line

FPS = 30
FADE = 0.3  # 장면 사이 xfade
ZOOM = 0.12  # 확대 1.0 → 1.12
PAN = 0.08  # 이동 폭: 화면 폭의 8%
PORTRAIT_MAX = 3 / 4  # 가로/세로가 이 값 이하(휴대폰 세로 사진 3:4까지)면 가운데를 잘라 채운다
LOUDNESS = -16  # 전체 소리(LUFS, devlog/video.py와 같다)
MUSIC_FADE_IN, MUSIC_FADE_OUT = 0.5, 1.5
MUSIC_UNDER_VOICE = 0.5  # 음성과 섞을 때 음악 크기(시험본 sample-F1 값)
VOICE_GAIN = 1.6
DUCK = "sidechaincompress=threshold=0.03:ratio=8:attack=20:release=400"  # 음성이 나올 때 음악을 줄인다(시험본 값)
RECUT = 1.5  # 첫 장면을 이 시각 안에 다른 구도로 자른다(첫 2초에 움직임)
REFRAME = 1.3  # 다른 구도: 화면을 채운 사진은 이만큼 키워 잘라 낸다
SHRINK = 0.9  # 다른 구도: 바탕 위에 통째로 둔 사진(가로·정사각)은 잘리지 않게 화면째 이만큼 줄인다
MOTIONS = ["zoom_in", "zoom_out", "pan_left", "pan_right", "pan_up", "pan_down", "static"]


def scene_frame(photo: Path, dest: Path) -> Path:
    """EXIF 회전을 반영해 1080×1920 PNG로. 세로에 가까우면 가운데를 잘라 채우고, 아니면 어두운 미리보기 바탕(#0B0F17,
    서비스 화면과 같은 값) 위 훅 자리와 자막 영역 사이(y 460~1280)에 통째로 둔다. 같은 사진을 흐려 깔지 않는다.
    투명한 곳은 흰색이다."""
    with Image.open(photo) as raw:
        img = ImageOps.exif_transpose(raw).convert("RGBA")
    white = Image.new("RGBA", img.size, (255, 255, 255, 255))
    white.alpha_composite(img)
    img = white.convert("RGB")
    if img.width <= img.height * PORTRAIT_MAX:
        frame = ImageOps.fit(img, (W, H), Image.Resampling.LANCZOS)
    else:
        frame = Image.new("RGB", (W, H), DECK)
        fg = ImageOps.contain(img, (W, FG_BOTTOM - FG_TOP), Image.Resampling.LANCZOS)
        frame.paste(fg, ((W - fg.width) // 2, min(max((H - fg.height) // 2, FG_TOP), FG_BOTTOM - fg.height)))
    frame.save(dest)
    return dest


FACE_SCALES = (1.0, 0.25)  # 원래 크기와 1/4: 화면을 거의 채운 큰 얼굴은 줄여야 잡힌다(가상 영화 스틸 2026-12-15)
FACE_PAD = 0.25  # 위가 잘린 얼굴도 잡히도록 위에 덧대는 빈 칸(높이 비율)
FACE_MIN = H // 20  # 이보다 작은 얼굴(먼 배경 사람)은 피하지 않는다(화면 높이의 5%, 96px)
FACE_MARGIN = 0.15  # 점 범위 위아래로 더 피하는 폭(얼굴 상자 높이 비율)
EYE_WEIGHT = 10  # 눈을 가리는 것은 얼굴 다른 곳을 가리는 것보다 이만큼 나쁘다
BAND_STEP = 20

Face = tuple[tuple[float, float], tuple[float, float]]  # (눈·코·입 범위, 눈 범위), 화면 y 기준 ± 여유


def face_spans(frame: Path) -> list[Face]:
    """장면 화면에서 얼굴마다 가리면 안 되는 세로 범위. cv2나 YuNet 모델이 없으면 빈 목록."""
    from faces.models import MIN_SCORE, MODEL_DIR, YUNET

    try:
        import cv2
    except ImportError:
        return []
    if not (MODEL_DIR / YUNET).is_file():
        return []
    detector = cv2.FaceDetectorYN.create(str(MODEL_DIR / YUNET), "", (320, 320), MIN_SCORE)
    bgr = cv2.imread(str(frame))
    faces = []
    for scale in FACE_SCALES:
        img = bgr if scale == 1 else cv2.resize(bgr, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
        pad = int(img.shape[0] * FACE_PAD)
        img = cv2.copyMakeBorder(img, pad, 0, 0, 0, cv2.BORDER_CONSTANT)
        detector.setInputSize((img.shape[1], img.shape[0]))
        _, found = detector.detect(img)
        for f in [] if found is None else found:  # x, y, w, h, 오른눈·왼눈·코·입 양끝 (x, y), 점수
            if f[3] / scale < FACE_MIN:
                continue
            m = FACE_MARGIN * f[3]
            to_frame = lambda a, b: ((float(a) - m - pad) / scale, (float(b) + m - pad) / scale)  # noqa: E731
            faces.append((to_frame(min(f[5:14:2]), max(f[5:14:2])), to_frame(min(f[5], f[7]), max(f[5], f[7]))))
    return faces


def hook_band_top(faces: list[Face], motion: str) -> int:
    """훅 띠 윗변. 위쪽 기본 자리(HOOK_BAND)부터 자막 영역(SUB_TOP) 바로 위까지 중에서 얼굴을 가장 덜 가리는 곳
    (눈은 EYE_WEIGHT배로 센다), 같으면 위쪽. 첫 장면 움직임(확대 1.12배, 이동)으로 얼굴이 옮겨 가는 자리도 피한다."""
    zooms = (1.0,) if motion == "static" else (1.0, 1 + ZOOM)
    shift = 0 if motion == "static" else PAN * W / 2 * (1 + ZOOM)

    def moved(a: float, b: float) -> tuple[float, float]:
        ends = [H / 2 + (y - H / 2) * z for y in (a, b) for z in zooms]
        return min(ends) - shift, max(ends) + shift

    spans = [(moved(*face), moved(*eyes)) for face, eyes in faces]
    height = HOOK_BAND[1] - HOOK_BAND[0]

    def cost(top: int) -> float:
        start = max(top, HOOK_TOP_MIN)  # 훅 글자는 인스타 위 UI를 피해 여기부터 그린다(render.reelstyle.hook_png)

        def cover(a: float, b: float) -> float:
            return max(0.0, min(b, start + height) - max(a, start))

        return sum(cover(*face) + EYE_WEIGHT * cover(*eyes) for face, eyes in spans)

    return min(range(HOOK_BAND[0], SUB_TOP - height + 1, BAND_STEP), key=lambda top: (cost(top), top))


def _end_card_seconds(storyboard: dict) -> float:
    return float(storyboard["end_card"].get("seconds", END_CARD_DEFAULT))


def _hook_seconds(storyboard: dict) -> float:
    return float(storyboard.get("hook_seconds", HOOK_DEFAULT))


def _lengths(storyboard: dict) -> list[float]:
    """장면마다 화면에 보이는 길이. 첫 장면에 훅, 마지막 장면에 끝 카드 시간을 더한다."""
    lengths = [float(s["seconds"]) for s in storyboard["scenes"]]
    lengths[0] += _hook_seconds(storyboard)
    lengths[-1] += _end_card_seconds(storyboard)
    return lengths


def total_seconds(storyboard: dict) -> float:
    return sum(_lengths(storyboard))


def narration_plan(storyboard: dict) -> list[tuple[str, float, float, float]]:
    """읽을 문장마다 (문장, 문구가 뜨는 초, 음성 시작 초, 그 훅·장면·끝 카드가 끝나는 초). 첫 항목은 훅 문구,
    빈 문구 장면은 뺀다."""
    at = _hook_seconds(storyboard)
    plan = [(storyboard["hook_title"], 0.0, VOICE_DELAY, at)]
    for scene in storyboard["scenes"]:
        start, at = at, at + scene["seconds"]
        if scene["caption"].strip():
            plan.append((scene["caption"], start, start + VOICE_DELAY, at))
    plan.append((end_card_line(storyboard["end_card"]), at, at + VOICE_DELAY, at + _end_card_seconds(storyboard)))
    return plan


def promo_overlays(storyboard: dict, work: Path, voice_seconds: Callable[[str], float] | None = None,
                   first_frame: Path | None = None, credit: str = "") -> list[tuple[Path, float, float]]:
    """훅 띠(0~훅 길이), 장면 문구(첫 장면도 훅 뒤부터, 빈 문구는 뺀다), 끝 카드 PNG와 시간 구간.
    voice_seconds(문장 → 음성 길이)를 주면 문구를 음성 구간에 맞춘 조각으로 나눠 띄우고 "AI 음성" 표시를 내내 띄운다.
    first_frame(첫 장면 화면)을 주면 훅 띠를 그 화면의 얼굴을 피하는 높이로 옮긴다(hook_band_top).
    credit(CC BY 배경음악 출처 표기)은 끝 카드 아래 줄에 적는다."""
    top = HOOK_BAND[0]
    if first_frame is not None:
        top = hook_band_top(face_spans(first_frame), storyboard["scenes"][0]["motion"])
    overlays = [(hook_png(storyboard["hook_title"], work / "hook.png", top), 0.0, _hook_seconds(storyboard))]
    scenes = [(i, s) for i, s in enumerate(storyboard["scenes"]) if s["caption"].strip()]
    for (i, scene), (text, start, voice_start, end) in zip(scenes, narration_plan(storyboard)[1:]):
        center = TOP_CENTER if scene["caption_at"] == "top" else BOTTOM_CENTER
        if voice_seconds is None:  # 한 줄 조각으로 장면 시간을 글자 수 비율로 나눈다(한 조각이면 이름 caption-i)
            cues = caption_cues(text, start, end)
            for k, cue in enumerate(cues):
                name = f"caption-{i}.png" if len(cues) == 1 else f"caption-{i}-{k}.png"
                overlays.append((caption_png(cue.text, [], work / name, center), cue.start, cue.end))
            continue
        cues = caption_cues(text, voice_start, voice_start + voice_seconds(text))
        for k, cue in enumerate(cues):  # 첫 조각은 문구가 뜨는 때부터, 마지막 조각은 장면 끝까지
            overlays.append((caption_png(cue.text, cue.emphasis_words, work / f"caption-{i}-{k}.png", center),
                             start if k == 0 else cue.start, end if k == len(cues) - 1 else cue.end))
    card = storyboard["end_card"]
    total = total_seconds(storyboard)
    overlays.append((end_card_png(card["title"], card["cta"], work / "end.png", credit),
                     total - _end_card_seconds(storyboard), total))
    if voice_seconds is not None:
        overlays.append((tag_png("AI 음성", work / "ai-voice.png", TAG_TOP + TAG_STEP, left=MARGIN), 0.0, total))
    return overlays


def _zoompan(motion: str, frames: int) -> str:
    """frames장 동안 확대(1.0↔1.12)하거나, 1.12배로 키운 채 화면 폭의 8%만큼 옮긴다."""
    p = f"on/{max(frames - 1, 1)}"
    zoom = {"zoom_in": f"1+{ZOOM}*{p}", "zoom_out": f"{1 + ZOOM}-{ZOOM}*{p}", "static": "1"}.get(motion, f"{1 + ZOOM}")
    x, y = "(iw-iw/zoom)/2", "(ih-ih/zoom)/2"
    shift = f"{PAN}*iw*({p}-0.5)"
    if motion == "pan_right":
        x += f"+{shift}"
    elif motion == "pan_left":
        x += f"-{shift}"
    elif motion == "pan_down":
        y += f"+{shift}"
    elif motion == "pan_up":
        y += f"-{shift}"
    return f"zoompan=z='{zoom}':x='{x}':y='{y}':d={frames}:s={W}x{H}:fps={FPS}"


def _fills(frame: Path) -> bool:
    """scene_frame이 사진으로 화면을 채웠는가(네 귀퉁이가 미리보기 바탕색이 아니다). 그림을 못 열면 채운 것으로 본다."""
    try:
        with Image.open(frame) as img:
            rgb = img.convert("RGB")
            corners = ((0, 0), (rgb.width - 1, 0), (0, rgb.height - 1), (rgb.width - 1, rgb.height - 1))
            return any(rgb.getpixel(c) != DECK for c in corners)
    except OSError:
        return True


def _reframe(fills: bool) -> str:
    """같은 사진의 다른 구도. 화면을 채운 사진은 REFRAME배로 키운 만큼 잘라 내되 가운데보다 조금 위(상품 윗부분)를
    잡는다. 바탕 위에 통째로 둔 사진(가로·정사각)은 키우면 좌우가 잘리므로 화면째 SHRINK배로 줄여 바탕을 넓힌다."""
    if fills:
        return f"crop=iw/{REFRAME}:ih/{REFRAME}:(iw-iw/{REFRAME})/2:(ih-ih/{REFRAME})*0.35,"
    w, h = round(W * SHRINK / 2) * 2, round(H * SHRINK / 2) * 2
    return f"scale={w}:{h},pad={W}:{H}:(ow-iw)/2:(oh-ih)/2:color=0x{bytes(DECK).hex()},"


def _reframed_y(y: float, fills: bool) -> float:
    """다른 구도(_reframe)에서 화면 y가 옮겨 가는 자리."""
    if fills:
        return (y - (H - H / REFRAME) * 0.35) * REFRAME
    return H / 2 + (y - H / 2) * SHRINK


def _hook_clear_after_recut(frame: Path, motion: str, fills: bool) -> bool:
    """훅이 아직 떠 있는 동안 다른 구도로 바꿔도 훅 띠(hook_band_top이 고른 자리)가 얼굴을 새로 가리지 않는가."""
    faces = face_spans(frame) if frame.is_file() else []
    if not faces:
        return True
    start = max(hook_band_top(faces, motion), HOOK_TOP_MIN)
    end = start + HOOK_BAND[1] - HOOK_BAND[0]
    slack = 0 if motion == "static" else PAN * W / 2 * (1 + ZOOM)
    for (a, b), _ in faces:
        top, bottom = _reframed_y(a, fills) - slack, _reframed_y(b, fills) + slack
        if top < end and bottom > start:
            return False
    return True


def _shot(src: str, motion: str, frames: int, reframed: bool, label: str, fills: bool = True) -> str:
    return (f"{src}{_reframe(fills) if reframed else ''}scale={2 * W}:{2 * H},{_zoompan(motion, frames)},"
            f"setsar=1,format=yuv420p[{label}]")


def build_promo_command(storyboard: dict, frames: list[Path], overlays: list[tuple[Path, float, float]],
                        music: tuple[Path, float] | None, out: Path,
                        narration: list[tuple[Path, float]] = (), voice_out: Path | None = None) -> list[str]:
    """frames[n-1]은 사진 n의 장면 화면. music은 (곡, 시작 초), narration은 (음성 wav, 시작 초) 목록.
    음성이 있으면 음성을 모아 음악을 그 기준으로 줄이고 섞은 뒤 전체를 −16 LUFS로 맞춘다. 둘 다 없으면 무음 트랙.
    voice_out을 주면 섞기 전 음성만 모은 트랙(영상과 같은 시각)을 그 wav로도 쓴다(검사 도구 측정용, 결과에 넣지 않는다)."""
    scenes = storyboard["scenes"]
    lengths = _lengths(storyboard)
    total = sum(lengths)
    cmd = ["ffmpeg", "-v", "error", "-y", "-threads", THREADS]
    graph = []
    reframed = False  # 앞 장면이 끝날 때의 구도
    hook = _hook_seconds(storyboard)
    for i, (scene, length) in enumerate(zip(scenes, lengths)):
        frame = frames[scene["photo"] - 1]
        cmd += ["-i", str(frame)]
        fills = _fills(frame)
        count = round((length + (FADE if i < len(scenes) - 1 else 0.0)) * FPS)  # 다음 장면과 겹치는 만큼 더 넣는다
        cut = min(RECUT, hook)
        if i == 0 and cut < hook and not _hook_clear_after_recut(frame, scene["motion"], fills):
            cut = hook  # 다른 구도에서는 훅이 얼굴을 가린다: 훅이 끝난 뒤에 바꾼다
        cut = round(cut * FPS)
        if i == 0 and count - cut >= FPS:  # 훅 구간과 나머지를 다른 구도로 바로 잇는다
            graph += ["[0:v]split[h0][r0]", _shot("[h0]", scene["motion"], cut, False, "a0"),
                      _shot("[r0]", scene["motion"], count - cut, True, "b0", fills),
                      f"[a0][b0]concat=n=2:v=1:a=0,settb=1/{FPS}[s0]"]
            reframed = True
            continue
        reframed = i > 0 and scene["photo"] == scenes[i - 1]["photo"] and not reframed
        graph.append(_shot(f"[{i}:v]", scene["motion"], count, reframed, f"s{i}", fills))
    last, at = "s0", 0.0
    for i in range(1, len(scenes)):
        at += lengths[i - 1]
        pad = "base" if i == len(scenes) - 1 else f"x{i}"
        graph.append(f"[{last}][s{i}]xfade=transition=fade:duration={FADE}:offset={_num(at)}[{pad}]")
        last = pad
    if len(scenes) == 1:
        graph.append("[s0]null[base]")
    # 끝 카드 동안 뒤 장면을 흐려 안내 문구가 사진 속 글자·로고와 겹쳐 보이지 않게 한다
    graph.append(f"[base]boxblur=20:enable='gte(t,{_num(total - _end_card_seconds(storyboard))})'[o0]")
    for png, _, _ in overlays:
        cmd += ["-i", str(png)]
    graph = _finish(graph, overlays, len(scenes))
    audio = len(scenes) + len(overlays)  # 소리 입력 순서: 음악, 음성들
    if music:
        path, start = music
        cmd += ["-ss", _num(start), "-i", str(path)]
        under = f",volume={MUSIC_UNDER_VOICE},aformat=channel_layouts=stereo[mus]"  # 음성과 섞을 때는 낮춰 둔다
        graph.append(f"[{audio}:a]atrim=0:{_num(total)},asetpts=PTS-STARTPTS,"
                     f"loudnorm=I={LOUDNESS}:TP=-1.5:LRA=11,aresample=48000,"
                     f"afade=t=in:d={MUSIC_FADE_IN},afade=t=out:st={_num(total - MUSIC_FADE_OUT)}:d={MUSIC_FADE_OUT}"
                     + (under if narration else "[aout]"))
    if narration:
        first = audio + (1 if music else 0)
        for k, (wav, start) in enumerate(narration):
            cmd += ["-i", str(wav)]
            graph.append(f"[{first + k}:a]aresample=48000,adelay=delays={round(start * 1000)}:all=1[n{k}]")
        graph.append(f"{''.join(f'[n{k}]' for k in range(len(narration)))}amix=inputs={len(narration)}:normalize=0,"
                     f"volume={VOICE_GAIN},aformat=channel_layouts=stereo,apad,atrim=0:{_num(total)}"
                     + ("[voice0];[voice0]asplit[voice][vtrack]" if voice_out else "[voice]"))
        done = f"loudnorm=I={LOUDNESS}:TP=-1.5,aresample=48000[aout]"
        if music:
            graph += ["[voice]asplit[nar][key]", f"[mus][key]{DUCK}[duck]",
                      f"[duck][nar]amix=inputs=2:normalize=0,{done}"]
        else:
            graph.append(f"[voice]{done}")
    elif not music:
        cmd += ["-f", "lavfi", "-t", _num(total), "-i", "anullsrc=r=48000:cl=stereo"]
        graph.append(f"[{audio}:a]anull[aout]")
    extra = ["-map", "[vtrack]", "-c:a", "pcm_s16le", "-t", _num(total), str(voice_out)] if narration and voice_out \
        else []
    return cmd + ["-filter_complex", ";".join(graph), "-filter_complex_threads", THREADS,
                  "-map", "[vout]", "-map", "[aout]", *video_encoder(), "-b:v", "8M", "-r", str(FPS),
                  "-c:a", "aac", "-b:a", "192k", "-t", _num(total), "-map_metadata", "-1", "-movflags", "+faststart",
                  str(out), *extra]
