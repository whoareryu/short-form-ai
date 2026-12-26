"""render payload의 short_id로 만드는 작업 폴더가 tmp 밖으로 나가지 않는지. ffmpeg 없이 돈다."""

from pathlib import Path

import pytest

from runner.handlers.render import handle_render, short_work_dir
from runner.jobs import Context, Job


@pytest.mark.parametrize("short_id", ["short-1", "promo_2", "A" * 64])
def test_valid_short_id_stays_inside_tmp(tmp_path, short_id):
    assert short_work_dir(tmp_path, short_id) == (tmp_path / short_id).resolve()


@pytest.mark.parametrize("short_id", ["../x", "a/b", "/etc", "..", ".", "", "A" * 65, "short 1", "s.mp4",
                                      "short-1\n", 3, None])
def test_bad_short_id_is_refused(tmp_path, short_id):
    with pytest.raises(ValueError, match="short_id"):
        short_work_dir(tmp_path, short_id)


def test_symlinked_short_id_outside_tmp_is_refused(tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    work = tmp_path / "work"
    work.mkdir()
    (work / "short-1").symlink_to(outside)
    with pytest.raises(ValueError, match="밖"):
        short_work_dir(work, "short-1")


def test_render_fails_before_download_on_bad_short_id(tmp_path):
    job = Job(job_id="j1", project_id="p1", kind="render", attempt=1,
              payload={"blur_enabled": False, "shorts": [{"short_id": "../../escape", "edl": {}}]},
              source_url=(tmp_path / "missing.mp4").as_uri())
    with pytest.raises(ValueError, match="short_id"):
        handle_render(job, Context(job=job, artifact_urls=lambda put, get: {"put": {}, "get": {}}))
    assert not Path(tmp_path / "escape").exists()
