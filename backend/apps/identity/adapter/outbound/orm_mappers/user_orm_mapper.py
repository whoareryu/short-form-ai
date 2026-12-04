"""User ↔ ORM 변환."""

from apps.identity.adapter.outbound.orms.user_orm import UserOrm
from apps.identity.domain.entities.user import User
from apps.identity.domain.value_objects.nickname import Nickname
from apps.identity.domain.value_objects.provider import Provider


def to_orm(user: User) -> UserOrm:
    return UserOrm(id=user.id, provider=user.provider.value, provider_subject=user.provider_subject,
                   email=user.email, name=user.name,
                   nickname=user.nickname.value if user.nickname else None,
                   nickname_key=user.nickname.key if user.nickname else None,
                   created_at=user.created_at, last_login_at=user.last_login_at)


def to_entity(row: UserOrm) -> User:
    return User(id=row.id, provider=Provider(row.provider), provider_subject=row.provider_subject,
                email=row.email, name=row.name, nickname=Nickname(row.nickname) if row.nickname else None,
                created_at=row.created_at, last_login_at=row.last_login_at)
