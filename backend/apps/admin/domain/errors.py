"""admin 도메인 오류."""


class InvalidCursor(Exception):
    """고객 목록 커서를 읽을 수 없다(422)."""


class CustomerNotFound(Exception):
    """그 ID의 사용자가 없다(404)."""
