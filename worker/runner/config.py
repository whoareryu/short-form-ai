"""작업자 설정. 환경 변수(worker/.env)에서 읽는다."""

import os
import socket
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

ENV_FILE = Path(__file__).resolve().parents[1] / ".env"


class ConfigError(RuntimeError):
    pass


@dataclass(frozen=True)
class Config:
    api_base: str
    worker_token: str
    worker_name: str
    kinds: tuple[str, ...] | None  # None = 처리기가 있는 종류 전부
    poll_seconds: float = 5.0
    heartbeat_seconds: float = 300.0


def load_env_file(path: Path = ENV_FILE) -> None:
    """KEY=VALUE 줄을 읽어 아직 없는 환경 변수만 채운다(이미 설정된 값이 이긴다)."""
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def from_env(env: Mapping[str, str] | None = None) -> Config:
    env = os.environ if env is None else env
    api_base = env.get("CUTPICK_API_BASE", "").strip().rstrip("/")
    token = env.get("WORKER_TOKEN", "").strip()
    missing = [k for k, v in (("CUTPICK_API_BASE", api_base), ("WORKER_TOKEN", token)) if not v]
    if missing:
        raise ConfigError(f"worker/.env에 {', '.join(missing)}를 채운다")
    if api_base.endswith("/api") or "/api/" in api_base:
        raise ConfigError("CUTPICK_API_BASE는 도메인까지만 적는다(끝에 /api 없이)")
    kinds = tuple(k.strip() for k in env.get("WORKER_KINDS", "").split(",") if k.strip()) or None
    return Config(
        api_base=api_base,
        worker_token=token,
        worker_name=env.get("WORKER_NAME", "").strip() or socket.gethostname(),
        kinds=kinds,
        poll_seconds=float(env.get("POLL_SECONDS") or 5),
        heartbeat_seconds=float(env.get("HEARTBEAT_SECONDS") or 300),
    )
