# backend/core

허브: [루트 CLAUDE.md](../../CLAUDE.md)

- 모든 BC가 함께 쓰는 전역 인프라를 두는 곳이다. 인프라 코드는 `matrix/`에 둔다.
- 환경 변수는 `matrix/grid_keymaker_secret_manager.py`에서만 읽는다(`tests/conftest.py` 제외).
- `backend/apps`를 import하지 않는다. 의존은 `apps → core` 한 방향이다.
- 특정 BC의 업무 규칙을 두지 않는다. 그런 규칙은 해당 BC의 `domain`에 둔다.
- BC 사이의 인프라 공유는 이곳을 통해서만 한다.
- 실제로 둘 이상의 BC가 쓰거나 전역 설정인 것만 올린다.
