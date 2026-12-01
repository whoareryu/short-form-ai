# backend/apps

허브: [루트 CLAUDE.md](../../CLAUDE.md)

## BC 만들기
- 새 BC는 `_template`을 복사해 BC 이름으로 바꾼다. 원본 `_template`은 수정하지 않는다.
- `ports/input`, `ports/output`, 두 mapper는 구현이 하나여도 필수다. 경계를 지키는 이 구조는 Simplicity First의 예외이며, 그 밖의 추상화는 두 번째 사용처가 생길 때 만든다.
- 모든 폴더의 `__init__.py`를 유지한다. 없으면 ORM이 등록되지 않는다.
- BC끼리 직접 import하지 않는다(코드도 스타). BC 사이의 ForeignKey와 relationship도 금지하고 ID만 저장한다.
- 다른 BC의 데이터가 필요하면 자기 `ports/output`으로 선언하고, HTTP나 이벤트 어댑터로 구현한다. 인프라 공유는 `backend/core`를 통해 한다.

## 폴더
- `domain/`: `entities`, `value_objects`(불변), 오류는 `errors.py`
- `app/`: `dtos`(유스케이스 입출력), `ports/input`(유스케이스 인터페이스), `ports/output`(외부 의존 인터페이스), `use_cases`(구현)
- `adapter/inbound/`: `api/v1`(라우터), `api/schemas`(요청·응답 형식), `mappers`
- `adapter/outbound/`: `orms`(ORM 모델은 여기에만), `orm_mappers`, `repositories`
- DB나 HTTP가 아닌 어댑터는 필요할 때 `adapter/inbound/<종류>`, `adapter/outbound/<종류>`로 추가한다.
- `dependencies/`: 구현을 port에 연결하는 조립 지점. 반환 타입은 `ports/input`이다.

## 설계 규칙
- Entity의 상태는 자기 메서드로만 바꾸고, 불변 조건은 Entity가 지킨다(은닉).
- Aggregate는 루트로만 접근한다. repository는 루트마다 하나이고, 다른 Aggregate는 ID로 참조한다.
- port는 ABC와 `@abstractmethod`로 쓴다(추상화). 유스케이스는 구현이 아닌 port를 생성자로 받는다.
- port는 유스케이스가 쓰는 만큼 작게 나눈다. 구현마다 달라지는 동작은 타입 분기가 아니라 구현 교체로 푼다(다형성).
- 상속은 port와 ORM Base에만 쓰고, 재사용은 조합으로 한다. 하위 구현은 port의 약속을 바꾸지 않는다.
