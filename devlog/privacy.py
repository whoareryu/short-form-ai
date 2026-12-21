"""개인정보 거름: 글에서 이메일·토큰·키처럼 보이는 문자열을 빼고, 이미지는 허용 폴더 안의 것만 받고, 얼굴은 흐린다."""

import re
from pathlib import Path

import numpy as np
from PIL import Image

from devlog import WORKER  # noqa: F401  worker 폴더를 경로에 넣는다
from faces.models import Detect, load_models
from faces.timeline import blur_frame

FACE_MARGIN = 0.4  # 검출 상자를 사방으로 이만큼(폭·높이 비율) 넓혀 머리카락·턱까지 흐린다

SECRET_PATTERNS = [
    re.compile(r"-----BEGIN [A-Z ]+-----"),
    re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"),  # 이메일
    re.compile(r"\b(?:sk|pk|rk)-[A-Za-z0-9_-]{8,}"),  # OpenAI·Anthropic·Stripe 꼴 키
    re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}|\bgithub_pat_[A-Za-z0-9_]{20,}"),
    re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}"),  # Slack
    re.compile(r"\bEAA[A-Za-z0-9]{20,}"),  # Meta(페이스북) 접근 토큰
    re.compile(r"\bIGAA[A-Za-z0-9]{20,}"),  # 인스타그램 접근 토큰
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),  # AWS
    re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}(?:\.[A-Za-z0-9_-]+)?"),  # JWT
    re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/-]{8,}"),
    re.compile(r"(?i)\b(?:token|secret|password|passwd|api[_-]?key)\s*[:=]\s*\S+"),
    re.compile(r"(?i)[?&](?:token|key|sig|signature|x-amz-[a-z-]+)=[^\s&]+"),  # 서명 URL 값
    re.compile(r"\b(?=[A-Za-z_+-]*\d)[A-Za-z0-9_+-]{32,}={0,2}"),  # 숫자 섞인 32자 넘는 덩어리(해시·키)
]


def redact(text: str) -> tuple[str, list[str]]:
    """비밀처럼 보이는 문자열을 빼고 띄어쓰기를 정리한다. (고친 글, 뺀 문자열 목록)."""
    found = []
    for pattern in SECRET_PATTERNS:
        found += pattern.findall(text)
        text = pattern.sub("", text)
    if found:
        text = "\n".join(" ".join(line.split()) for line in text.split("\n"))
    return text, found


def inside(path: Path, roots: list[Path]) -> bool:
    """심볼릭 링크를 풀어도 허용 폴더 안에 있는가."""
    real = path.resolve()
    return any(real.is_relative_to(r.resolve()) for r in roots)


def blur_faces(path: Path, detect: Detect | None = None) -> int | None:
    """그림 속 얼굴을 모두 넉넉히 흐려 제자리에 저장한다. 찾은 얼굴 수, 검출기가 없으면 None."""
    if detect is None:
        models = load_models()
        if models is None:
            return None
        detect = models[0]
    with Image.open(path) as im:
        frame = np.array(im.convert("RGB"))
    dets = detect(frame)
    if not dets:
        return 0
    boxes = [(int(d.x - d.w * FACE_MARGIN), int(d.y - d.h * FACE_MARGIN),
              int(d.x + d.w * (1 + FACE_MARGIN)), int(d.y + d.h * (1 + FACE_MARGIN))) for d in dets]
    blur_frame(frame, boxes)
    Image.fromarray(frame).save(path, quality=92)
    return len(dets)
