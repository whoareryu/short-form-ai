"""작업 실패 보고에 실을 글에서 서명 주소의 쿼리(presigned 서명·만료·자격 증명)를 지운다."""

import re

# URL의 쿼리 전체(서명 주소는 쿼리에 X-Amz-Signature·X-Amz-Credential 등이 들어 있다)
_URL_QUERY = re.compile(r"(\b[a-z][a-z0-9+.-]*://[^\s?#'\"<>]+)\?[^\s#'\"<>]*", re.IGNORECASE)
# URL 밖에 떨어져 남은 서명 파라미터
_SIGNED_PARAM = re.compile(r"(?i)\b(x-amz-[a-z-]+|signature|sig|token|key)=[^\s&'\"<>]+")


def redact_urls(text: str) -> str:
    text = _URL_QUERY.sub(r"\1?…", text)
    return _SIGNED_PARAM.sub(r"\1=…", text)
