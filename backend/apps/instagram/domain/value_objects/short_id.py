"""로그와 오류 메시지에 남길 인스타 id. 원문 대신 앞 6자리만 남긴다."""


def short_id(value: str) -> str:
    return f"{value[:6]}…"
