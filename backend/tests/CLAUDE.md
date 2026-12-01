# backend/tests

허브: [루트 CLAUDE.md](../../CLAUDE.md)

- `pure/`: 외부 의존 없이 도메인과 유스케이스를 검사한다.
- `integration/`: HTTP와 DB를 포함한 연결을 검사한다.
- `architecture/`: 의존 방향을 검사한다.
- 실패하는 테스트를 먼저 쓰고, 통과할 만큼만 구현한다.
- 대역은 시스템 경계(네트워크·파일·시계·DB)를 나타내는 output port에만 쓴다.
- import 기준은 `backend/`다. `backend/`에서 pytest를 실행한다.
- DB 테스트는 PostgreSQL에서 `db_session` fixture를 쓴다. 마이그레이션을 적용하고 테스트가 끝나면 되돌린다. DB는 미리 만들어 두고 이름은 `_test`로 끝나야 한다(`TEST_DATABASE_URL`로 변경).
- `db_session`으로 API를 시험하면 commit 여부는 확인되지 않는다. 저장 후 다시 조회하는 시험을 실제 `get_session`으로 하나 둔다.
