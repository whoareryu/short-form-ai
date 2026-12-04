-- 조회 전용 역할. Claude Code의 Postgres MCP(harness/tools/postgres_readonly_mcp.py)가 이 역할로 접속한다.
-- 로컬 개발 전용 비밀번호다. 여러 번 실행해도 된다(기존 볼륨에는 backend/scripts/apply_readonly_role.sh로 적용).
DO $$
BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'app_readonly') THEN
    CREATE ROLE app_readonly LOGIN PASSWORD 'readonly';
  END IF;
END
$$;

GRANT CONNECT ON DATABASE app TO app_readonly;
GRANT USAGE ON SCHEMA public TO app_readonly;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO app_readonly;
-- 마이그레이션(역할 app)이 나중에 만드는 테이블도 읽을 수 있게 한다.
ALTER DEFAULT PRIVILEGES FOR ROLE app IN SCHEMA public GRANT SELECT ON TABLES TO app_readonly;
