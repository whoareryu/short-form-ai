"""DB 백업·복원 스크립트(bash)를 가짜 docker·age·notify로 돌려 본다(네트워크·컨테이너 없음).

가짜 docker는 pg_dump에 고정 바이트를 내고, R2 업로드(python -c)는 받은 바이트를 r2/ 폴더에 쓰고,
나머지 exec는 호출 기록만 남긴다. 가짜 age는 "AGE:" 머리를 붙이고 떼는 것으로 암호화를 흉내 낸다.
"""

import os
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from scripts.prune_r2_backups import KEEP_DAYS, expired_keys, run

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
DUMP = b"PGDMP-fake-dump"

FAKE_DOCKER = r"""#!/usr/bin/env bash
echo "$*" >> "$FAKE/docker.log"
[ "$1" = exec ] || exit 0
shift
[ "$1" = -i ] && shift
shift  # 컨테이너 이름
case "$1" in
  pg_dump) printf 'PGDMP-fake-dump' ;;
  pg_restore) cat > /dev/null; echo "1; 0 0 TABLE DATA public editing_projects app" ;;
  python)
    if [ "$2" = -c ]; then
      key="${@: -1}"; mkdir -p "$FAKE/r2/$(dirname "$key")"; cat > "$FAKE/r2/$key"
    fi ;;
esac
"""

FAKE_AGE = r"""#!/usr/bin/env bash
echo "$*" >> "$FAKE/age.log"
if [ "$1" = -d ]; then  # age -d -i KEY -o OUT IN
  tail -c +5 "$6" > "$5"
else                    # age -r R -o OUT IN
  { printf 'AGE:'; cat "$5"; } > "$4"
fi
"""

FAKE_NOTIFY = """#!/usr/bin/env bash
printf '%s\\t%s\\n' "$1" "$2" >> "$FAKE/notify.log"
"""


def _exe(path: Path, text: str) -> Path:
    path.write_text(text)
    path.chmod(0o755)
    return path


@pytest.fixture
def fake(tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    _exe(bin_dir / "docker", FAKE_DOCKER)
    _exe(bin_dir / "age", FAKE_AGE)
    notify = _exe(tmp_path / "notify.sh", FAKE_NOTIFY)
    env_file = tmp_path / "backend.env"
    env_file.write_text("")
    (tmp_path / "tmpdir").mkdir()
    env = {k: v for k, v in os.environ.items() if k not in ("BACKUP_AGE_RECIPIENT", "AGE_IDENTITY_FILE")}
    env.update(FAKE=str(tmp_path), PATH=f"{bin_dir}:{os.environ['PATH']}", NOTIFY=str(notify),
               ENV_FILE=str(env_file), TMPDIR=str(tmp_path / "tmpdir"))
    return tmp_path, env


def _backup(tmp, env, **extra):
    out = tmp / "backups"
    res = subprocess.run(["bash", str(SCRIPTS / "backup_db.sh"), str(out)], env={**env, **extra},
                         capture_output=True, text=True)
    return res, out


def _log(tmp, name):
    p = tmp / name
    return p.read_text() if p.exists() else ""


def test_encrypts_and_uploads_only_the_age_file(fake):
    tmp, env = fake
    (tmp / "backend.env").write_text('OTHER=1\nBACKUP_AGE_RECIPIENT="age1fakepublickey"\n')
    res, out = _backup(tmp, env)
    assert res.returncode == 0, res.stderr
    files = sorted(p.name for p in out.iterdir())
    assert len(files) == 1 and files[0].endswith(".dump.age")  # 평문·임시 파일이 남지 않는다
    assert (out / files[0]).read_bytes() == b"AGE:" + DUMP
    assert oct((out / files[0]).stat().st_mode & 0o777) == "0o600"
    assert (tmp / "r2" / "backups" / "db" / files[0]).read_bytes() == b"AGE:" + DUMP
    assert "-r age1fakepublickey" in _log(tmp, "age.log")
    docker = _log(tmp, "docker.log")
    assert "scripts.prune_r2_backups" in docker and "scripts.prune_expired_records" in docker
    assert _log(tmp, "notify.log") == ""


def test_environment_recipient_wins_over_env_file(fake):
    tmp, env = fake
    (tmp / "backend.env").write_text("BACKUP_AGE_RECIPIENT=age1fromfile\n")
    res, _ = _backup(tmp, env, BACKUP_AGE_RECIPIENT="age1fromenv")
    assert res.returncode == 0, res.stderr
    assert "-r age1fromenv" in _log(tmp, "age.log")


def test_without_recipient_keeps_local_plain_skips_r2_and_warns(fake):
    tmp, env = fake
    res, out = _backup(tmp, env)
    assert res.returncode == 0, res.stderr
    files = [p.name for p in out.iterdir()]
    assert len(files) == 1 and files[0].endswith(".dump")
    assert (out / files[0]).read_bytes() == DUMP
    assert not (tmp / "r2").exists()
    assert "BACKUP_AGE_RECIPIENT" in _log(tmp, "notify.log")
    assert "scripts.prune_expired_records" in _log(tmp, "docker.log")  # 나머지 단계는 그대로 돈다


def test_without_age_binary_keeps_local_plain_skips_r2_and_warns(fake):
    tmp, env = fake
    res, out = _backup(tmp, env, BACKUP_AGE_RECIPIENT="age1x", AGE=str(tmp / "missing-age"))
    assert res.returncode == 0, res.stderr
    assert [p.suffix for p in out.iterdir()] == [".dump"]
    assert not (tmp / "r2").exists()
    assert "age 실행 파일" in _log(tmp, "notify.log")


def test_local_keep_counts_plain_and_encrypted_together(fake):
    tmp, env = fake
    out = tmp / "backups"
    out.mkdir()
    for name in ("app-20261201-043000.dump", "app-20261202-043000.dump", "app-20261203-043000.dump.age"):
        (out / name).write_bytes(b"old")
    res, _ = _backup(tmp, env, BACKUP_AGE_RECIPIENT="age1x", KEEP="2")
    assert res.returncode == 0, res.stderr
    names = sorted(p.name for p in out.iterdir())
    assert names[0] == "app-20261203-043000.dump.age" and names[1].endswith(".dump.age") and len(names) == 2


def _restore(tmp, env, *args, **extra):
    return subprocess.run(["bash", str(SCRIPTS / "restore_db.sh"), *args], env={**env, **extra},
                          capture_output=True, text=True)


def test_restore_decrypts_age_backup_with_identity(fake):
    tmp, env = fake
    src = tmp / "app-20261221-043000.dump.age"
    src.write_bytes(b"AGE:" + DUMP)
    key = tmp / "backup.key"
    key.write_text("AGE-SECRET-KEY-FAKE")
    res = _restore(tmp, env, "--identity", str(key), str(src))
    assert res.returncode == 0, res.stderr
    assert f"-d -i {key}" in _log(tmp, "age.log")
    docker = _log(tmp, "docker.log")
    assert "postgres:16@sha256:" in docker  # 운영 compose와 같은 이미지
    assert "pg_restore -U app -d app --no-owner --exit-on-error" in docker
    assert list((tmp / "tmpdir").iterdir()) == []  # 푼 평문 덤프를 지웠다


def test_restore_age_without_identity_fails(fake):
    tmp, env = fake
    src = tmp / "app.dump.age"
    src.write_bytes(b"AGE:" + DUMP)
    res = _restore(tmp, env, str(src))
    assert res.returncode == 1
    assert "AGE_IDENTITY_FILE" in res.stderr


def test_restore_plain_backup_still_works(fake):
    tmp, env = fake
    src = tmp / "app.dump"
    src.write_bytes(DUMP)
    res = _restore(tmp, env, str(src))
    assert res.returncode == 0, res.stderr
    assert _log(tmp, "age.log") == ""


def test_restore_check_skips_and_notifies_without_identity(fake):
    tmp, env = fake
    res = subprocess.run(["bash", str(SCRIPTS / "restore_check.sh"), str(tmp / "backups")], env=env,
                         capture_output=True, text=True)
    assert res.returncode == 0, res.stderr
    assert "건너뜀" in _log(tmp, "notify.log")
    assert _log(tmp, "docker.log") == ""


def test_restore_check_restores_latest_encrypted_and_checks_tables(fake):
    tmp, env = fake
    out = tmp / "backups"
    out.mkdir()
    for name in ("app-20261220-043000.dump.age", "app-20261221-043000.dump.age", "app-20261222-043000.dump"):
        (out / name).write_bytes(b"x")
    key = tmp / "backup.key"
    key.write_text("k")
    restore = _exe(tmp / "restore.sh", """#!/usr/bin/env bash
echo "$AGE_IDENTITY_FILE $1" >> "$FAKE/restore.log"
printf '%s\\n' "alembic_version 1" "auth_sessions 3" "editing_jobs 9" "editing_projects 4" "identity_users 2"
""")
    res = subprocess.run(["bash", str(SCRIPTS / "restore_check.sh"), str(out)],
                         env={**env, "AGE_IDENTITY_FILE": str(key), "RESTORE": str(restore)},
                         capture_output=True, text=True)
    assert res.returncode == 0, res.stderr
    assert _log(tmp, "restore.log") == f"{key} {out}/app-20261221-043000.dump.age\n"  # 평문은 대상이 아니다
    _exe(restore, """#!/usr/bin/env bash
printf '%s\\n' "alembic_version 1" "editing_projects 4"
""")
    res = subprocess.run(["bash", str(SCRIPTS / "restore_check.sh"), str(out)],
                         env={**env, "AGE_IDENTITY_FILE": str(key), "RESTORE": str(restore)},
                         capture_output=True, text=True)
    assert res.returncode == 1
    assert "identity_users" in res.stderr


def test_expired_keys_keeps_boundary_and_other_prefixes():
    now = datetime(2026, 12, 21, 4, 30, tzinfo=UTC)
    objects = [
        {"Key": "backups/db/old.dump.age", "LastModified": now - timedelta(days=KEEP_DAYS, seconds=1)},
        {"Key": "backups/db/edge.dump.age", "LastModified": now - timedelta(days=KEEP_DAYS)},
        {"Key": "backups/db/new.dump.age", "LastModified": now - timedelta(days=1)},
        {"Key": "projects/old.mp4", "LastModified": now - timedelta(days=90)},
    ]
    assert expired_keys(objects, now) == ["backups/db/old.dump.age"]


class _Client:
    def __init__(self, pages, fail=()):
        self.pages, self.fail, self.deleted = pages, set(fail), []

    def get_paginator(self, name):
        assert name == "list_objects_v2"
        client = self

        class _P:
            def paginate(self, Bucket, Prefix):  # noqa: N803  boto3 이름
                assert Prefix == "backups/db/"
                return iter(client.pages)

        return _P()

    def delete_object(self, Bucket, Key):  # noqa: N803
        if Key in self.fail:
            raise RuntimeError("boom")
        self.deleted.append(Key)


def test_run_deletes_across_pages_and_reports_failure(capsys):
    now = datetime(2026, 12, 21, tzinfo=UTC)
    old = now - timedelta(days=40)
    pages = [{"Contents": [{"Key": "backups/db/a", "LastModified": old}]},
             {"Contents": [{"Key": "backups/db/b", "LastModified": old},
                           {"Key": "backups/db/c", "LastModified": now}]},
             {}]
    client = _Client(pages)
    assert run(client, "bucket", now) == 0
    assert client.deleted == ["backups/db/a", "backups/db/b"]
    assert "1개 남김" in capsys.readouterr().out
    client = _Client(pages, fail={"backups/db/a"})
    assert run(client, "bucket", now) == 1
    assert client.deleted == ["backups/db/b"]
