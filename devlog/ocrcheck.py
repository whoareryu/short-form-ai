"""화면 글자 OCR 대조(2026-12-17 사용자 결정): 장면마다 프레임을 뽑아 글자를 읽고 대본(timeline의 그 구간 글)과 맞춰 본다.

codex가 같은 글자를 다르다고 짚는 오판이 있어, 대본과 화면 글자가 같은지는 기계가 정한다. 불일치는 그 자체로 실패다.
- OCR: RapidOCR(PP-OCRv5 한국어 인식 모델, ONNX, CPU). 방향 분류기는 끈다(가로 자막을 뒤집어 읽는 일이 있다).
  모델은 처음 쓸 때 RapidOCR가 내려받고 sha256을 확인한다.
- 정규화: NFC, 소문자, 글자·숫자만 남긴다(공백·문장 부호·줄바꿈을 뺀다).
- 점수: 기대 글자 가운데 화면에서 읽은 글(그 프레임의 모든 줄을 위에서 아래로 이은 것)과 순서대로 맞는 글자 비율
  (difflib 일치 구간 합 / 기대 글자 수). 배지처럼 화면에 더 있는 글은 깎지 않는다.
- 장면마다 SAMPLES 자리에서 뽑아(페이드 구간은 뺀다) 가장 높은 점수를 쓴다(1.0이면 그만 뽑는다). THRESHOLD 미만이면
  불일치. 영상이 그 장면 전에 끝나도 불일치.
- OCR 실행이 실패하면 OcrError(올리지 않는다).
"""

import subprocess
import tempfile
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path

THRESHOLD = 0.8  # 근거는 docs/design/devlog-shorts.md 10절(견본 네 편 실제 최저 0.92, 다른 문장 최고 0.5)
SAMPLES = (0.45, 0.65, 0.85)  # 장면 안 위치(비율). 글자가 튀어나오는 첫머리는 피한다
SKIP = {"끝 화면(일차·계정)"}  # 화면 글이 아니라 설명인 timeline 항목(개발 일지 끝 화면)

Reader = Callable[[Path], list[str]]


class OcrError(RuntimeError):
    """OCR을 실행하지 못했다(올리지 않는다)."""


@dataclass
class SceneCheck:
    scene: int  # timeline의 n번째(1부터)
    at: float  # 가장 잘 맞은 프레임 시각
    expected: str
    seen: str
    score: float

    @property
    def ok(self) -> bool:
        return self.score >= THRESHOLD


def normalize(text: str) -> str:
    return "".join(ch for ch in unicodedata.normalize("NFC", text).lower() if ch.isalnum())


def score(expected: str, seen: str) -> float:
    e, s = normalize(expected), normalize(seen)
    if not e:
        return 1.0
    matched = sum(b.size for b in SequenceMatcher(None, e, s, autojunk=False).get_matching_blocks())
    return matched / len(e)


_engine = None


def rapidocr_read(png: Path) -> list[str]:
    """RapidOCR로 읽은 줄들(위에서 아래로). 엔진은 한 번 만들어 둔다."""
    global _engine
    if _engine is None:
        from rapidocr import ModelType, OCRVersion, RapidOCR

        _engine = RapidOCR(params={"Rec.lang_type": "korean", "Rec.ocr_version": OCRVersion.PPOCRV5,
                                   "Rec.model_type": ModelType.MOBILE, "Global.use_cls": False,
                                   "Global.log_level": "warning"})
    result = _engine(str(png))
    return [str(t) for t in (result.txts or ())]


def frame_times(scene: dict, total: float, fades: list[tuple[float, float]]) -> list[float]:
    a, b = max(float(scene["from"]), 0.0), min(float(scene["to"]), total - 0.05)
    if b <= a:
        return []
    times = [round(a + (b - a) * f, 2) for f in SAMPLES]
    clear = [t for t in times if not any(x <= t < y for x, y in fades)]
    return clear or [round((a + b) / 2, 2)]


def check(video: Path, timeline: list[dict], total: float, fades: list[tuple[float, float]] = (),
          read: Reader | None = None) -> list[SceneCheck]:
    """timeline 장면마다 가장 잘 맞은 프레임의 결과. 읽기·프레임 뽑기가 실패하면 OcrError."""
    read = read or rapidocr_read
    out = []
    with tempfile.TemporaryDirectory(prefix="cutpick-ocr-") as tmp:
        for n, scene in enumerate(timeline, 1):
            expected = str(scene.get("text") or "")
            if not normalize(expected) or expected in SKIP:
                continue
            best = None
            for t in frame_times(scene, total, fades):
                png = Path(tmp) / f"{n}-{t:.2f}.png"
                try:
                    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{t:.2f}", "-i", str(video),
                                    "-frames:v", "1", str(png)], check=True, capture_output=True)
                    seen = " / ".join(read(png))
                except Exception as e:  # 어떤 실패도 통과로 새지 않게
                    raise OcrError(f"OCR 실패({t:.2f}초): {type(e).__name__}: {e}") from None
                got = SceneCheck(n, t, expected, seen, round(score(expected, seen), 3))
                if best is None or got.score > best.score:
                    best = got
                if best.score == 1.0:  # 기준만 넘으면 멈추지 않는다(오독 한 글자를 남기지 않게 더 본다)
                    break
            out.append(best or SceneCheck(n, float(scene["from"]), expected, "(영상이 이 장면 전에 끝난다)", 0.0))
    return out


def issues(checks: list[SceneCheck]) -> list[str]:
    return [f"[글자·OCR] {c.at:.1f}초(#{c.scene}) 화면 글이 대본과 다르다. 대본: '{c.expected.replace(chr(10), ' ')}' / "
            f"화면에서 읽은 글: '{c.seen[:80]}'(일치 {c.score:.2f}, 기준 {THRESHOLD}). 화면 자막을 대본과 맞춘다."
            for c in checks if not c.ok]
