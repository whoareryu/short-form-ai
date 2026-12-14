"""앱 DB 엔진의 시간 제한과 풀 설정."""

from sqlalchemy import text

from core.matrix.grid_oracle_database_manager import get_engine


def test_app_connections_have_lock_and_statement_timeouts(migrated_database):
    with get_engine().connect() as connection:
        assert connection.execute(text("SHOW lock_timeout")).scalar_one() == "10s"
        assert connection.execute(text("SHOW statement_timeout")).scalar_one() == "30s"


def test_pool_size_is_explicit():
    pool = get_engine().pool
    assert (pool.size(), pool._max_overflow, pool._timeout) == (5, 10, 30)
