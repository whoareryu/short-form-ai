"""작업자 설정. 환경 변수(worker/.env)에서 읽는다."""

import os
import socket
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

ENV_FILE = Path(__file__).resolve().parents[1] / ".env"
# http(토큰이 평문으로 간다)는 이 컴퓨터 안의 로컬 백엔드에만 허용한다
LOCAL_HOSTS = ("localhost", "127.0.0.1")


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
    parsed = urlparse(api_base)
    if parsed.scheme != "https" and not (parsed.scheme == "http" and parsed.hostname in LOCAL_HOSTS):
        raise ConfigError("CUTPICK_API_BASE는 https여야 한다(http는 localhost·127.0.0.1만)")
    kinds = tuple(k.strip() for k in env.get("WORKER_KINDS", "").split(",") if k.strip()) or None
    return Config(
        api_base=api_base,
        worker_token=token,
        worker_name=env.get("WORKER_NAME", "").strip() or socket.gethostname(),
        kinds=kinds,
        poll_seconds=float(env.get("POLL_SECONDS") or 5),
        heartbeat_seconds=float(env.get("HEARTBEAT_SECONDS") or 300),
    )


def require_gpu(count_cuda_devices: Callable[[], int], env: Mapping[str, str] | None = None) -> None:
    """CUTPICK_REQUIRE_GPU=1인데 CUDA 장치가 안 보이면 ConfigError. 드라이버가 바뀌어 조용히 CPU로 도는 일을 막는다.

    시작에서 실패해야 systemd가 재시작 한도 뒤 실패로 남기고 OnFailure 알림을 보낸다.
    """
    env = os.environ if env is None else env
    if env.get("CUTPICK_REQUIRE_GPU", "").strip() != "1":
        return
    try:
        count = count_cuda_devices()
    except Exception as e:  # ctranslate2가 없거나 CUDA 드라이버를 못 읽으면
        raise ConfigError(f"CUTPICK_REQUIRE_GPU=1인데 CUDA 장치를 확인하지 못했다: {type(e).__name__}: {e}") from e
    if count < 1:
        raise ConfigError("CUTPICK_REQUIRE_GPU=1인데 CUDA 장치가 없다(nvidia-smi, 드라이버, LD_LIBRARY_PATH 확인)")
