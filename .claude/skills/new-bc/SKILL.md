---
name: new-bc
description: backend/apps에 새 BC(bounded context)를 추가할 때 쓴다. _template 복사, 필수 폴더, 라우터 등록, 테스트 위치 절차.
---

# 새 BC 만들기

규칙 원본은 `backend/apps/CLAUDE.md`와 `backend/CLAUDE.md`다. 먼저 읽는다.

1. 복사: `cp -R backend/apps/_template backend/apps/<bc_name>` (원본 `_template`은 훅이 수정을 막는다)
2. 모든 폴더의 `__init__.py`를 유지한다. `app/ports/input`, `app/ports/output`, `adapter/inbound/mappers`, `adapter/outbound/orm_mappers`는 구현이 하나여도 필수다.
3. 설계 계약을 먼저 `docs/design/`에 쓰고(이름·시그니처·상태 전이), 사람 승인 후 구현한다.
4. 구현 순서: domain(엔티티·값 객체·errors) → app(dtos·ports·use_cases) → adapter/outbound(ORM·repository) → adapter/inbound(schemas·mappers·router) → dependencies.
5. 다른 BC를 import하지 않는다. 필요하면 자기 `ports/output`으로 선언하고 HTTP·이벤트 어댑터로 구현한다. BC 간 ForeignKey 금지, ID만 저장.
6. `backend/main.py`에 라우터를 등록한다.
7. 테스트: `backend/tests/pure/<bc_name>/`(가짜는 output port만), `backend/tests/integration/<bc_name>/`.
8. ORM을 추가했으면 `db-migration` 스킬로 마이그레이션을 만든다.
9. `./scripts/check.sh` 통과 확인.
