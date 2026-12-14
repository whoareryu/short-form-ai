"""마지막 마이그레이션을 되돌릴 수 있는지. 롤백할 때 downgrade가 처음 도는 일이 없게 한다."""

from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory

from core.matrix.grid_oracle_database_manager import get_engine


def _revision() -> str | None:
    with get_engine().connect() as connection:
        return MigrationContext.configure(connection).get_current_revision()


def test_latest_migration_downgrades_and_upgrades_again(migrated_database):
    backend = Path(__file__).resolve().parents[2]
    config = Config(str(backend / "alembic.ini"))
    config.set_main_option("script_location", str(backend / "alembic"))
    script = ScriptDirectory.from_config(config)
    head = script.get_current_head()

    command.downgrade(config, "-1")  # 실패해도 다음 실행의 migrated_database가 head로 다시 올린다
    assert _revision() == script.get_revision(head).down_revision
    command.upgrade(config, "head")
    assert _revision() == head
    command.check(config)
