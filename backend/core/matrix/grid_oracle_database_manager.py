"""전역 DB 매니저. 엔진·세션·ORM Base를 제공한다."""

from collections.abc import Iterator
from functools import lru_cache
from typing import Annotated

from fastapi import Depends
from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from core.matrix.grid_keymaker_secret_manager import get_settings


class Base(DeclarativeBase):
    pass


@lru_cache(maxsize=1)
def get_engine() -> Engine:
    return create_engine(get_settings().database_url, pool_pre_ping=True)


@lru_cache(maxsize=1)
def get_session_factory() -> sessionmaker[Session]:
    return sessionmaker(bind=get_engine(), expire_on_commit=False)


def get_session() -> Iterator[Session]:
    """요청 하나가 트랜잭션 하나다. 정상 종료면 commit, 예외면 rollback한다."""
    with get_session_factory().begin() as session:
        yield session


# scope="function"이어야 응답을 보내기 전에 commit한다
SessionDep = Annotated[Session, Depends(get_session, scope="function")]
