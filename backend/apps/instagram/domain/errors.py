"""instagram 도메인 오류."""


class ReplySendFailed(Exception):
    """그래프 API로 답장을 보내지 못했다. 메시지에 토큰을 넣지 않는다."""
