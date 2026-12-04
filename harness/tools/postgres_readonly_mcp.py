# /// script
# requires-python = ">=3.12"
# dependencies = ["mcp>=1.20,<2", "psycopg[binary]>=3.2"]
# ///
"""읽기 전용 PostgreSQL MCP 서버. 로컬 개발 DB를 조회만 한다(쓰기는 DB가 거부한다).

SELECT 권한만 있는 역할 app_readonly로 접속한다(backend/docker/initdb/02-create-readonly-role.sql).
"""

import os

import psycopg
from mcp.server.fastmcp import FastMCP

DSN = os.environ.get("DATABASE_URI", "postgresql://app_readonly:readonly@localhost:5432/app")
MAX_ROWS = 200
mcp = FastMCP("postgres-readonly")


def _run(sql: str, params: tuple = ()) -> list[dict]:
    # prepare=True: 확장 프로토콜이라 문장 하나만 받는다("COMMIT; DELETE ..."로 읽기 전용을 벗어나지 못한다).
    # 세션 기본값도 읽기 전용으로 둔다. 역할 권한이 1차 방어이고 이 옵션들은 2차 방어다.
    options = "-c default_transaction_read_only=on -c statement_timeout=5000"
    with psycopg.connect(DSN, autocommit=False, options=options) as conn:
        conn.read_only = True
        with conn.cursor(row_factory=psycopg.rows.dict_row) as cur:
            cur.execute(sql, params, prepare=True)
            rows = cur.fetchmany(MAX_ROWS) if cur.description else []
        conn.rollback()
    return [{k: (v if isinstance(v, (int, float, str, bool, type(None))) else str(v)) for k, v in r.items()} for r in rows]


@mcp.tool()
def list_tables() -> list[dict]:
    """public 스키마의 테이블과 대략적인 행 수."""
    return _run(
        "SELECT c.relname AS table, c.reltuples::bigint AS approx_rows FROM pg_class c "
        "JOIN pg_namespace n ON n.oid = c.relnamespace WHERE n.nspname = 'public' AND c.relkind = 'r' ORDER BY 1"
    )


@mcp.tool()
def describe_table(table: str) -> list[dict]:
    """테이블 컬럼 정의."""
    return _run(
        "SELECT column_name, data_type, is_nullable, column_default FROM information_schema.columns "
        "WHERE table_schema = 'public' AND table_name = %s ORDER BY ordinal_position",
        (table,),
    )


@mcp.tool()
def query(sql: str) -> list[dict]:
    """읽기 전용 SQL 한 문장 실행(최대 200행, 5초 제한). INSERT·UPDATE·DDL과 여러 문장은 거부된다."""
    return _run(sql)


if __name__ == "__main__":
    mcp.run()
