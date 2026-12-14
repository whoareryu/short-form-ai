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


# 앱 연결에만 건다. 마이그레이션(alembic/env.py)은 자기 엔진을 써서 긴 작업이 끊기지 않는다.
# 잠금 대기 10초, 문장 30초를 넘기면 오류로 끝내 커넥션 풀이 마르지 않게 한다
_CONNECT_OPTIONS = "-c lock_timeout=10000 -c statement_timeout=30000"


@lru_cache(maxsize=1)
def get_engine() -> Engine:
    # 풀 크기는 SQLAlchemy 기본값 그대로를 명시한다(5 + 넘침 10, 빈 연결을 30초까지 기다린다)
    return create_engine(
        get_settings().database_url,
        pool_pre_ping=True,
        pool_size=5,
        max_overflow=10,
        pool_timeout=30,
        connect_args={"options": _CONNECT_OPTIONS},
    )


@lru_cache(maxsize=1)
def get_session_factory() -> sessionmaker[Session]:
    return sessionmaker(bind=get_engine(), expire_on_commit=False)


def get_session() -> Iterator[Session]:
    """요청 하나가 트랜잭션 하나다. 정상 종료면 commit, 예외면 rollback한다."""
    with get_session_factory().begin() as session:
        yield session


# scope="function"이어야 응답을 보내기 전에 commit한다
SessionDep = Annotated[Session, Depends(get_session, scope="function")]
