"""운영 시작 명령. 요청 기록은 access_logs(쿼리 제외)가 맡고, uvicorn 접근 로그는 끈다.

uvicorn 기본 접근 로그는 쿼리째 남겨 OAuth 콜백의 일회용 code·state가 컨테이너 로그에 남는다.
"""

from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2]


def test_start_script_turns_off_uvicorn_access_log():
    line = next(l for l in (BACKEND / "scripts" / "start.sh").read_text(encoding="utf-8").splitlines()
                if l.startswith("exec uvicorn"))
    assert "--no-access-log" in line


def test_dockerfile_cmd_turns_off_uvicorn_access_log():
    cmd = next(l for l in (BACKEND / "Dockerfile").read_text(encoding="utf-8").splitlines() if l.startswith("CMD"))
    assert '"--no-access-log"' in cmd
