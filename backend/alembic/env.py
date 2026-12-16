import importlib
import pkgutil
from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine, pool

import apps
from core.matrix.grid_keymaker_secret_manager import get_settings
from core.matrix.grid_oracle_database_manager import Base
from core.matrix import grid_zion_session_manager  # noqa: F401  auth_sessions 테이블 등록
from core.matrix import grid_operator_access_log_manager  # noqa: F401  access_logs 테이블 등록


def fail(name: str) -> None:
    raise  # import 오류를 숨기면 테이블 삭제 마이그레이션이 만들어질 수 있다


# apps/{BC}/adapter/outbound/orms 의 모델을 모두 등록한다 (BC를 추가해도 이 파일은 고치지 않는다)
for module in pkgutil.walk_packages(apps.__path__, "apps.", onerror=fail):
    if ".adapter.outbound.orms." in module.name:
        importlib.import_module(module.name)

if context.config.config_file_name is not None:
    fileConfig(context.config.config_file_name, disable_existing_loggers=False)

url = get_settings().database_url

if context.is_offline_mode():
    context.configure(url=url, target_metadata=Base.metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()
else:
    with create_engine(url, poolclass=pool.NullPool).connect() as connection:
        context.configure(connection=connection, target_metadata=Base.metadata)
        with context.begin_transaction():
            context.run_migrations()
