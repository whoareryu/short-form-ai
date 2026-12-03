"""산출물 이름 검증."""

import re

from apps.editing.domain.errors import InvalidArtifactName

_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*(/[A-Za-z0-9][A-Za-z0-9._-]*)*")
MAX_LENGTH = 200


def validate_artifact_name(name: str) -> str:
    """저장소 키 아래에 붙일 상대 이름. 경로 탈출(`..`, 절대 경로)을 막는다."""
    if len(name) > MAX_LENGTH or ".." in name or not _PATTERN.fullmatch(name):
        raise InvalidArtifactName(f"허용되지 않는 산출물 이름: {name!r}")
    return name
