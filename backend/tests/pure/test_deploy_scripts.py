"""자동 배포 스크립트(scripts/deploy.sh, autodeploy.sh)의 분기를 가짜 git·gh·docker로 돌려 본다(네트워크·컨테이너 없음).

- deploy.sh: CI·이미지가 아직이면 75, CI 실패는 1, 둘 다 git을 바꾸지 않는다
- autodeploy.sh: 75는 실패로 적지 않음, 실패는 기록, 운영 폴더가 최신이어도 backend 라벨이 다르면 다시 배포
"""

import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
SHA = "a" * 40
OLD = "b" * 40

FAKE_GIT = r"""#!/usr/bin/env bash
echo "git $*" >> "$FAKE/calls.log"
case "$*" in
  "branch --show-current") echo main ;;
  "status --porcelain") ;;
  "rev-parse origin/main") echo "$FAKE_SHA" ;;
  "rev-parse HEAD") echo "$FAKE_HEAD" ;;
esac
exit 0
"""

FAKE_GH = r"""#!/usr/bin/env bash
echo "gh $*" >> "$FAKE/calls.log"
[ "$1" = auth ] && exit 0
echo "$FAKE_CI"
"""

FAKE_DOCKER = r"""#!/usr/bin/env bash
echo "docker $*" >> "$FAKE/calls.log"
case "$*" in
  "manifest inspect"*) exit "${FAKE_MANIFEST:-0}" ;;
  *"ps -q backend") echo "${FAKE_BACKEND_ID:-}" ;;
  *"config --images") echo "ghcr.io/whoareryu/short-form-ai-backend:${FAKE_TAG:-latest}" ;;
  inspect*) echo "${FAKE_REV:-}" ;;
esac
exit 0
"""

FAKE_DEPLOY = r"""#!/usr/bin/env bash
echo "deploy $*" >> "$FAKE/calls.log"
exit "${FAKE_DEPLOY_CODE:-0}"
"""


def _exe(path: Path, text: str) -> Path:
    path.write_text(text)
    path.chmod(0o755)
    return path


@pytest.fixture
def fake(tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    _exe(bin_dir / "git", FAKE_GIT)
    _exe(bin_dir / "gh", FAKE_GH)
    _exe(bin_dir / "docker", FAKE_DOCKER)
    deploy = _exe(tmp_path / "deploy.sh", FAKE_DEPLOY)
    home = tmp_path / "home"
    home.mkdir()
    env = {**os.environ, "FAKE": str(tmp_path), "PATH": f"{bin_dir}:{os.environ['PATH']}", "HOME": str(home),
           "DEPLOY": str(deploy), "FAKE_SHA": SHA, "FAKE_HEAD": OLD, "FAKE_CI": "completed/success"}
    return tmp_path, env


def _run(script, env, *args, **extra):
    return subprocess.run(["bash", str(ROOT / "scripts" / script), *args], env={**env, **extra},
                          capture_output=True, text=True, timeout=60)


def _calls(tmp):
    p = tmp / "calls.log"
    return p.read_text() if p.exists() else ""


def _failed(tmp):
    return tmp / "home" / ".local" / "state" / "cutpick-autodeploy-failed"


@pytest.mark.parametrize("ci", ["in_progress/null", "null/null"])
def test_deploy_not_ready_exits_75_without_touching_git(fake, ci):
    tmp, env = fake
    res = _run("deploy.sh", env, "--wait", "0", FAKE_CI=ci)
    assert res.returncode == 75, res.stdout + res.stderr
    assert "git merge" not in _calls(tmp)


def test_deploy_missing_image_exits_75(fake):
    tmp, env = fake
    res = _run("deploy.sh", env, "--wait", "0", FAKE_MANIFEST="1")
    assert res.returncode == 75, res.stdout + res.stderr
    assert "git merge" not in _calls(tmp)


def test_deploy_ci_failure_exits_1(fake):
    tmp, env = fake
    res = _run("deploy.sh", env, "--wait", "0", FAKE_CI="completed/failure")
    assert res.returncode == 1
    assert "git merge" not in _calls(tmp)


def test_autodeploy_not_ready_is_not_recorded_as_failure(fake):
    tmp, env = fake
    res = _run("autodeploy.sh", env, FAKE_DEPLOY_CODE="75")
    assert res.returncode == 0, res.stdout + res.stderr
    assert "deploy --wait 20" in _calls(tmp)
    assert not _failed(tmp).exists()


def test_autodeploy_failure_is_recorded_and_not_retried(fake):
    tmp, env = fake
    res = _run("autodeploy.sh", env, FAKE_DEPLOY_CODE="1")
    assert res.returncode == 1
    assert _failed(tmp).read_text().strip() == SHA
    (tmp / "calls.log").unlink()
    res = _run("autodeploy.sh", env, FAKE_DEPLOY_CODE="1")
    assert res.returncode == 0
    assert "deploy --wait" not in _calls(tmp)  # 같은 커밋은 다시 돌리지 않는다


def test_autodeploy_up_to_date_and_backend_matches_does_nothing(fake):
    tmp, env = fake
    res = _run("autodeploy.sh", env, FAKE_HEAD=SHA, FAKE_BACKEND_ID="c1", FAKE_REV=SHA)
    assert res.returncode == 0
    assert "deploy --wait" not in _calls(tmp)


@pytest.mark.parametrize(("extra", "why"), [
    ({"FAKE_BACKEND_ID": ""}, "묶음이 떠 있지 않다"),
    ({"FAKE_BACKEND_ID": "c1", "FAKE_REV": OLD, "FAKE_TAG": OLD}, "BACKEND_TAG 고정"),
])
def test_autodeploy_up_to_date_skips_when_down_or_pinned(fake, extra, why):
    tmp, env = fake
    res = _run("autodeploy.sh", env, FAKE_HEAD=SHA, **extra)
    assert res.returncode == 0, why
    assert "deploy --wait" not in _calls(tmp), why


def test_autodeploy_redeploys_when_backend_label_differs(fake):
    tmp, env = fake
    failed = _failed(tmp)
    failed.parent.mkdir(parents=True)
    failed.write_text(SHA + "\n")  # 병합 뒤 단계가 실패해 기록된 커밋
    common = {"FAKE_HEAD": SHA, "FAKE_BACKEND_ID": "c1", "FAKE_REV": OLD}
    res = _run("autodeploy.sh", env, FAKE_DEPLOY_CODE="1", **common)
    assert res.returncode == 0, res.stdout  # 다시 실패해도 이미 알린 커밋이라 조용히
    assert "deploy --wait 20" in _calls(tmp)
    res = _run("autodeploy.sh", env, FAKE_DEPLOY_CODE="0", **common)
    assert res.returncode == 0
    assert not failed.exists()


def test_autodeploy_redeploy_failure_without_record_alerts_once(fake):
    tmp, env = fake
    res = _run("autodeploy.sh", env, FAKE_DEPLOY_CODE="1", FAKE_HEAD=SHA, FAKE_BACKEND_ID="c1", FAKE_REV=OLD)
    assert res.returncode == 1
    assert _failed(tmp).read_text().strip() == SHA
