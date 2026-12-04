# backend

허브: [루트 CLAUDE.md](../CLAUDE.md)

계층, 의존 방향, 트랜잭션, 경계 변환의 전체 설명은 `docs/ARCHITECTURE.md` 4절에 있다.

## 로컬 제약
- 의존 방향은 `tests/architecture`가 검사한다. 이 테스트를 고쳐서 통과시키지 않는다.
- `dependencies`에서는 `SessionDep`만 쓴다. `Depends(get_session)`을 직접 쓰면 commit이 실패해도 성공 응답이 나갈 수 있다.
- repository와 유스케이스는 commit하지 않는다.
- 도메인 오류는 `domain/errors.py`에 두고, HTTP 상태로 바꾸는 일은 `adapter/inbound`가 한다.

## 폴더
- `core/`: 전역 인프라, `apps/`: BC 모음, `tests/`: 테스트
- `alembic/versions/`: DB 마이그레이션, `scripts/`: 백엔드 전용 스크립트
