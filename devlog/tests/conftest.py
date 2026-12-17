"""효과음 파일(git 무시, worker/scripts/fetch_sfx.sh) 없이도 테스트가 돌도록 짧은 가짜 효과음을 만들어 끼운다."""

import subprocess

import pytest

from render import sfx


@pytest.fixture(autouse=True, scope="session")
def fake_sfx_dir(tmp_path_factory):
    folder = tmp_path_factory.mktemp("sfx")
    for s in sfx.SFX.values():
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
                        f"sine=frequency=3000:duration={s.start + s.length + 0.2}:sample_rate=48000",
                        "-af", "volume=0.5", str(folder / s.file)], check=True)
    old, sfx.SFX_DIR = sfx.SFX_DIR, folder
    yield folder
    sfx.SFX_DIR = old
