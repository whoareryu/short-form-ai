"""분석 결과 캐시: 같은 원본을 다시 처리할 때 얼굴 찾기(preprocess)·받아쓰기(analyze) 결과를 작업자 로컬 디스크에서 다시 쓴다.

키 = sha256(형식 버전, 단계, 원본 전체 sha256, 단계 버전). 단계 버전은 그 단계 코드 파일의 내용과 모델(가중치 sha·설정값)로
만들어서 코드나 모델이 바뀌면 다른 키가 된다. 항목은 폴더 하나이고 manifest.json에 만든 시각과 파일별 sha256을 적는다.
읽을 때 manifest가 깨졌거나 파일 sha가 맞지 않으면 그 항목을 지우고 없는 것으로 본다(호출한 쪽이 다시 계산한다).
캐시 쓰기·읽기 실패는 작업을 실패시키지 않는다.

만료는 만든 시각부터 센다(적중해도 늘리지 않는다). 얼굴 썸네일·받아쓰기가 원본 수명(R2 14일)보다 오래 남지 않게 상한도 14일이다.
용량이 상한을 넘으면 오래 전에 만든 것부터 지운다. 설계는 docs/design/worker-analysis-cache.md.
"""

import hashlib
import json
import logging
import os
import shutil
import time
import uuid
from collections.abc import Callable
from functools import lru_cache
from pathlib import Path

log = logging.getLogger(__name__)

FORMAT = 1  # 항목 모양(manifest·파일 배치)을 바꾸면 올린다
WORKER_DIR = Path(__file__).resolve().parent.parent
DEFAULT_DIR = Path.home() / ".cache" / "cutpick" / "analysis"
DEFAULT_MAX_MB = 200  # 10분 영상 한 편 항목이 0.5MB 안팎(faces.json·썸네일·stt.json)이라 넉넉하다
DEFAULT_MAX_DAYS = 7
MAX_DAYS = 14  # R2 원본 수명주기. 설정으로도 넘기지 못한다
MANIFEST = "manifest.json"
TMP_PREFIX = ".tmp-"
TMP_STALE_SECONDS = 3600  # 쓰다 죽은 임시 폴더를 지우는 기준
_CHUNK = 1024 * 1024


def file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        while chunk := f.read(_CHUNK):
            h.update(chunk)
    return h.hexdigest()


@lru_cache(maxsize=32)
def _cached_sha(path: str, size: int, mtime_ns: int) -> str:
    return file_sha256(Path(path))


def model_sha256(path: Path) -> str:
    """모델 파일 sha256. 크기·수정 시각이 같으면 프로세스 안에서 다시 읽지 않는다."""
    st = Path(path).stat()
    return _cached_sha(str(path), st.st_size, st.st_mtime_ns)


def code_id(*relpaths: str) -> str:
    """worker/ 기준 코드 파일들의 내용 해시. 한 글자라도 바뀌면 값이 바뀐다."""
    h = hashlib.sha256()
    for rel in relpaths:
        h.update(rel.encode() + b"\0" + (WORKER_DIR / rel).read_bytes() + b"\0")
    return h.hexdigest()[:16]


class AnalysisCache:
    def __init__(self, root: Path, max_bytes: int, max_age: float, clock: Callable[[], float] = time.time):
        self.root = Path(root)
        self.max_bytes = max_bytes
        self.max_age = max_age
        self.clock = clock

    @staticmethod
    def key(stage: str, source_sha: str, version: str) -> str:
        return hashlib.sha256(f"{FORMAT}\0{stage}\0{source_sha}\0{version}".encode()).hexdigest()

    def get(self, key: str) -> dict[str, bytes] | None:
        """{이름: 내용}. 없거나 만료됐거나 깨졌으면 None(깨진 항목은 지운다)."""
        entry = self.root / key
        if not entry.is_dir():
            return None
        try:
            manifest = json.loads((entry / MANIFEST).read_text(encoding="utf-8"))
            if manifest["key"] != key:
                raise ValueError("키가 다르다")
            if self.clock() - float(manifest["created"]) > self.max_age:
                self._remove(entry)
                return None
            files = {}
            for name, sha in manifest["files"].items():
                data = (entry / sha).read_bytes()
                if hashlib.sha256(data).hexdigest() != sha:
                    raise ValueError(f"{name} 내용이 manifest와 다르다")
                files[name] = data
            return files
        except Exception as e:  # noqa: BLE001 깨진 항목은 무엇이든 지우고 다시 계산한다
            log.warning("분석 캐시 항목이 깨져 지운다(%s): %s", key[:12], e)
            self._remove(entry)
            return None

    def put(self, key: str, files: dict[str, bytes]) -> None:
        tmp = self.root / f"{TMP_PREFIX}{uuid.uuid4().hex}"
        try:
            tmp.mkdir(parents=True)
            shas = {}
            for name, data in files.items():
                sha = hashlib.sha256(data).hexdigest()
                (tmp / sha).write_bytes(data)
                shas[name] = sha
            (tmp / MANIFEST).write_text(json.dumps({"key": key, "created": self.clock(), "files": shas}),
                                        encoding="utf-8")
            entry = self.root / key
            if entry.exists():  # 다른 프로세스가 먼저 넣었거나 깨진 항목: 새것으로 바꾼다
                self._remove(entry)
            os.replace(tmp, entry)
        except OSError as e:
            log.warning("분석 캐시에 쓰지 못했다(%s): %s", key[:12], e)
            shutil.rmtree(tmp, ignore_errors=True)
            return
        self.sweep()

    def sweep(self) -> None:
        """만료된 항목, 오래된 임시 폴더를 지우고 용량 상한까지 오래 전에 만든 것부터 지운다."""
        now = self.clock()
        entries = []
        try:
            children = list(self.root.iterdir())
        except OSError:
            return
        for path in children:
            if path.name.startswith(TMP_PREFIX):
                try:
                    if time.time() - path.stat().st_mtime > TMP_STALE_SECONDS:
                        self._remove(path)
                except OSError:
                    pass
                continue
            try:
                created = float(json.loads((path / MANIFEST).read_text(encoding="utf-8"))["created"])
                size = sum(f.stat().st_size for f in path.iterdir())
            except Exception:  # noqa: BLE001 manifest가 없거나 깨짐
                self._remove(path)
                continue
            if now - created > self.max_age:
                self._remove(path)
            else:
                entries.append((created, size, path))
        total = sum(size for _, size, _ in entries)
        for _, size, path in sorted(entries):
            if total <= self.max_bytes:
                break
            self._remove(path)
            total -= size

    @staticmethod
    def _remove(path: Path) -> None:
        if path.is_dir():
            shutil.rmtree(path, ignore_errors=True)
        else:
            path.unlink(missing_ok=True)


def default_cache() -> AnalysisCache | None:
    """환경 변수로 만든다. CUTPICK_ANALYSIS_CACHE_MB나 _DAYS가 0이면 끈다(None)."""
    mb = float(os.environ.get("CUTPICK_ANALYSIS_CACHE_MB") or DEFAULT_MAX_MB)
    days = min(float(os.environ.get("CUTPICK_ANALYSIS_CACHE_DAYS") or DEFAULT_MAX_DAYS), MAX_DAYS)
    if mb <= 0 or days <= 0:
        return None
    root = Path(os.environ.get("CUTPICK_ANALYSIS_CACHE_DIR") or DEFAULT_DIR)
    return AnalysisCache(root, int(mb * 1024 * 1024), days * 86400)


def cached(stage: str, source: Path, version: str | None, compute: Callable[[], dict[str, bytes]]) -> dict[str, bytes]:
    """적중하면 저장해 둔 {이름: 내용}, 아니면 compute()를 저장하고 돌려준다. version이 None이면(가짜 모델 등) 캐시를 쓰지 않는다."""
    cache = default_cache() if version is not None else None
    if cache is None:
        return compute()
    key = cache.key(stage, file_sha256(source), version)
    hit = cache.get(key)
    if hit is not None:
        log.info("분석 캐시 적중: %s %s", stage, key[:12])
        return hit
    files = compute()
    cache.put(key, files)
    return files
