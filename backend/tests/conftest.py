"""테스트는 개발 DB를 절대 건드리지 않는다. 설정을 읽기 전에 테스트 DB 주소로 바꾼다."""

import os
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

_url = os.environ.get(
    "TEST_DATABASE_URL", "postgresql+psycopg://app:change-me@localhost:5432/app_test"
)
if not (make_url(_url).database or "").endswith("_test"):
    raise RuntimeError("테스트 DB 이름은 '_test'로 끝나야 합니다 (TEST_DATABASE_URL 확인)")
os.environ["DATABASE_URL"] = _url
os.environ["ALLOWED_EMAILS"] = ""  # .env에 허용 목록이 있어도 테스트는 제한 없이 시작한다(제한은 각 테스트가 켠다)
os.environ["ADMIN_EMAILS"] = ""  # .env에 관리자가 있어도 테스트는 관리자 없이 시작한다(관리자는 각 테스트가 정한다)


@pytest.fixture(scope="session")
def migrated_database():
    """테스트 DB를 최신 마이그레이션으로 맞추고, 모델과 마이그레이션이 어긋나면 실패한다."""
    backend = Path(__file__).resolve().parents[1]
    config = Config(str(backend / "alembic.ini"))
    config.set_main_option("script_location", str(backend / "alembic"))
    command.upgrade(config, "head")
    command.check(config)


@pytest.fixture
def db_session(migrated_database):
    """테스트가 끝나면 모두 되돌리는 세션."""
    from core.matrix.grid_oracle_database_manager import get_engine

    with get_engine().connect() as connection:
        transaction = connection.begin()
        with Session(connection, join_transaction_mode="create_savepoint") as session:
            yield session
        transaction.rollback()
