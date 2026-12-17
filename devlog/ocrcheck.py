"""화면 글자 OCR 대조(2026-12-17 사용자 결정): 장면마다 프레임을 뽑아 글자를 읽고 대본(timeline의 그 구간 글)과 맞춰 본다.

codex가 같은 글자를 다르다고 짚는 오판이 있어, 대본과 화면 글자가 같은지는 기계가 정한다. 불일치는 그 자체로 실패다.
- OCR: RapidOCR(PP-OCRv5 한국어 인식 모델, ONNX, CPU). 방향 분류기는 끈다(가로 자막을 뒤집어 읽는 일이 있다).
  모델은 처음 쓸 때 RapidOCR가 내려받고 sha256을 확인한다(배포 때 `python -m devlog.ocrcheck`로 미리 받는다).
- 정규화: NFC, 소문자, 글자·숫자만 남긴다(공백·문장 부호·줄바꿈을 뺀다).
- 점수는 자막 단위로 매긴다. 먼저 읽은 줄 가운데 그 줄 글자의 LINE_MIN 이상이 기대 문장에 순서대로 들어 있는 줄(그
  자막의 일부인 줄)만 남긴다. 배지·설명 카드·훅처럼 다른 글은 여기서 빠져 점수를 올리지 못한다. 남은 줄을 위에서
  아래로 이은 글과 기대 문장이 순서대로 맞는 글자 비율(difflib 일치 구간 합 / 기대 글자 수)이 점수다.
- 장면마다 SAMPLES 자리에서 뽑아(페이드 구간은 뺀다) 가장 높은 점수를 쓴다(1.0이면 그만 뽑는다). THRESHOLD 미만이면
  불일치. 영상이 그 장면 전에 끝나도 불일치.
- 오류 화면: 읽은 모든 프레임(장면 프레임 + 첫 2초와 영상 25·50·75% 자리)에서 오류 문구(ERROR_PHRASES, ERROR_CODE)가
  보이면 실패다(대본 자막의 일부인 줄은 뺀다). 깨진 화면 캡처('This page couldn't load')를 codex가 통과시킨 일이 있었다.
- OCR 실행이 실패하면 OcrError(올리지 않는다).
"""

import re
import subprocess
import sys
import tempfile
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from pathlib import Path

THRESHOLD = 0.8  # 근거는 docs/design/devlog-shorts.md 10절(견본 네 편으로 잰 실제 장면 최저·다른 문장 최고)
LINE_MIN = 0.6  # 읽은 한 줄이 그 자막의 일부로 셀 만큼 기대 문장에 들어 있는 비율
SAMPLES = (0.45, 0.65, 0.85)  # 장면 안 위치(비율). 글자가 튀어나오는 첫머리는 피한다
SCAN = (0.5, 1.5)  # 오류 화면만 보려고 더 읽는 초(첫 2초)
SCAN_AT = (0.25, 0.5, 0.75)  # 그리고 영상 길이의 이 비율 자리
SKIP = {"끝 화면(일차·계정)"}  # 화면 글이 아니라 설명인 timeline 항목(개발 일지 끝 화면)
ERROR_PHRASES = (  # 정규화한 글(공백·문장 부호 없음). OCR이 줄을 나눠 읽어도 잡히게 핵심만 둔다
    # 브라우저·Next.js 오류 화면
    "couldntload", "couldnotload", "applicationerror", "unhandledruntimeerror", "runtimeerror", "thispageisntworking",
    "pagenotfound", "pagecouldnotbefound", "internalservererror", "somethingwentwrong", "failedtoload",
    "reloadtotryagain", "errconnection", "errnamenotresolved", "thissitecantbereached",
    # 게이트웨이·Cloudflare Tunnel(Error 10xx는 ERROR_CODE)
    "badgateway", "serviceunavailable", "gatewaytimeout", "webserverisdown",
    # 우리 화면의 실패 문구(frontend FailedScreen·PhotoPromoScreen·UploadScreen·NotFound). 정상 화면에는 나오지 않는다
    "알수없는문제가생겼", "처리서버가응답하지않", "서버에연결할수없", "주소가잘못되었거나",
)
# 숫자 오류 코드: 404는 뒤에 Not Found·page·페이지 같은 맥락이 있거나 'Error 404'일 때만('테스트 404개 통과'는 아니다),
# Cloudflare는 'Error 10xx'(예: 1033 Tunnel 오류)
ERROR_CODE = re.compile(r"(?<![\d.,])404(?![\d.,])\s*[|:·\-]?\s*(?:not\s*found|this\s*page|page|페이지|error)"
                        r"|\berror\s*(?:404|5\d\d|10\d\d)\b", re.IGNORECASE)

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


@dataclass
class Report:
    scenes: list[SceneCheck] = field(default_factory=list)
    errors: list[tuple[float, str]] = field(default_factory=list)  # (초, 오류 문구가 읽힌 줄)


def normalize(text: str) -> str:
    return "".join(ch for ch in unicodedata.normalize("NFC", text).lower() if ch.isalnum())


def _matched(a: str, b: str) -> int:
    return sum(m.size for m in SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks())


def caption_lines(expected: str, lines: list[str]) -> list[str]:
    """읽은 줄 가운데 그 자막의 일부인 줄(줄 글자의 LINE_MIN 이상이 기대 문장에 순서대로 들어 있다)."""
    e = normalize(expected)
    return [line for line in lines if (n := normalize(line)) and _matched(n, e) / len(n) >= LINE_MIN]


def score(expected: str, lines: list[str]) -> float:
    e = normalize(expected)
    if not e:
        return 1.0
    return _matched(e, normalize("".join(caption_lines(expected, lines)))) / len(e)


def error_lines(lines: list[str], captions: list[str] = ()) -> list[str]:
    """웹 오류 문구가 읽힌 줄. 대본 자막의 일부인 줄은 뺀다(자막이 '404'를 말할 수도 있다)."""
    own = {line for c in captions if normalize(c) for line in caption_lines(c, lines)}
    return [line for line in lines if line not in own
            and (any(p in normalize(line) for p in ERROR_PHRASES) or ERROR_CODE.search(line))]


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


def scan_times(total: float) -> list[float]:
    return sorted({round(t, 2) for t in (*SCAN, *(total * f for f in SCAN_AT)) if t < total - 0.05})


def check(video: Path, timeline: list[dict], total: float, fades: list[tuple[float, float]] = (),
          read: Reader | None = None) -> Report:
    """timeline 장면마다 가장 잘 맞은 프레임의 결과와, 읽은 모든 프레임에서 찾은 오류 문구. 읽기·프레임 뽑기가
    실패하면 OcrError."""
    read = read or rapidocr_read
    captions = [str(sc.get("text") or "") for sc in timeline]
    report = Report()

    with tempfile.TemporaryDirectory(prefix="cutpick-ocr-") as tmp:
        def lines_at(tag: str, t: float) -> list[str]:
            png = Path(tmp) / f"{tag}-{t:.2f}.png"
            try:
                subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{t:.2f}", "-i", str(video), "-frames:v", "1",
                                str(png)], check=True, capture_output=True)
                lines = [str(line) for line in read(png)]
            except Exception as e:  # 어떤 실패도 통과로 새지 않게
                raise OcrError(f"OCR 실패({t:.2f}초): {type(e).__name__}: {e}") from None
            report.errors += [(t, line) for line in error_lines(lines, captions)]
            return lines

        for t in scan_times(total):
            lines_at("scan", t)
        for n, scene in enumerate(timeline, 1):
            expected = captions[n - 1]
            if not normalize(expected) or expected in SKIP:
                continue
            best = None
            for t in frame_times(scene, total, fades):
                lines = lines_at(str(n), t)
                got = SceneCheck(n, t, expected, " / ".join(lines), round(score(expected, lines), 3))
                if best is None or got.score > best.score:
                    best = got
                if best.score == 1.0:  # 기준만 넘으면 멈추지 않는다(오독 한 글자를 남기지 않게 더 본다)
                    break
            report.scenes.append(best or SceneCheck(n, float(scene["from"]), expected,
                                                    "(영상이 이 장면 전에 끝난다)", 0.0))
    return report


def issues(report: Report) -> list[str]:
    seen, out = set(), []
    for t, line in report.errors:  # 같은 문구는 처음 본 시각 하나만
        if line not in seen:
            seen.add(line)
            out.append(f"[화면 오류·OCR] {t:.1f}초 화면에 오류 문구 '{line[:60]}'가 보인다. 깨진 화면 캡처를 정상 화면으로 "
                       "바꾼다.")
    out += [f"[글자·OCR] {c.at:.1f}초(#{c.scene}) 화면 글이 대본과 다르다. 대본: '{c.expected.replace(chr(10), ' ')}' / "
            f"화면에서 읽은 글: '{c.seen[:80]}'(일치 {c.score:.2f}, 기준 {THRESHOLD}). 화면 자막을 대본과 맞춘다."
            for c in report.scenes if not c.ok]
    return out


def warm() -> list[str]:
    """모델을 미리 받는다(배포용). 글자 그림 한 장을 읽어 검출·인식 모델을 모두 불러온다. 이미 있으면 sha256만 본다."""
    from PIL import Image, ImageDraw, ImageFont

    with tempfile.TemporaryDirectory(prefix="cutpick-ocr-warm-") as tmp:
        png = Path(tmp) / "warm.png"
        im = Image.new("RGB", (640, 160), "white")
        ImageDraw.Draw(im).text((20, 40), "CutPick 2026", fill="black", font=ImageFont.load_default(size=64))
        im.save(png)
        return rapidocr_read(png)


if __name__ == "__main__":
    print("OCR 모델 준비됨, 읽은 글:", warm())
    sys.exit(0)
