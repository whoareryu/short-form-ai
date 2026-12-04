# backend

허브: [루트 CLAUDE.md](../CLAUDE.md)

## 의존 방향 (`tests/architecture`가 검사한다)
| 위치 | import할 수 있는 것 |
| --- | --- |
| `domain` | 표준 라이브러리, 자기 `domain` |
| `app` | 표준 라이브러리, pydantic, 자기 `domain`·`app`. `ports`는 `use_cases`를 모른다 |
| `adapter/inbound` | DB 라이브러리를 뺀 외부 라이브러리, 자기 `ports/input`·`dtos`·`dependencies`·`domain/errors.py` |
| `adapter/outbound` | 웹 프레임워크를 뺀 외부 라이브러리, `core`, 자기 `ports/output`·`dtos`·`domain` |
| `dependencies` | 외부 라이브러리, 자기 BC 전체(`adapter/inbound` 제외), `core` |
| `core` | 외부 라이브러리. `apps`는 모른다 |

- `dependencies`는 BC 하나를 조립하고, `main.py`는 라우터를 등록한다. `core`는 `main.py`와 `alembic/env.py`도 쓴다.

## 트랜잭션
- 요청 하나가 트랜잭션 하나다. `core`의 `get_session`이 commit과 rollback을 맡고, repository와 유스케이스는 commit하지 않는다.
- `dependencies`에서는 `SessionDep`만 쓴다. `Depends(get_session)`을 직접 쓰면 commit이 실패해도 성공 응답이 나갈 수 있다.

## 경계 변환
- `mappers`: schema ↔ dto, `orm_mappers`: entity ↔ ORM, 유스케이스: entity ↔ dto
- 도메인 오류는 `domain/errors.py`에 두고, HTTP 상태로 바꾸는 일은 `adapter/inbound`가 한다.

## 폴더
- `core/`: 전역 인프라, `apps/`: BC(bounded context) 모음, `tests/`: 테스트
- `alembic/versions/`: DB 마이그레이션, `scripts/`: 백엔드 전용 스크립트
