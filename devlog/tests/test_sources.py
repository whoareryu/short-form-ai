"""재료 모으기: 가짜 git 로그로 커밋을, 임시 폴더로 허용 폴더 규칙을 확인한다."""

import os
import subprocess
from datetime import date, datetime

from PIL import Image

from devlog.sources import KST, SOURCE_CREDITS, WATERMARK, captures, commits, day_number, shorts, watermark_free

DAY = date(2026, 12, 10)
LOG = (
    "\x1ea1b2c3d\x1f00:10\x1ffeat(worker): 얼굴을 흐린다\n\n"
    "10\t2\tworker/faces/blur.py\n5\t0\tworker/tests/test_faces.py\n-\t-\tworker/assets/x.png\n"
    "\x1ee4f5a6b\x1f03:55\x1ffix: 키 sk-ant-api03-abcdefghijklmnop 노출 막기\n\n"
    "1\t1\tfrontend/app/page.test.tsx\n"
)


class FakeGit:
    def __init__(self, out):
        self.out, self.calls = out, []

    def __call__(self, cmd, **kwargs):
        self.calls.append((cmd, kwargs))
        return subprocess.CompletedProcess(cmd, 0, stdout=self.out, stderr="")


def test_day_number_counts_from_first_commit_day():
    assert day_number(date(2026, 12, 1)) == 1
    assert day_number(DAY) == 10


def test_commits_parse_numstat_and_redact_subjects():
    run, warnings = FakeGit(LOG), []
    found = commits(__import__("pathlib").Path("/repo"), DAY, warnings, run)
    assert [(c.sha, c.time, c.files, c.tests) for c in found] == [("a1b2c3d", "00:10", 3, 1), ("e4f5a6b", "03:55", 1, 1)]
    assert found[0].subject == "feat(worker): 얼굴을 흐린다"
    assert "sk-ant" not in found[1].subject and warnings
    cmd, kwargs = run.calls[0]
    assert "--since=2026-12-10T00:00:00+09:00" in cmd and "--until=2026-12-11T00:00:00+09:00" in cmd
    assert kwargs["env"]["TZ"] == "Asia/Seoul"


def test_commits_empty_day():
    assert commits(__import__("pathlib").Path("/repo"), DAY, [], FakeGit("")) == []


def _image(path, size=(800, 600), when=datetime(2026, 12, 10, 12, tzinfo=KST)):
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, "white").save(path)
    os.utime(path, (when.timestamp(), when.timestamp()))
    return path


def test_captures_only_allowed_folders_that_day_and_big_enough(tmp_path):
    ok = _image(tmp_path / "worker/out/screens/auto/a.jpg")
    nested = _image(tmp_path / "worker/out/screens/auto/check/contact.png")
    public = _image(tmp_path / "worker/out/screens/public/b.png")
    _image(tmp_path / "worker/out/screens/manual.jpg")  # 수동 캡처는 public/으로 옮기기 전에는 쓰지 않는다
    _image(tmp_path / "worker/out/screens/check/frames/01.jpg")
    _image(tmp_path / "worker/out/faces/check/contact.png")  # 남의 영상 속 얼굴 확인 결과는 쓰지 않는다
    _image(tmp_path / "worker/out/screens/auto/p1.jpg", size=(160, 160))  # 작다
    _image(tmp_path / "worker/out/screens/auto/sheet.jpg", size=(2430, 960))  # 너무 넓다
    _image(tmp_path / "worker/out/screens/auto/old.jpg", when=datetime(2026, 12, 9, 23, 59, tzinfo=KST))  # 전날
    _image(tmp_path / "worker/samples/frame.jpg")  # 허용 폴더 밖
    _image(tmp_path / "docs/shot.png")
    secret = _image(tmp_path / "private.png")
    (tmp_path / "worker/out/screens/public/link.png").symlink_to(secret)  # 링크로 밖을 가리킨다
    manual = tmp_path / "worker/out/screens/manual.jpg"
    (tmp_path / "worker/out/screens/auto/to-manual.jpg").symlink_to(manual)  # 링크로 수동 캡처를 가리킨다
    assert sorted(captures(tmp_path, DAY)) == sorted([ok, nested, public])


def test_shorts_first_of_latest_result_per_credited_source_without_artifacts(tmp_path):
    paths = {"worker/out/silent-camping/shorts/short-1.mp4": 1, "worker/out/silent-camping/shorts/short-2.mp4": 1,
             "worker/out/silent-camping/artifacts/shorts/short-1.mp4": 1,
             "worker/out/silent-barcelona/shorts/short-1.mp4": 1,
             "worker/out/rules2/silent-barcelona/shorts/short-1.mp4": 2,
             "worker/out/rules2/silent-barcelona/shorts/short-2.mp4": 2,
             "worker/out/demo-voice/6eSgPriznPQ/shorts/short-1.mp4": 3,  # 출처 목록에 없는 원본(사람이 나옴)
             "worker/out/ba-flowers-macro/shorts/short-1.mp4": 1}  # 워터마크가 보이는 원본
    for p, hour in paths.items():
        f = tmp_path / p
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(b"")
        when = datetime(2026, 12, 10, hour, tzinfo=KST).timestamp()
        os.utime(f, (when, when))
    assert shorts(tmp_path, DAY) == [tmp_path / "worker/out/rules2/silent-barcelona/shorts/short-1.mp4",
                                     tmp_path / "worker/out/silent-camping/shorts/short-1.mp4"]


def test_source_credits_name_link_and_license():
    assert set(SOURCE_CREDITS) == {"silent-camping", "silent-barcelona", "ba-wicklow-mountains", "ba-flowers-macro",
                                   "ba-namsan-timelapse"}
    assert all("youtu.be/" in c and "CC BY" in c for c in SOURCE_CREDITS.values())


def test_watermark_check_is_required():
    """워터마크가 없다고 확인한 원본만 쓴다. 확인 기록이 없거나 보이면 쓰지 않는다(fail closed)."""
    assert set(WATERMARK) == set(SOURCE_CREDITS)  # 출처 목록의 원본은 모두 확인 기록이 있다
    assert watermark_free("ba-wicklow-mountains") and not watermark_free("ba-flowers-macro")
    assert not watermark_free("never-checked")


def test_captures_keep_one_per_name_family(tmp_path):
    first = _image(tmp_path / "worker/out/screens/auto/endcard-dark-wide-422.jpg",
                   when=datetime(2026, 12, 10, 1, tzinfo=KST))
    _image(tmp_path / "worker/out/screens/auto/endcard-light-375-collapsed.jpg")
    hook = _image(tmp_path / "worker/out/screens/auto/hook-edit-1-result.jpg", when=datetime(2026, 12, 10, 1, tzinfo=KST))
    _image(tmp_path / "worker/out/screens/auto/hook-edit-4-409.jpg")
    frame = _image(tmp_path / "worker/out/screens/auto/check/frames/01.jpg")
    _image(tmp_path / "worker/out/screens/auto/check/frames/02.jpg")
    assert sorted(captures(tmp_path, DAY)) == sorted([first, hook, frame])
