"""개인정보 거름: 글에서 이메일·토큰·키처럼 보이는 문자열을 빼고, 이미지는 허용 폴더 안의 것만 받는다."""

import re
from pathlib import Path

SECRET_PATTERNS = [
    re.compile(r"-----BEGIN [A-Z ]+-----"),
    re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"),  # 이메일
    re.compile(r"\b(?:sk|pk|rk)-[A-Za-z0-9_-]{8,}"),  # OpenAI·Anthropic·Stripe 꼴 키
    re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}|\bgithub_pat_[A-Za-z0-9_]{20,}"),
    re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}"),  # Slack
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
