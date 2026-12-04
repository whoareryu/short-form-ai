"""사용자 저장소: DB 유일 제약이 닉네임 동시 설정을 막는지."""

from datetime import UTC, datetime
from uuid import uuid4

import pytest

from apps.identity.adapter.outbound.repositories.sqlalchemy_user_repository import SqlAlchemyUserRepository
from apps.identity.domain.entities.user import User
from apps.identity.domain.errors import NicknameTaken, UserAlreadyExists
from apps.identity.domain.value_objects.nickname import Nickname
from apps.identity.domain.value_objects.provider import Provider

T0 = datetime(2026, 1, 1, tzinfo=UTC)


def _user(subject: str) -> User:
    return User.create(user_id=uuid4(), provider=Provider.KAKAO, provider_subject=subject, email=None,
                       name=None, now=T0)


def test_unique_constraint_catches_race(db_session):
    repo = SqlAlchemyUserRepository(db_session)
    a, b = _user("1"), _user("2")
    repo.add(a)
    repo.add(b)
    a.change_nickname(Nickname("같은이름"))
    repo.save(a)
    b.change_nickname(Nickname("같은이름"))  # 앞선 검사를 건너뛴 동시 요청을 흉내 낸다
    with pytest.raises(NicknameTaken):
        repo.save(b)
    assert repo.get(b.id).nickname is None  # 실패한 저장만 되돌리고 트랜잭션은 계속 쓸 수 있다
    assert repo.get(a.id).nickname == Nickname("같은이름")


def test_add_same_subject_raises_and_keeps_transaction(db_session):
    repo = SqlAlchemyUserRepository(db_session)
    first = _user("same")
    repo.add(first)
    with pytest.raises(UserAlreadyExists):  # 같은 계정의 첫 로그인이 동시에 두 번 들어왔다
        repo.add(_user("same"))
    assert repo.get_by_subject(Provider.KAKAO, "same").id == first.id
